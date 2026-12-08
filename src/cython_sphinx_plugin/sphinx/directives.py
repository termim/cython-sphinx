"""Sphinx directives for parser-backed Cython declarations."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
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
    MemberOrder,
    MemberSelection,
    ObjectKind,
    count_declarations,
    document_cython_module,
    document_cython_object,
    rendered_entries,
)
from cython_sphinx_plugin.services.option_defaults import (
    DEFAULTABLE_OPTIONS,
    apply_default_options,
)
from cython_sphinx_plugin.services.source_resolver import (
    ResolutionIssue,
    SourceSearchPaths,
)
from cython_sphinx_plugin.sphinx.config import (
    MEMBER_ORDERS,
    SIGNATURE_STYLES,
    get_default_member_order,
    get_default_options,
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


# Defaultable options that take no value.
_FLAG_OPTIONS = frozenset({"undoc-members", "extern-members", "no-index", "no-index-entry"})
# Index options passed through to every generated domain directive.
_INDEX_OPTIONS = ("no-index", "no-index-entry")
_OBJECT_OPTIONS = frozenset(_INDEX_OPTIONS)


def _defaultable_option_spec(names: Iterable[str]) -> OptionSpec:
    """Keep raw values so that defaults can be merged before conversion."""
    spec: OptionSpec = {}
    for name in names:
        spec[name] = directives.flag if name in _FLAG_OPTIONS else directives.unchanged
        if name not in _INDEX_OPTIONS:
            spec[f"no-{name}"] = directives.flag
    spec["noindex"] = directives.flag
    return spec


class OptionError(ValueError):
    """An invalid directive option value, reported at the directive."""


def _names_option(argument: str) -> tuple[str, ...]:
    return tuple(name.strip() for name in argument.split(",") if name.strip())


def _selection_option(
    effective: Mapping[str, str | None],
    name: str,
    parse: Callable[[str], tuple[str, ...]],
) -> MemberSelection:
    if name not in effective:
        return None
    value = effective[name]
    try:
        names = () if value is None else parse(value)
    except ValueError as error:
        raise OptionError(f"Invalid :{name}: option: {error}") from error
    if not names or "*" in names:
        return ALL
    return names


@dataclass(frozen=True)
class _Rendering:
    """Settings shared by every declaration one directive renders."""

    app: Sphinx
    signature_style: str
    event_options: CythonEventOptions
    index_flags: tuple[str, ...]
    content_target: str | None


class _ParserBackedDirective(SphinxDirective):
    """Shared rendering of parser-backed Cython declarations into the domain."""

    has_content = True
    required_arguments = 1
    optional_arguments = 0
    final_argument_whitespace = False
    # What the argument names, for log messages ("module", "class", ...).
    subject = "module"
    # Whether the module docstring is rendered before the declarations.
    renders_module_docstring: ClassVar[bool] = False
    # Defaultable options this directive accepts.
    accepted_options: ClassVar[frozenset[str]] = frozenset(DEFAULTABLE_OPTIONS)
    # Whether ``members`` was given or defaulted; set by run_for_app.
    members_requested = False
    # Parser of a ``members`` value.
    members_parser: ClassVar[Callable[[str | None], tuple[str, ...]]] = staticmethod(
        _members_option
    )

    def _document(
        self,
        subject_name: str,
        search_paths: SourceSearchPaths,
        options: MemberOptions,
    ) -> CythonDocumentation:
        """Return the declarations this directive renders."""
        raise NotImplementedError

    def _effective_options(self, app: Sphinx) -> dict[str, str | None]:
        """Merge the configured default options into this directive's options."""
        own = dict(self.options)
        if "noindex" in own:
            own.setdefault("no-index", own.pop("noindex"))
        effective = apply_default_options(
            own, get_default_options(app), accepted=self.accepted_options
        )
        logger.debug("Effective options for %s: %r", self.arguments[0], effective)
        return effective

    def _member_options(
        self, app: Sphinx, effective: Mapping[str, str | None]
    ) -> MemberOptions:
        """Convert merged raw option values; raise OptionError for invalid ones."""
        member_order = self._member_order(app, effective)
        exclude = effective.get("exclude-members")
        return MemberOptions(
            members=_selection_option(effective, "members", self.members_parser),
            undoc_members="undoc-members" in effective,
            private_members=_selection_option(effective, "private-members", _names_option),
            special_members=_selection_option(effective, "special-members", _names_option),
            exclude_members=frozenset(_names_option(exclude) if exclude else ()),
            extern_members="extern-members" in effective,
            member_order=member_order,
        )

    def _member_order(
        self, app: Sphinx, effective: Mapping[str, str | None]
    ) -> MemberOrder:
        if "member-order" not in effective:
            order = get_default_member_order(app)
            logger.debug("Member order for %s: %s (config)", self.arguments[0], order)
            return order
        value = (effective["member-order"] or "").strip()
        if value not in MEMBER_ORDERS:
            choices = ", ".join(MEMBER_ORDERS)
            raise OptionError(
                f"Invalid :member-order: option {value!r}; expected one of: {choices}."
            )
        logger.debug("Member order for %s: %s (options)", self.arguments[0], value)
        return value  # type: ignore[return-value]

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
        signature_style = self._signature_style(app, subject_name)
        if signature_style is None:
            return []
        logger.debug(
            "Requested Cython %s %s at %s", self.subject, subject_name, location
        )
        effective = self._effective_options(app)
        try:
            member_options = self._member_options(app, effective)
        except OptionError as error:
            logger.error(str(error), location=location)
            return []
        self.members_requested = member_options.members is not None
        search_paths = get_source_search_paths(app)
        result = self._document(subject_name, search_paths, member_options)
        self._report(result, search_paths, location)
        if result.sources is None:
            return []

        generated = self._render(
            app, result, signature_style, effective, member_options
        )
        if self._warn_if_empty(result, generated, location):
            return []
        return self._parse(generated, subject_name)

    def _signature_style(self, app: Sphinx, subject_name: str) -> str | None:
        """Return the directive's signature style; None after reporting bad config."""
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
            return None

        signature_style: str = self.options.get("signature-style", global_style)
        logger.debug(
            "Using Cython signature style %s for %s (directive override=%s)",
            signature_style,
            subject_name,
            "signature-style" in self.options,
        )
        return signature_style

    def _report(
        self,
        result: CythonDocumentation,
        search_paths: SourceSearchPaths,
        location: str,
    ) -> None:
        """Register source dependencies and report the documentation's problems."""
        self._log_selection(result)
        for source_file in result.source_files:
            logger.debug(
                "Registering Cython dependency %s for %s; Sphinx will reread %s "
                "when this source changes",
                source_file,
                self.arguments[0],
                self.env.docname,
            )
            self.env.note_dependency(source_file)

        for issue in result.issues:
            if issue in search_paths.issues:
                continue
            self._log_issue(issue, location)
        self._log_unmatched_members(result, location)

    def _render(
        self,
        app: Sphinx,
        result: CythonDocumentation,
        signature_style: str,
        effective: Mapping[str, str | None],
        member_options: MemberOptions,
    ) -> StringList:
        """Decide skips through events, then generate the domain directives."""
        options = _event_options(effective, member_options)
        kept = rendered_entries(
            result.entries, lambda entry: decide_skip(app, entry, options)
        )
        declarations = tuple(entry.declaration for entry in kept)
        logger.debug(
            "Cython %s %s emitted object counts: %s",
            self.subject,
            self.arguments[0],
            dict(count_declarations(declarations)),
        )
        rendering = _Rendering(
            app=app,
            signature_style=signature_style,
            event_options=options,
            index_flags=tuple(flag for flag in _INDEX_OPTIONS if flag in effective),
            content_target=next(
                (e.declaration.qualified_name for e in kept if e.is_target), None
            ),
        )
        generated = StringList()
        if self.renders_module_docstring:
            self._module_docstring_rst(app, result, options, generated)
            self._append_content(generated, indent="")
        self._declaration_rst(declarations, rendering, generated)
        return generated

    def _parse(self, generated: StringList, subject_name: str) -> list[nodes.Node]:
        """Parse the generated reStructuredText into nodes of this page."""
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

    def _append_content(self, generated: StringList, *, indent: str) -> None:
        """Append the directive's own content, located at its page lines."""
        if not self.content:
            return
        source, offset = self.content.info(0)
        generated.append("", source, offset)
        for line, (source, offset) in zip(self.content.data, self.content.items):
            generated.append(f"{indent}{line}" if line.strip() else "", source, offset)
        generated.append("", source, offset)
        logger.debug(
            "Attached %d content lines of %s to %s",
            len(self.content),
            self.get_location(),
            self.arguments[0],
        )

    def _declaration_rst(
        self,
        declarations: tuple[Declaration, ...],
        rendering: _Rendering,
        generated: StringList,
    ) -> None:
        for declaration in declarations:
            if self._declaration_header(declaration, rendering, generated):
                self._declaration_body(declaration, rendering, generated)

    def _declaration_header(
        self,
        declaration: Declaration,
        rendering: _Rendering,
        generated: StringList,
    ) -> bool:
        """Append the domain directive and its options; False for a bad signature."""
        try:
            signature = _qualified_signature(declaration)
        except ValueError as error:
            logger.error(
                "Malformed Cython signature for %s: %s",
                declaration.qualified_name,
                error,
                location=f"{declaration.source_path}:{declaration.line}",
            )
            return False
        signature = process_signature(
            rendering.app,
            event_what(declaration),
            declaration.qualified_name,
            rendering.event_options,
            signature,
        )

        source = str(declaration.source_path)
        generated.append(
            f".. cython:{_KIND_DIRECTIVES[declaration.kind]}:: {signature}",
            source,
            declaration.line - 1,
        )
        if rendering.signature_style == "short":
            display_name = _short_display_name(declaration)
            generated.append(f"   :display-name: {display_name}", source, declaration.line)
            logger.debug(
                "Using display name %s for Cython target %s",
                display_name,
                declaration.qualified_name,
            )
        for flag in rendering.index_flags:
            generated.append(f"   :{flag}:", source, declaration.line)
        return True

    def _declaration_body(
        self,
        declaration: Declaration,
        rendering: _Rendering,
        generated: StringList,
    ) -> None:
        """Append the processed docstring and, for the target, the directive content."""
        source = str(declaration.source_path)
        original = _docstring_lines(declaration.docstring)
        lines = process_docstring(
            rendering.app,
            event_what(declaration),
            declaration.qualified_name,
            rendering.event_options,
            list(original),
        )
        if lines:
            generated.append("", source, declaration.line)
            _append_docstring(
                generated, lines, source, declaration.line, len(original), indent="   "
            )
        if declaration.qualified_name == rendering.content_target:
            self._append_content(generated, indent="   ")
        generated.append("", source, declaration.line)


def _event_options(
    effective: Mapping[str, str | None], member_options: MemberOptions
) -> CythonEventOptions:
    """Options as autodoc passes them to handlers: converted values, flags True."""
    values: dict[str, object] = {
        name: True if value is None else value for name, value in effective.items()
    }
    values.update(
        {
            "members": member_options.members,
            "private-members": member_options.private_members,
            "special-members": member_options.special_members,
            "exclude-members": set(member_options.exclude_members),
            "member-order": member_options.member_order,
        }
    )
    return CythonEventOptions(values)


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
        **_defaultable_option_spec(DEFAULTABLE_OPTIONS),
        "signature-style": _signature_style_option,
    }

    def _warn_if_empty(
        self,
        result: CythonDocumentation,
        rendered: StringList,
        location: str,
    ) -> bool:
        if not rendered and not self.members_requested:
            # Nothing but the module docstring was requested, as with automodule.
            logger.debug("Nothing to render for %s without :members:", result.module_name)
            return True
        return super()._warn_if_empty(result, rendered, location)

    def _document(
        self,
        subject_name: str,
        search_paths: SourceSearchPaths,
        options: MemberOptions,
    ) -> CythonDocumentation:
        return document_cython_module(subject_name, search_paths, options=options)


# Issues that already explain why a single-object directive renders nothing.
_OBJECT_ISSUE_CODES = frozenset(
    {"object-not-found", "object-kind-mismatch", "invalid-object-name"}
)


class _AutoCythonObject(_ParserBackedDirective):
    """Render one Cython class, method, or function through the Cython domain."""

    object_kind: ClassVar[ObjectKind]
    accepted_options: ClassVar[frozenset[str]] = _OBJECT_OPTIONS
    option_spec: ClassVar[OptionSpec] = {
        **_defaultable_option_spec(_INDEX_OPTIONS),
        "module": _module_option,
        "signature-style": _signature_style_option,
    }

    def _document(
        self,
        subject_name: str,
        search_paths: SourceSearchPaths,
        options: MemberOptions,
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
            options=options,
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
    accepted_options = frozenset(DEFAULTABLE_OPTIONS)
    members_parser = staticmethod(_class_members_option)
    option_spec: ClassVar[OptionSpec] = {
        **_AutoCythonObject.option_spec,
        **_defaultable_option_spec(DEFAULTABLE_OPTIONS),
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
