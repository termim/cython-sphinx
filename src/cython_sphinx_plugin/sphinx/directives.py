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
    CythonDocumentation,
    document_cython_module,
)
from cython_sphinx_plugin.services.source_resolver import ResolutionIssue
from cython_sphinx_plugin.sphinx.config import (
    SIGNATURE_STYLES,
    get_source_search_paths,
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


def _signature_style_option(argument: str | None) -> str:
    if argument is None or argument not in SIGNATURE_STYLES:
        choices = ", ".join(SIGNATURE_STYLES)
        raise ValueError(f"Signature style must be one of: {choices}.")
    return argument


class AutoCython(SphinxDirective):
    """Render Cython declarations through the registered Cython domain."""

    has_content = False
    required_arguments = 1
    optional_arguments = 0
    final_argument_whitespace = False
    option_spec: ClassVar[OptionSpec] = {
        "members": _members_option,
        "private-members": directives.flag,
        "extern-members": directives.flag,
        "signature-style": _signature_style_option,
    }

    def run_for_app(self, app: Sphinx) -> list[nodes.Node]:
        module_name = self.arguments[0].strip()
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
            module_name,
            "signature-style" in self.options,
        )
        logger.debug("Requested Cython module %s at %s", module_name, location)
        search_paths = get_source_search_paths(app)
        result = document_cython_module(
            module_name,
            search_paths,
            members=self.options.get("members"),
            include_private="private-members" in self.options,
            include_extern="extern-members" in self.options,
        )

        self._log_selection(result)
        for source_file in result.source_files:
            logger.debug(
                "Registering Cython dependency %s for %s; Sphinx will reread %s "
                "when this source changes",
                source_file,
                module_name,
                self.env.docname,
            )
            self.env.note_dependency(source_file)

        for issue in result.issues:
            if issue in search_paths.issues:
                continue
            self._log_issue(issue, location)

        self._log_unmatched_members(result, location)
        logger.debug(
            "Cython module %s emitted object counts: %s",
            module_name,
            dict(result.emitted_counts),
        )
        if result.sources is None:
            return []

        if not result.declarations and not any(
            issue.severity == "error" for issue in result.issues
        ) and not result.unmatched_members:
            logger.warning(
                "No eligible Cython declarations found for %s.",
                module_name,
                location=location,
            )
            return []

        generated = self._declaration_rst(result.declarations, signature_style)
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
                    module_name,
                    type(self.state).__name__,
                )
                _parse_rst_into(generated, container, document)
        logger.debug(
            "Parsed %d nodes for %s from %s",
            len(container.children),
            module_name,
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

    def _declaration_rst(
        self,
        declarations: tuple[Declaration, ...],
        signature_style: str,
    ) -> StringList:
        generated = StringList()
        for declaration in declarations:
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
            if declaration.docstring:
                generated.append("", source, declaration.line)
                for offset, line in enumerate(declaration.docstring.splitlines()):
                    generated.append(
                        f"   {line}" if line else "",
                        source,
                        declaration.line + offset,
                    )
            generated.append("", source, declaration.line)
        return generated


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


def _short_display_name(declaration: Declaration) -> str:
    name = declaration.qualified_name.rsplit(".", maxsplit=1)[-1]
    if declaration.member_parent is None:
        return name
    owner = declaration.member_parent.rsplit(".", maxsplit=1)[-1]
    return f"{owner}.{name}"


def register_directives(app: Sphinx) -> None:
    """Register ``autocython`` with its owning Sphinx application."""

    class AppBoundAutoCython(AutoCython):
        def run(self) -> list[nodes.Node]:
            return self.run_for_app(app)

    logger.debug("Registering the autocython directive")
    app.add_directive("autocython", AppBoundAutoCython)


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
