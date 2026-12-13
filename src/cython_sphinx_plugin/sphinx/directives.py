"""Sphinx directives for parser-backed Cython declarations."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from typing import ClassVar

from docutils import nodes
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
    DocumentationEntry,
    MemberOptions,
    MemberOrder,
    MemberSelection,
    ObjectKind,
    count_declarations,
    document_cython_module,
    document_cython_object,
    rendered_entries,
)
from cython_sphinx_plugin.services.class_content import (
    CLASS_CONTENTS,
    ClassContent,
    separated_special_members,
)
from cython_sphinx_plugin.services.module_aliases import (
    apply_module_aliases,
    public_name,
    source_modules,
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
    get_class_content,
    get_class_signature,
    get_default_member_order,
    get_default_options,
    get_docstring_signature,
    get_inherit_docstrings,
    get_module_aliases,
    get_source_link_settings,
    get_source_search_paths,
    get_typehints,
    get_type_aliases,
    get_typehints_description_target,
    source_roots,
)
from cython_sphinx_plugin.sphinx.events import (
    CythonEventOptions,
    decide_skip,
    process_docstring,
)
from cython_sphinx_plugin.sphinx.linkcode import is_linkcode_enabled
from cython_sphinx_plugin.sphinx.rendering import (
    parse_rst_into,
    DeclarationRenderer,
    Rendering,
    append_docstring,
    docstring_lines,
)

logger = logging.getLogger(__name__)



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
_FLAG_OPTIONS = frozenset(
    {
        "undoc-members",
        "extern-members",
        "no-index",
        "no-index-entry",
        "show-inheritance",
        "ignore-module-all",
        "imported-members",
        "no-value",
    }
)
# Index options passed through to every generated domain directive.
_INDEX_OPTIONS = ("no-index", "no-index-entry")
_OBJECT_OPTIONS = frozenset(_INDEX_OPTIONS)
# autodoc's automodule does not accept ``class-doc-from``; only autoclass does.
_MODULE_OPTIONS = tuple(name for name in DEFAULTABLE_OPTIONS if name != "class-doc-from")
# autodoc's automodule-only options; autoclass takes neither them nor ``no-value``.
_MODULE_ONLY_OPTIONS = frozenset({"ignore-module-all", "imported-members"})
_CLASS_OPTIONS = tuple(
    name for name in DEFAULTABLE_OPTIONS if name not in _MODULE_ONLY_OPTIONS | {"no-value"}
)
# autodata, autoattribute and autotype also take ``no-value`` (and ``annotation``).
_ASSIGNMENT_OPTIONS = (*_INDEX_OPTIONS, "no-value")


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


def _inherited_members_option(
    effective: Mapping[str, str | None],
) -> frozenset[str] | None:
    """Convert ``inherited-members`` like autodoc: no value means ``object``."""
    if "inherited-members" not in effective:
        return None
    value = (effective["inherited-members"] or "").strip()
    if not value:
        return frozenset({"object"})
    if value == "None":
        return frozenset()
    return frozenset(_names_option(value))


def _class_content_option(
    effective: Mapping[str, str | None], app: Sphinx
) -> ClassContent:
    """Return ``class-doc-from``, else the configured class content."""
    if "class-doc-from" not in effective:
        return get_class_content(app)
    value = (effective["class-doc-from"] or "").strip()
    if value not in CLASS_CONTENTS:
        choices = ", ".join(CLASS_CONTENTS)
        raise OptionError(
            f"Invalid :class-doc-from: option {value!r}; expected one of: {choices}."
        )
    return value  # type: ignore[return-value]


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
    # Whether ``:annotation:`` replaces the value shown after the target's name.
    annotates: ClassVar[bool] = False
    # Defaultable options this directive accepts.
    accepted_options: ClassVar[frozenset[str]] = frozenset(DEFAULTABLE_OPTIONS)
    # Whether ``members`` was given or defaulted; set by run_for_app.
    members_requested = False
    # Class docstring source and docstring inheritance; set by run_for_app.
    class_content: ClassContent = "class"
    inherit_docstrings = True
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

    def _annotation(self) -> str | None:
        """Return the ``:annotation:`` text when this directive applies it, else None."""
        annotation = self.options.get("annotation")
        if annotation is None:
            return None
        if not self.annotates:
            logger.debug("Ignoring :annotation: of %s, as autodoc does", self.arguments[0])
            return None
        logger.debug("Annotation of %s: %r", self.arguments[0], annotation)
        return str(annotation)

    def _member_options(
        self, app: Sphinx, effective: Mapping[str, str | None]
    ) -> MemberOptions:
        """Convert merged raw option values; raise OptionError for invalid ones."""
        member_order = self._member_order(app, effective)
        exclude = effective.get("exclude-members")
        special = _selection_option(effective, "special-members", _names_option)
        if get_class_signature(app) == "separated":
            special = separated_special_members(special)
        return MemberOptions(
            members=_selection_option(effective, "members", self.members_parser),
            undoc_members="undoc-members" in effective,
            private_members=_selection_option(effective, "private-members", _names_option),
            special_members=special,
            exclude_members=frozenset(_names_option(exclude) if exclude else ()),
            extern_members="extern-members" in effective,
            member_order=member_order,
            inherited_members=_inherited_members_option(effective),
            show_inheritance="show-inheritance" in effective,
            ignore_module_all="ignore-module-all" in effective,
            imported_members="imported-members" in effective,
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
            self.class_content = _class_content_option(effective, app)
        except OptionError as error:
            logger.error(str(error), location=location)
            return []
        self.members_requested = member_options.members is not None
        self.inherit_docstrings = get_inherit_docstrings(app)
        self.module_aliases = get_module_aliases(app)
        search_paths = get_source_search_paths(app)
        result = self._document(subject_name, search_paths, member_options)
        renamed = apply_module_aliases(result, self.module_aliases)
        if renamed is not result:
            logger.debug(
                "Documenting Cython module %s as %s",
                result.module_name,
                renamed.module_name,
            )
        result = renamed
        self._report(result, search_paths, location)
        self._hint_public_module(result, subject_name, location)
        if result.sources is None:
            return []

        generated = self._render(
            app, result, signature_style, effective, member_options, location
        )
        empty = self._warn_if_empty(result, generated, location)
        prefix = self._target_lines(result, effective)
        if empty and not prefix:
            return []
        lines = StringList(prefix)
        if not empty:
            for text, (source, offset) in zip(generated.data, generated.items):
                lines.append(text, source, offset)
        return self._parse(lines, subject_name)

    def _target_lines(
        self, result: CythonDocumentation, effective: Mapping[str, str | None]
    ) -> StringList:
        """Directives placed before the rendered output; none by default."""
        return StringList()

    def _hint_public_module(
        self, result: CythonDocumentation, subject_name: str, location: str
    ) -> None:
        """Name the source modules when a module directive was given a public name."""
        if not self.renders_module_docstring or result.sources is not None:
            return
        if not any(issue.code == "module-not-found" for issue in result.issues):
            return
        sources = source_modules(subject_name, self.module_aliases)
        if not sources:
            return
        logger.warning(
            "%s is the public name of %s in cython_module_aliases; "
            "document the source module instead.",
            subject_name,
            ", ".join(sources),
            location=location,
        )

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
            if isinstance(issue, ResolutionIssue) and issue.subject is not None:
                # Reported by _render once it is known whether the subject is rendered.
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
        location: str,
    ) -> StringList:
        """Decide skips through events, then generate the domain directives."""
        annotation = self._annotation()
        options = _event_options(effective, member_options, annotation=annotation)
        kept = rendered_entries(
            result.entries, lambda entry: decide_skip(app, entry, options)
        )
        self._log_subject_issues(result, kept, location)
        declarations = tuple(entry.declaration for entry in kept)
        logger.debug(
            "Cython %s %s emitted object counts: %s",
            self.subject,
            self.arguments[0],
            dict(count_declarations(declarations)),
        )
        source_links = get_source_link_settings(app).enabled
        source_locations = source_links or is_linkcode_enabled(app)
        rendering = Rendering(
            app=app,
            signature_style=signature_style,
            event_options=options,
            index_flags=tuple(flag for flag in _INDEX_OPTIONS if flag in effective),
            content_target=next(
                (e.declaration.qualified_name for e in kept if e.is_target), None
            ),
            class_content=self.class_content,
            class_signature=get_class_signature(app),
            docstring_signature=get_docstring_signature(app),
            typehints=get_typehints(app),
            typehints_target=get_typehints_description_target(app),
            type_aliases=get_type_aliases(app),
            source_links=source_links,
            source_locations=source_locations,
            source_roots=source_roots(app) if source_locations else (),
            type_imports=_type_imports(result, self.module_aliases),
            canonical_prefix=(
                None
                if result.source_module_name is None
                else (result.module_name, result.source_module_name)
            ),
            no_value="no-value" in effective,
            annotation=annotation,
            show_inheritance=member_options.show_inheritance,
            class_bases=dict(result.class_bases),
            class_members=dict(result.class_members),
            class_mro=dict(result.class_mro),
            docstring_sources=dict(result.docstring_sources),
            target_object_type=(
                "decorator" if getattr(self, "object_kind", None) == "decorator" else None
            ),
        )
        generated = StringList()
        if self.renders_module_docstring:
            self._module_docstring_rst(app, result, options, generated)
            self._append_content(generated, indent="")
        DeclarationRenderer(
            rendering,
            generated,
            lambda lines, indent: self._append_content(lines, indent=indent),
        ).render(kept)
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
                parse_rst_into(generated, container, document)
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

    def _log_subject_issues(
        self,
        result: CythonDocumentation,
        kept: tuple[DocumentationEntry, ...],
        location: str,
    ) -> None:
        """Report issues about one declaration only when it is rendered."""
        rendered = {entry.declaration.qualified_name for entry in kept}
        for issue in result.issues:
            if not isinstance(issue, ResolutionIssue) or issue.subject is None:
                continue
            if issue.subject not in rendered:
                logger.debug(
                    "Not reporting %s for %s: it is not rendered", issue.code, issue.subject
                )
                continue
            self._log_issue(issue, location)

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
        lines = docstring_lines(result.module_docstring)
        lines = process_docstring(app, "module", result.module_name, options, lines)
        if not any(line.strip() for line in lines):
            logger.debug("No module docstring rendered for %s", result.module_name)
            return
        path = result.module_docstring_path or (
            result.sources.pyx_path or result.sources.pxd_path if result.sources else None
        )
        source = str(path) if path is not None else self.get_location()
        first_line = (result.module_docstring_line or 1) - 1
        original_count = len(docstring_lines(result.module_docstring))
        append_docstring(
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



def _type_imports(
    result: CythonDocumentation, aliases: Mapping[str, str]
) -> dict[str, str]:
    """Map the names a module imports to the qualified names they stand for.

    Cython spells a type by its declared name, so ``cimport Point as P`` also maps
    ``Point``, unless the module binds that name itself. Names in aliased modules map
    to their public names (``cython_module_aliases``).
    """
    mapping = {
        imported.local_name: public_name(
            f"{imported.module_name}.{imported.imported_name}", aliases
        )
        for imported in result.imports
    }
    own = {
        entry.declaration.qualified_name.removeprefix(f"{result.module_name}.")
        for entry in result.entries
    }
    for imported in result.imports:
        name = imported.imported_name
        if name not in mapping and name not in own:
            mapping[name] = public_name(f"{imported.module_name}.{name}", aliases)
            logger.debug(
                "Imported %s is also known by its declared name %s", imported.local_name, name
            )
    logger.debug("Type imports of %s: %s", result.module_name, mapping)
    return mapping


def _event_options(
    effective: Mapping[str, str | None],
    member_options: MemberOptions,
    *,
    annotation: str | None = None,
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
    if member_options.inherited_members is not None:
        values["inherited-members"] = set(member_options.inherited_members)
    if member_options.show_inheritance:
        values["show-inheritance"] = True
    if annotation is not None:
        values["annotation"] = annotation
    return CythonEventOptions(values)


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


class AutoCython(_ParserBackedDirective):
    """Render a Cython module's docstring and declarations through the Cython domain."""

    renders_module_docstring = True

    accepted_options = frozenset(_MODULE_OPTIONS)
    # ``synopsis``, ``platform`` and ``deprecated`` are per directive, as autodoc's
    # ``automodule`` takes them; they have no defaults.
    option_spec: ClassVar[OptionSpec] = {
        **_defaultable_option_spec(_MODULE_OPTIONS),
        "signature-style": _signature_style_option,
        "synopsis": directives.unchanged,
        "platform": directives.unchanged,
        "deprecated": directives.flag,
    }

    def _target_lines(
        self, result: CythonDocumentation, effective: Mapping[str, str | None]
    ) -> StringList:
        """Emit the ``cython:module`` target ahead of the module docstring."""
        lines = StringList()
        if result.sources is None:
            return lines
        source, line = self.state_machine.get_source_and_line(self.lineno)
        offset = (line or 1) - 1
        logger.debug("Emitting the cython:module target for %s", result.module_name)
        # ``:auto:`` lets a module documented on several pages keep one target.
        texts = [f".. cython:module:: {result.module_name}", "   :auto:"]
        if result.source_module_name is not None:
            texts.append(f"   :canonical: {result.source_module_name}")
        if result.sources.pyx_path is not None:
            texts.append("   :python-type: module")
        else:
            logger.debug(
                "Cython module %s has no .pyx; not a Python module", result.module_name
            )
        for option in ("synopsis", "platform"):
            if self.options.get(option):
                texts.append(f"   :{option}: {self.options[option]}")
        if "deprecated" in self.options:
            texts.append("   :deprecated:")
        texts.extend(f"   :{flag}:" for flag in _INDEX_OPTIONS if flag in effective)
        texts.append("")
        for text in texts:
            lines.append(text, source, offset)
        return lines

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
        return document_cython_module(
            subject_name,
            search_paths,
            options=options,
            inherit_docstrings=self.inherit_docstrings,
        )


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
            inherit_docstrings=self.inherit_docstrings,
            module_aliases=self.module_aliases,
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
    accepted_options = frozenset(_CLASS_OPTIONS)
    members_parser = staticmethod(_class_members_option)
    option_spec: ClassVar[OptionSpec] = {
        **_AutoCythonObject.option_spec,
        **_defaultable_option_spec(_CLASS_OPTIONS),
    }


class AutoCythonMethod(_AutoCythonObject):
    """``cython:automethod``: one method of an extension type or Python class."""

    subject = "method"
    object_kind = "method"


class AutoCythonFunction(_AutoCythonObject):
    """``cython:autofunction``: one module-level function."""

    subject = "function"
    object_kind = "function"


class AutoCythonDecorator(_AutoCythonObject):
    """``cython:autodecorator``: one module-level function documented as a decorator."""

    subject = "decorator"
    object_kind = "decorator"


class _AutoCythonAssignment(_AutoCythonObject):
    """Directives of autodoc's assignment kinds, which take ``no-value`` and ``annotation``."""

    accepted_options = frozenset(_ASSIGNMENT_OPTIONS)
    option_spec: ClassVar[OptionSpec] = {
        **_AutoCythonObject.option_spec,
        **_defaultable_option_spec(_ASSIGNMENT_OPTIONS),
        "annotation": directives.unchanged,
    }
    annotates = True


class AutoCythonData(_AutoCythonAssignment):
    """``cython:autodata``: one module-level ``cdef`` variable."""

    subject = "data"
    object_kind = "data"


class AutoCythonAttribute(_AutoCythonAssignment):
    """``cython:autoattribute``: one field of a class, struct, or union."""

    subject = "attribute"
    object_kind = "attribute"


class AutoCythonProperty(_AutoCythonObject):
    """``cython:autoproperty``: one property of an extension type or Python class."""

    subject = "property"
    object_kind = "property"


class AutoCythonException(AutoCythonClass):
    """``cython:autoexception``: one exception class (Python or ``cdef``), with members."""

    subject = "exception"
    object_kind = "exception"


class AutoCythonType(_AutoCythonAssignment):
    """``cython:autotype``: one struct, union, enum, or ctypedef with its members.

    It accepts ``annotation`` and ignores it, as autodoc's ``autotype`` does.
    """

    annotates = False

    subject = "type"
    object_kind = "type"


# Directive names inside the ``cython`` domain.
AUTO_OBJECT_DIRECTIVES: dict[str, type[_AutoCythonObject]] = {
    "autoclass": AutoCythonClass,
    "automethod": AutoCythonMethod,
    "autofunction": AutoCythonFunction,
    "autodecorator": AutoCythonDecorator,
    "autodata": AutoCythonData,
    "autoattribute": AutoCythonAttribute,
    "autoproperty": AutoCythonProperty,
    "autoexception": AutoCythonException,
    "autotype": AutoCythonType,
}


# Module directives inside the ``cython`` domain: aliases of ``autocython``.
AUTO_MODULE_DIRECTIVES: dict[str, type[_ParserBackedDirective]] = {
    "automodule": AutoCython,
}


def register_directives(app: Sphinx) -> None:
    """Register ``autocython`` and the ``cython:auto*`` directives with ``app``."""
    logger.debug("Registering the autocython directive")
    app.add_directive("autocython", _bind_to_app(AutoCython, app))
    for name, directive in {**AUTO_MODULE_DIRECTIVES, **AUTO_OBJECT_DIRECTIVES}.items():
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
