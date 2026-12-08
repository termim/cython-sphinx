"""Sphinx directives for parser-backed Cython declarations."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from types import SimpleNamespace
from typing import ClassVar

from docutils import languages, nodes
from docutils.parsers.rst import directives, states
from docutils.statemachine import StateMachine, StringList
from sphinx.application import Sphinx
from sphinx.util import logging
from sphinx.util.docutils import SphinxDirective
from sphinx.util.typing import OptionSpec

from cython_sphinx_plugin.cython_core.model import Declaration, ParseDiagnostic
from cython_sphinx_plugin.services.cython_documentation_service import (
    ALL,
    CythonDocumentation,
    MemberOptions,
    MemberSelection,
    ObjectKind,
    count_declarations,
    document_cython_module,
    document_cython_object,
    rendered_entries,
)
from cython_sphinx_plugin.services.source_resolver import (
    ResolutionIssue,
    SourceSearchPaths,
)
from cython_sphinx_plugin.sphinx.config import (
    SIGNATURE_STYLES,
    get_source_search_paths,
)
from cython_sphinx_plugin.sphinx.events import (
    CythonEventOptions,
    decide_skip,
    event_what,
    process_docstring,
    process_signature,
)

logger = logging.getLogger(__name__)

_KIND_DIRECTIVES = {
    "function": "function",
    "python_class": "class",
    "extension_type": "type",
    "field": "field",
}


def _members_option(argument: str | None) -> tuple[str, ...]:
    if argument is None or not argument.strip():
        return ()

    members = tuple(member.strip() for member in argument.split(","))
    if any(not member for member in members):
        raise ValueError("Cython member names must be comma-separated identifiers.")
    if "*" in members and len(members) > 1:
        raise ValueError("Use '*' by itself to select all Cython declarations.")
    if any(
        member != "*"
        and not all(part.isidentifier() for part in member.split("."))
        for member in members
    ):
        raise ValueError("Cython member names must be identifiers.")
    return members


def _class_members_option(argument: str | None) -> tuple[str, ...]:
    members = _members_option(argument)
    if any("." in member for member in members):
        raise ValueError("Class member names must be plain identifiers.")
    return members


def _module_option(argument: str | None) -> str:
    module_name = (argument or "").strip()
    if not module_name or not all(
        part.isidentifier() for part in module_name.split(".")
    ):
        raise ValueError("The Cython module name must be a dotted identifier.")
    return module_name


def _signature_style_option(argument: str | None) -> str:
    if argument is None or argument not in SIGNATURE_STYLES:
        choices = ", ".join(SIGNATURE_STYLES)
        raise ValueError(f"Signature style must be one of: {choices}.")
    return argument


class _ParserBackedDirective(SphinxDirective):
    """Shared rendering of parser-backed Cython declarations into the domain."""

    has_content = False
    required_arguments = 1
    optional_arguments = 0
    final_argument_whitespace = False
    # What the argument names, for log messages ("module", "class", ...).
    subject = "module"
    # Whether the module docstring is rendered before the declarations.
    renders_module_docstring: ClassVar[bool] = False

    def _document(
        self, subject_name: str, search_paths: SourceSearchPaths
    ) -> CythonDocumentation:
        """Return the declarations this directive renders."""
        raise NotImplementedError

    def _warn_if_empty(
        self,
        result: CythonDocumentation,
        rendered: StringList,
        location: str,
    ) -> bool:
        """Warn when nothing is rendered without another explanation; True if empty."""
        if rendered:
            return False
        explained = result.unmatched_members or any(
            issue.severity == "error" for issue in result.issues
        )
        if not explained:
            logger.warning(
                "No eligible Cython declarations found for %s.",
                result.module_name,
                location=location,
            )
        return True

    def run_for_app(self, app: Sphinx) -> list[nodes.Node]:
        subject_name = self.arguments[0].strip()
        location = self.get_location()
        global_style = app.config.cython_signature_style
        if not isinstance(global_style, str) or global_style not in SIGNATURE_STYLES:
            choices = ", ".join(SIGNATURE_STYLES)
            config_location = f"{app.confdir}/conf.py" if app.confdir else None
            logger.error(
                "Invalid cython_signature_style %r; expected one of: %s.",
                global_style,
                choices,
                location=config_location,
            )
            return []

        signature_style = self.options.get("signature-style", global_style)
        logger.debug(
            "Using Cython signature style %s for %s (directive override=%s)",
            signature_style,
            subject_name,
            "signature-style" in self.options,
        )
        logger.debug(
            "Requested Cython %s %s at %s", self.subject, subject_name, location
        )
        search_paths = get_source_search_paths(app)
        result = self._document(subject_name, search_paths)

        self._log_selection(result)
        for source_file in result.source_files:
            logger.debug(
                "Registering Cython dependency %s for %s; Sphinx will reread %s "
                "when this source changes",
                source_file,
                subject_name,
                self.env.docname,
            )
            self.env.note_dependency(source_file)

        for issue in result.issues:
            if issue in search_paths.issues:
                continue
            self._log_issue(issue, location)

        self._log_unmatched_members(result, location)
        if result.sources is None:
            return []

        options = CythonEventOptions(self.options)
        kept = rendered_entries(
            result.entries, lambda entry: decide_skip(app, entry, options)
        )
        declarations = tuple(entry.declaration for entry in kept)
        logger.debug(
            "Cython %s %s emitted object counts: %s",
            self.subject,
            subject_name,
            dict(count_declarations(declarations)),
        )
        generated = StringList()
        if self.renders_module_docstring:
            self._module_docstring_rst(app, result, options, generated)
        self._declaration_rst(app, declarations, signature_style, options, generated)
        if self._warn_if_empty(result, generated, location):
            return []

        container = nodes.container()
        document = self.state.document
        container.document = document
        # Report markup problems at the declaration's source line, not the page.
        with _report_from(generated, document):
            if isinstance(self.state, states.RSTState):
                self.state.nested_parse(generated, 0, container)
            else:
                # Markdown (MyST) pages parse nested content as Markdown, but the
                # generated declarations are always reStructuredText.
                logger.debug(
                    "Parsing generated reStructuredText for %s with a "
                    "reStructuredText state machine (page parser state: %s)",
                    subject_name,
                    type(self.state).__name__,
                )
                _parse_rst_into(generated, container, document)
        logger.debug(
            "Parsed %d nodes for %s from %s",
            len(container.children),
            subject_name,
            ", ".join(dict.fromkeys(source for source, _ in generated.items))
            or "no source",
        )
        return list(container.children)

    def _log_selection(self, result: CythonDocumentation) -> None:
        sources = result.sources
        logger.debug(
            "Selected Cython sources for %s: .pxd=%s, .pyx=%s, read=%s",
            result.module_name,
            sources.pxd_path if sources else None,
            sources.pyx_path if sources else None,
            result.source_files,
        )

    def _log_issue(
        self,
        issue: ResolutionIssue | ParseDiagnostic,
        fallback_location: str,
    ) -> None:
        if isinstance(issue, ParseDiagnostic) and issue.source_path is not None:
            line = issue.line or ""
            location = f"{issue.source_path}:{line}"
        else:
            location = fallback_location

        if issue.severity == "error":
            logger.error(issue.message, location=location)
        elif issue.severity == "warning":
            logger.warning(issue.message, location=location)
        else:
            logger.info(issue.message, location=location)

    def _log_unmatched_members(
        self,
        result: CythonDocumentation,
        location: str,
    ) -> None:
        for member in result.unmatched_members:
            logger.warning(
                "Cython member selection %r matched no eligible declarations.",
                member,
                location=location,
            )

    def _module_docstring_rst(
        self,
        app: Sphinx,
        result: CythonDocumentation,
        options: CythonEventOptions,
        generated: StringList,
    ) -> None:
        """Append the processed module docstring as plain body content."""
        lines = _docstring_lines(result.module_docstring)
        lines = process_docstring(app, "module", result.module_name, options, lines)
        if not any(line.strip() for line in lines):
            logger.debug("No module docstring rendered for %s", result.module_name)
            return
        path = result.module_docstring_path or (
            result.sources.pyx_path or result.sources.pxd_path if result.sources else None
        )
        source = str(path) if path is not None else self.get_location()
        first_line = (result.module_docstring_line or 1) - 1
        original_count = len(_docstring_lines(result.module_docstring))
        _append_docstring(
            generated, lines, source, first_line, original_count, indent=""
        )
        generated.append("", source, first_line)
        logger.debug(
            "Rendered the module docstring of %s from %s:%d (%d lines)",
            result.module_name,
            source,
            first_line + 1,
            len(lines),
        )

    def _declaration_rst(
        self,
        app: Sphinx,
        declarations: tuple[Declaration, ...],
        signature_style: str,
        options: CythonEventOptions,
        generated: StringList,
    ) -> None:
        for declaration in declarations:
            what = event_what(declaration)
            try:
                signature = _qualified_signature(declaration)
            except ValueError as error:
                logger.error(
                    "Malformed Cython signature for %s: %s",
                    declaration.qualified_name,
                    error,
                    location=f"{declaration.source_path}:{declaration.line}",
                )
                continue
            signature = process_signature(
                app, what, declaration.qualified_name, options, signature
            )

            source = str(declaration.source_path)
            generated.append(
                f".. cython:{_KIND_DIRECTIVES[declaration.kind]}:: {signature}",
                source,
                declaration.line - 1,
            )
            if signature_style == "short":
                display_name = _short_display_name(declaration)
                generated.append(
                    f"   :display-name: {display_name}",
                    source,
                    declaration.line,
                )
                logger.debug(
                    "Using display name %s for Cython target %s",
                    display_name,
                    declaration.qualified_name,
                )
            original = _docstring_lines(declaration.docstring)
            lines = process_docstring(
                app, what, declaration.qualified_name, options, list(original)
            )
            if lines:
                generated.append("", source, declaration.line)
                _append_docstring(
                    generated,
                    lines,
                    source,
                    declaration.line,
                    len(original),
                    indent="   ",
                )
            generated.append("", source, declaration.line)


def _docstring_lines(docstring: str | None) -> list[str]:
    """Split a docstring into lines and remove its indentation, as autodoc does.

    Unlike ``inspect.cleandoc``, no line is dropped, so line offsets keep pointing at
    the source.
    """
    if not docstring:
        return []
    lines = docstring.expandtabs(8).splitlines()
    indents = [len(line) - len(line.lstrip()) for line in lines[1:] if line.strip()]
    margin = min(indents, default=0)
    return [lines[0].lstrip(), *(line[margin:].rstrip() for line in lines[1:])]


def _append_docstring(
    generated: StringList,
    lines: list[str],
    source: str,
    first_line: int,
    original_count: int,
    *,
    indent: str,
) -> None:
    """Append docstring ``lines`` located at their source lines when possible.

    When event handlers changed the number of lines, offsets no longer match the
    source, so every line is reported at the docstring's first line.
    """
    mapped = len(lines) == original_count
    if not mapped:
        logger.debug(
            "Docstring line count changed (%d -> %d); reporting %s lines at %d",
            original_count,
            len(lines),
            source,
            first_line + 1,
        )
    for offset, line in enumerate(lines):
        generated.append(
            f"{indent}{line}" if line else "",
            source,
            first_line + offset if mapped else first_line,
        )


@contextmanager
def _report_from(lines: StringList, document: nodes.document) -> Iterator[None]:
    """Locate reporter messages in ``lines`` while parsing them."""
    # Same approach as sphinx.util.docutils.switch_source_input, but through the
    # document's reporter, which every page parser (also MyST) shares.
    # A page parser normally sets get_source_and_line; restore exactly what was there.
    reporter = document.reporter
    original = reporter.__dict__.get("get_source_and_line")
    state_machine: StateMachine = StateMachine([], None)
    state_machine.input_lines = lines
    reporter.get_source_and_line = state_machine.get_source_and_line
    try:
        yield
    finally:
        if original is None:
            del reporter.get_source_and_line
        else:
            reporter.get_source_and_line = original


def _parse_rst_into(
    lines: StringList, node: nodes.Element, document: nodes.document
) -> None:
    """Parse reStructuredText lines into ``node`` of an existing document."""
    # Mirrors the memo docutils' RSTStateMachine.run builds, so that targets and
    # labels register on the page document exactly as RSTState.nested_parse does.
    inliner = states.Inliner()
    inliner.init_customizations(document.settings)
    memo = SimpleNamespace(
        document=document,
        reporter=document.reporter,
        language=languages.get_language(
            document.settings.language_code, document.reporter
        ),
        title_styles=[],
        section_level=0,
        section_bubble_up_kludge=False,
        inliner=inliner,
    )
    state_machine = states.NestedStateMachine(
        state_classes=states.state_classes,
        initial_state="Body",
        debug=document.reporter.debug_flag,
    )
    try:
        state_machine.run(lines, 0, memo=memo, node=node, match_titles=False)
    finally:
        state_machine.unlink()


class AutoCython(_ParserBackedDirective):
    """Render a Cython module's docstring and declarations through the Cython domain."""

    renders_module_docstring = True

    option_spec: ClassVar[OptionSpec] = {
        "members": _members_option,
        "private-members": directives.flag,
        "extern-members": directives.flag,
        "signature-style": _signature_style_option,
    }

    def _warn_if_empty(
        self,
        result: CythonDocumentation,
        rendered: StringList,
        location: str,
    ) -> bool:
        if not rendered and "members" not in self.options:
            # Nothing but the module docstring was requested, as with automodule.
            logger.debug("Nothing to render for %s without :members:", result.module_name)
            return True
        return super()._warn_if_empty(result, rendered, location)

    def _document(
        self, subject_name: str, search_paths: SourceSearchPaths
    ) -> CythonDocumentation:
        members = self.options.get("members")
        return document_cython_module(
            subject_name,
            search_paths,
            options=_legacy_member_options(
                ALL if members is None else members, self.options
            ),
        )


def _legacy_member_options(
    members: tuple[str, ...] | None, options: dict[str, object]
) -> MemberOptions:
    """Reproduce the pre-autodoc member behaviour (replaced by Task 15 of plan 0003).

    Undocumented members are shown, source order is kept, and the private flag
    shows both private and special (dunder) names.
    """
    selection: MemberSelection = members
    if members is not None and (not members or "*" in members):
        selection = ALL
    hidden: MemberSelection = ALL if "private-members" in options else None
    return MemberOptions(
        members=selection,
        undoc_members=True,
        private_members=hidden,
        special_members=hidden,
        extern_members="extern-members" in options,
        member_order="bysource",
    )


# Issues that already explain why a single-object directive renders nothing.
_OBJECT_ISSUE_CODES = frozenset(
    {"object-not-found", "object-kind-mismatch", "invalid-object-name"}
)


class _AutoCythonObject(_ParserBackedDirective):
    """Render one Cython class, method, or function through the Cython domain."""

    object_kind: ClassVar[ObjectKind]
    option_spec: ClassVar[OptionSpec] = {
        "module": _module_option,
        "signature-style": _signature_style_option,
    }

    def _document(
        self, subject_name: str, search_paths: SourceSearchPaths
    ) -> CythonDocumentation:
        logger.debug(
            "Documenting Cython %s %s (module option: %s)",
            self.object_kind,
            subject_name,
            self.options.get("module"),
        )
        result = document_cython_object(
            subject_name,
            search_paths,
            object_kind=self.object_kind,
            module_name=self.options.get("module"),
            options=_legacy_member_options(self.options.get("members"), self.options),
        )
        logger.debug(
            "Resolved Cython %s %s to module %s",
            self.object_kind,
            subject_name,
            result.module_name if result.sources else None,
        )
        return result

    def _warn_if_empty(
        self,
        result: CythonDocumentation,
        rendered: StringList,
        location: str,
    ) -> bool:
        if not rendered and any(
            isinstance(issue, ResolutionIssue) and issue.code in _OBJECT_ISSUE_CODES
            for issue in result.issues
        ):
            return True
        return super()._warn_if_empty(result, rendered, location)


class AutoCythonClass(_AutoCythonObject):
    """``cython:autoclass``: one extension type or Python class, optionally members."""

    subject = "class"
    object_kind = "class"
    option_spec: ClassVar[OptionSpec] = {
        **_AutoCythonObject.option_spec,
        "members": _class_members_option,
        "private-members": directives.flag,
        "extern-members": directives.flag,
    }


class AutoCythonMethod(_AutoCythonObject):
    """``cython:automethod``: one method of an extension type or Python class."""

    subject = "method"
    object_kind = "method"


class AutoCythonFunction(_AutoCythonObject):
    """``cython:autofunction``: one module-level function."""

    subject = "function"
    object_kind = "function"


# Directive names inside the ``cython`` domain.
AUTO_OBJECT_DIRECTIVES: dict[str, type[_AutoCythonObject]] = {
    "autoclass": AutoCythonClass,
    "automethod": AutoCythonMethod,
    "autofunction": AutoCythonFunction,
}


def _short_display_name(declaration: Declaration) -> str:
    name = declaration.qualified_name.rsplit(".", maxsplit=1)[-1]
    if declaration.member_parent is None:
        return name
    owner = declaration.member_parent.rsplit(".", maxsplit=1)[-1]
    return f"{owner}.{name}"


def register_directives(app: Sphinx) -> None:
    """Register ``autocython`` and the ``cython:auto*`` directives with ``app``."""
    logger.debug("Registering the autocython directive")
    app.add_directive("autocython", _bind_to_app(AutoCython, app))
    for name, directive in AUTO_OBJECT_DIRECTIVES.items():
        logger.debug("Registering the cython:%s directive", name)
        app.add_directive_to_domain("cython", name, _bind_to_app(directive, app))


def _bind_to_app(
    directive: type[_ParserBackedDirective], app: Sphinx
) -> type[_ParserBackedDirective]:
    """Subclass ``directive`` so that it runs against its owning application."""

    class AppBound(directive):  # type: ignore[valid-type, misc]
        def run(self) -> list[nodes.Node]:
            return self.run_for_app(app)

    AppBound.__name__ = AppBound.__qualname__ = f"AppBound{directive.__name__}"
    return AppBound


def _qualified_signature(declaration: Declaration) -> str:
    signature = declaration.signature or declaration.qualified_name
    if declaration.kind == "function":
        head, separator, arguments = signature.partition("(")
        if not separator or not head.split():
            raise ValueError("Function signature has no argument list or name.")
        name = head.split()[-1]
        prefix = head[: -len(name)]
        return f"{prefix}{declaration.qualified_name}({arguments}"

    parts = signature.rsplit(maxsplit=1)
    if len(parts) == 1:
        return declaration.qualified_name
    return f"{parts[0]} {declaration.qualified_name}"
