"""Prepare Cython declaration records for Sphinx documentation."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Final, Literal

from cython_sphinx_plugin.cython_core.model import (
    DECLARATION_KINDS,
    Declaration,
    ImportedName,
    ModuleParseResult,
    ParseDiagnostic,
)
from cython_sphinx_plugin.cython_core.parser import parse_module_sources
from cython_sphinx_plugin.services.inheritance import (
    C_TYPE_KINDS,
    BaseResolver,
    DocstringSource,
    ResolvedBase,
    inherited_docstring,
    has_members,
    inherited_members as inherited_members_of,
    is_c_type,
    is_class,
    is_python_visible,
    short_name,
    unresolved_base_issue,
)
from cython_sphinx_plugin.services.imported_members import imported_declarations
from cython_sphinx_plugin.services.module_aliases import source_modules
from cython_sphinx_plugin.services import python_visibility
from cython_sphinx_plugin.services.source_resolver import (
    ModuleResolution,
    ModuleSources,
    ResolutionIssue,
    SourceSearchPaths,
    resolve_module_source,
)

ObjectKind = Literal[
    "class",
    "method",
    "function",
    "decorator",
    "data",
    "attribute",
    "property",
    "exception",
    "type",
]
MemberOrder = Literal["alphabetical", "bysource", "groupwise"]
SkipReason = Literal[
    "excluded", "extern", "undocumented", "private", "special", "not-in-all"
]
ParentKind = Literal["module", "class"]

logger = logging.getLogger(__name__)

# Name components a target needs after its module: ``Class.method`` for a method.
_OBJECT_COMPONENTS: dict[str, int] = {
    "class": 1,
    "method": 2,
    "function": 1,
    "decorator": 1,
    "data": 1,
    "attribute": 2,
    "property": 2,
    "exception": 1,
    "type": 1,
}


# autodoc's pattern for special ``__name__`` members.
_SPECIAL_MEMBER = re.compile(r"^__\S+__$")
# A ``:meta <name>:`` docstring field line, as autodoc's ``separate_metadata`` reads it.
_META_FIELD = re.compile(r"^\s*:meta\s+([^:\s]+)\s*:")


class _All:
    """Sentinel for "every member": contains every name, like autodoc's ``ALL``."""

    _instance: _All | None = None

    def __new__(cls) -> _All:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __contains__(self, item: object) -> bool:
        return True

    def __repr__(self) -> str:
        return "ALL"


ALL: Final = _All()
MemberSelection = _All | tuple[str, ...] | None


@dataclass(frozen=True)
class MemberOptions:
    """autodoc-style member selection options; ``None`` means the option is absent."""

    members: MemberSelection = None
    undoc_members: bool = False
    private_members: MemberSelection = None
    special_members: MemberSelection = None
    exclude_members: frozenset[str] = field(default_factory=frozenset)
    extern_members: bool = False
    member_order: MemberOrder = "alphabetical"
    # Class names whose members are not inherited; None: inherited members are off.
    # The option without a value is ``frozenset({"object"})``.
    inherited_members: frozenset[str] | None = None
    show_inheritance: bool = False
    # Module directives only: ignore the module's ``__all__``; document imported names.
    ignore_module_all: bool = False
    imported_members: bool = False


@dataclass(frozen=True)
class DocumentationEntry:
    """One candidate declaration and the default decision on whether to skip it."""

    declaration: Declaration
    default_skip: bool = False
    skip_reason: SkipReason | None = None
    parent_kind: ParentKind | None = None
    is_target: bool = False
    # The base class defining an inherited member; None for own members.
    inherited_from: str | None = None
    # Where the docstring was written when it is not at the declaration (inherited).
    docstring_path: Path | None = None
    docstring_line: int | None = None
    # Whether Python code can see it: registered in the py domain too.
    python_visible: bool = False


@dataclass(frozen=True)
class CythonDocumentation:
    """Resolved declarations, source dependencies, counts, and diagnostics.

    ``entries`` holds every candidate with its default skip decision;
    ``declarations`` is the subset rendered when no event handler intervenes.
    """

    module_name: str
    sources: ModuleSources | None
    declarations: tuple[Declaration, ...]
    source_files: tuple[Path, ...]
    emitted_counts: tuple[tuple[str, int], ...]
    unmatched_members: tuple[str, ...]
    issues: tuple[ResolutionIssue | ParseDiagnostic, ...]
    raw_diagnostics: str = ""
    entries: tuple[DocumentationEntry, ...] = ()
    module_docstring: str | None = None
    module_docstring_path: Path | None = None
    module_docstring_line: int | None = None
    # The resolved bases of each documented class, when show-inheritance is on.
    class_bases: tuple[tuple[str, tuple[ResolvedBase, ...]], ...] = ()
    # Every member of each documented class, selected or not: own members first,
    # then members found through its bases (for constructors and their docstrings).
    class_members: tuple[tuple[str, tuple[Declaration, ...]], ...] = ()
    # The short names of each documented class and its bases in resolution order.
    class_mro: tuple[tuple[str, tuple[str, ...]], ...] = ()
    # Where inherited docstrings were written, by the inheriting declaration's name.
    docstring_sources: tuple[tuple[str, DocstringSource], ...] = ()
    # The module's literal ``__all__`` (whatever the options); None when absent.
    module_all: tuple[str, ...] | None = None
    # Names the module binds with ``from m import X`` / ``from m cimport X``.
    imports: tuple[ImportedName, ...] = ()
    # The module whose sources were parsed, when the documentation is renamed to a
    # public module by ``cython_module_aliases``; None when not renamed.
    source_module_name: str | None = None


def document_cython_module(
    module_name: str,
    search_paths: SourceSearchPaths,
    *,
    options: MemberOptions,
    inherit_docstrings: bool = True,
) -> CythonDocumentation:
    """Resolve and parse one module, then select its members like autodoc."""
    resolution = resolve_module_source(module_name, search_paths)
    if resolution.sources is None:
        return _unresolved_documentation(module_name, resolution.issues)

    parsed = parse_module_sources(resolution.sources, resolution.include_dirs)
    resolver = BaseResolver(
        module_name, parsed.declarations, search_paths, parsed=parsed
    )
    module_declarations, module_all = _module_declarations(
        module_name, parsed, options, resolver
    )
    sources: dict[str, DocstringSource] = {}
    declarations, scope = _module_inheritance_scope(
        module_declarations,
        options,
        resolver,
        sources,
        inherit_docstrings,
        module_all=module_all,
    )
    inheritance = _apply_inheritance(
        module_name,
        declarations,
        resolver,
        scope=scope,
        inherited_members=options.inherited_members,
        inherit_docstrings=inherit_docstrings,
        sources=sources,
    )
    selection = _select_module_members(
        inheritance.declarations, options, module_all=module_all
    )
    return _parsed_documentation(
        module_name, resolution, parsed, inheritance.annotate(selection, options)
    )


def hides_value(declaration: Declaration) -> bool:
    """Return whether the docstring has a ``:meta hide-value:`` field."""
    _, meta = _split_meta_fields(declaration.docstring)
    return "hide-value" in meta


def _module_declarations(
    module_name: str,
    parsed: ModuleParseResult,
    options: MemberOptions,
    resolver: BaseResolver,
) -> tuple[tuple[Declaration, ...], tuple[str, ...] | None]:
    """Return the module's declarations with the wanted imports, and its ``__all__``.

    An imported name is documented when ``imported-members`` is set, when ``__all__``
    lists it, or when ``:members:`` names it, as in autodoc.
    """
    module_all = None if options.ignore_module_all else parsed.module_all
    members = options.members

    def wanted(name: str) -> bool:
        if isinstance(members, _All):
            return options.imported_members or (
                module_all is not None and name in module_all
            )
        return members is not None and name in members

    imported = imported_declarations(module_name, parsed, wanted, resolver)
    resolver.add_declarations(imported)
    logger.debug(
        "Module %s: __all__ %s; imported declarations %s",
        module_name,
        module_all,
        [item.qualified_name for item in imported],
    )
    return (*parsed.declarations, *imported), module_all


def document_cython_object(
    target: str,
    search_paths: SourceSearchPaths,
    *,
    object_kind: ObjectKind,
    module_name: str | None = None,
    options: MemberOptions | None = None,
    inherit_docstrings: bool = True,
    module_aliases: Mapping[str, str] | None = None,
) -> CythonDocumentation:
    """Resolve the module of one class, method, or function and select it.

    Without ``options`` only the target itself is selected. With ``module_aliases``,
    a public module name also finds the object in a source module that declares it;
    the result stays in source names.
    """
    options = options or MemberOptions()
    if object_kind not in _OBJECT_COMPONENTS:
        raise ValueError(f"Unsupported Cython object kind: {object_kind!r}")

    lookup = _resolve_object_module(
        target, search_paths, object_kind, module_name, module_aliases or {}
    )
    resolution = lookup.resolution
    if resolution is None or resolution.sources is None:
        return _unresolved_documentation(lookup.qualified_target, lookup.issues)

    parsed = parse_module_sources(resolution.sources, resolution.include_dirs)
    scope, inherited = _object_inheritance_scope(
        lookup.qualified_target, object_kind, options, parsed.declarations
    )
    inheritance = _apply_inheritance(
        resolution.module_name,
        parsed.declarations,
        BaseResolver(resolution.module_name, parsed.declarations, search_paths),
        scope=scope,
        inherited_members=inherited,
        inherit_docstrings=inherit_docstrings,
    )
    selection = _select_object(
        inheritance.declarations, lookup.qualified_target, object_kind, options
    )
    return _parsed_documentation(
        resolution.module_name,
        resolution,
        parsed,
        inheritance.annotate(selection, options),
    )


def rendered_entries(
    entries: tuple[DocumentationEntry, ...],
    skip: Callable[[DocumentationEntry], bool],
) -> tuple[DocumentationEntry, ...]:
    """Return the entries kept by ``skip``, dropping members of skipped classes.

    ``skip`` is consulted only for entries whose enclosing class is rendered, so
    a class must precede its members in ``entries``.
    """
    kept: list[DocumentationEntry] = []
    dropped: set[str] = set()
    for entry in entries:
        declaration = entry.declaration
        if declaration.member_parent in dropped:
            logger.debug(
                "Dropping %s: its class %s is not rendered",
                declaration.qualified_name,
                declaration.member_parent,
            )
            dropped.add(declaration.qualified_name)
            continue
        if skip(entry):
            dropped.add(declaration.qualified_name)
            continue
        kept.append(entry)
    return tuple(kept)


def count_declarations(
    declarations: tuple[Declaration, ...],
) -> tuple[tuple[str, int], ...]:
    """Count declarations per declaration kind, in ``DECLARATION_KINDS`` order."""
    return tuple(
        (kind, sum(declaration.kind == kind for declaration in declarations))
        for kind in DECLARATION_KINDS
    )


@dataclass(frozen=True)
class _Selection:
    """Candidate entries, unmatched member names, and selection problems."""

    entries: tuple[DocumentationEntry, ...] = ()
    unmatched_members: tuple[str, ...] = ()
    issues: tuple[ResolutionIssue, ...] = ()
    extra_source_files: tuple[Path, ...] = ()
    class_bases: tuple[tuple[str, tuple[ResolvedBase, ...]], ...] = ()
    class_members: tuple[tuple[str, tuple[Declaration, ...]], ...] = ()
    class_mro: tuple[tuple[str, tuple[str, ...]], ...] = ()
    docstring_sources: tuple[tuple[str, DocstringSource], ...] = ()


@dataclass(frozen=True)
class _Inheritance:
    """Declarations with inherited members and docstrings, and what they came from."""

    declarations: tuple[Declaration, ...]
    resolver: BaseResolver
    inherited_from: tuple[tuple[str, str], ...] = ()
    docstring_sources: tuple[tuple[str, DocstringSource], ...] = ()

    def annotate(self, selection: _Selection, options: MemberOptions) -> _Selection:
        """Attach inheritance details, base warnings, and base sources to a selection."""
        inherited_from = dict(self.inherited_from)
        sources = dict(self.docstring_sources)
        entries = tuple(
            _annotated_entry(entry, inherited_from, sources) for entry in selection.entries
        )
        # Only classes rendered by default; event handlers may still skip some, so
        # the base warnings carry their class as ``subject``.
        classes = [
            entry.declaration
            for entry in rendered_entries(entries, lambda entry: entry.default_skip)
            if is_class(entry.declaration)
        ]
        logger.debug(
            "Inheritance details for rendered classes: %s",
            [declaration.qualified_name for declaration in classes],
        )
        issues: list[ResolutionIssue] = []
        if options.inherited_members is not None:
            for declaration in classes:
                issue = unresolved_base_issue(
                    declaration, self.resolver, options.inherited_members
                )
                if issue is not None:
                    issues.append(issue)
        class_bases: tuple[tuple[str, tuple[ResolvedBase, ...]], ...] = ()
        if options.show_inheritance or options.inherited_members is not None:
            class_bases = tuple(
                (declaration.qualified_name, self.resolver.direct_bases(declaration))
                for declaration in classes
            )
        class_members = tuple(
            (declaration.qualified_name, self._all_members(declaration))
            for declaration in classes
        )
        class_mro = tuple(
            (
                declaration.qualified_name,
                tuple(short_name(base.name) for base in self.resolver.linearize(declaration)),
            )
            for declaration in classes
        )
        return replace(
            selection,
            entries=entries,
            issues=(*selection.issues, *issues),
            extra_source_files=self.resolver.source_files,
            class_bases=class_bases,
            class_members=class_members,
            class_mro=class_mro,
            docstring_sources=self.docstring_sources,
        )

    def _all_members(self, class_declaration: Declaration) -> tuple[Declaration, ...]:
        name = class_declaration.qualified_name
        members = [item for item in self.declarations if item.member_parent == name]
        if not class_declaration.bases:
            return tuple(members)
        seen = {short_name(item.qualified_name) for item in members}
        for base in self.resolver.linearize(class_declaration):
            for member in self.resolver.members(base.name):
                member_name = short_name(member.qualified_name)
                if member_name not in seen:
                    seen.add(member_name)
                    members.append(member)
        logger.debug("All members of %s: %d", name, len(members))
        return tuple(members)


def _annotated_entry(
    entry: DocumentationEntry,
    inherited_from: dict[str, str],
    sources: dict[str, DocstringSource],
) -> DocumentationEntry:
    name = entry.declaration.qualified_name
    source = sources.get(name)
    if name not in inherited_from and source is None:
        return entry
    return replace(
        entry,
        inherited_from=inherited_from.get(name),
        docstring_path=source.path if source else None,
        docstring_line=source.line if source else None,
    )


def _module_inheritance_scope(
    declarations: tuple[Declaration, ...],
    options: MemberOptions,
    resolver: BaseResolver,
    sources: dict[str, DocstringSource],
    inherit_docstrings: bool,
    *,
    module_all: tuple[str, ...] | None = None,
) -> tuple[tuple[Declaration, ...], frozenset[str]]:
    """Return the declarations and the classes that can be rendered.

    Selection runs as if every declaration were documented, so only the name,
    ``extern``, and exclusion rules decide; inheritance work is limited to these
    classes, because the bases of the others are never needed. autodoc inherits
    a docstring before deciding privacy, so a private class without one first
    gets its inherited class docstring (a ``:meta public:`` field there makes it
    public), and selection runs again only when that happened.
    """
    undocumented = replace(options, undoc_members=True)
    selection = _select_module_members(declarations, undocumented, module_all=module_all)
    if inherit_docstrings:
        inherited = _with_private_class_docstrings(
            declarations, selection, resolver, sources
        )
        if inherited is not declarations:
            declarations = inherited
            selection = _select_module_members(
                declarations, undocumented, module_all=module_all
            )
    kept = rendered_entries(selection.entries, lambda entry: entry.default_skip)
    names = frozenset(
        entry.declaration.qualified_name for entry in kept if is_class(entry.declaration)
    )
    logger.debug("Classes in the inheritance scope: %s", sorted(names))
    return declarations, names


def _object_inheritance_scope(
    qualified_target: str,
    object_kind: ObjectKind,
    options: MemberOptions,
    declarations: tuple[Declaration, ...],
) -> tuple[frozenset[str], frozenset[str] | None]:
    """Return the classes and inherited-members value for one documented object.

    A class needs its own inheritance. A method of the class itself needs its
    class's bases only for a blank docstring; a method the class does not define
    needs the members it inherits, so that it can be named as autodoc allows. A
    module-level function needs none.
    """
    if object_kind in ("class", "exception"):
        return frozenset({qualified_target}), options.inherited_members
    if object_kind != "method":
        return frozenset(), None
    owner = qualified_target.rpartition(".")[0]
    own = next(
        (item for item in declarations if item.qualified_name == qualified_target), None
    )
    if own is None:
        logger.debug("Method %s is not defined by %s; inheriting it", qualified_target, owner)
        return frozenset({owner}), frozenset()
    if not (own.docstring or "").strip():
        logger.debug("Method %s has no docstring; inheriting one", qualified_target)
        return frozenset({owner}), None
    logger.debug("Method %s is documented by %s; no inheritance", qualified_target, owner)
    return frozenset(), None


def _with_private_class_docstrings(
    declarations: tuple[Declaration, ...],
    selection: _Selection,
    resolver: BaseResolver,
    sources: dict[str, DocstringSource],
) -> tuple[Declaration, ...]:
    """Give private classes without a docstring their inherited class docstring.

    Returns ``declarations`` itself when no class received one; only class
    docstrings are inherited here, and only for these classes.
    """
    candidates = {
        entry.declaration.qualified_name
        for entry in selection.entries
        if entry.skip_reason == "private"
        and is_class(entry.declaration)
        and entry.declaration.bases
        and not (entry.declaration.docstring or "").strip()
    }
    if not candidates:
        return declarations
    logger.debug("Private classes that may inherit a docstring: %s", sorted(candidates))
    classes = {
        item.qualified_name: item for item in declarations if item.qualified_name in candidates
    }
    updated = tuple(
        _with_inherited_docstring(item, classes, resolver, sources)
        if item.qualified_name in candidates
        else item
        for item in declarations
    )
    if all(new is old for new, old in zip(updated, declarations, strict=True)):
        logger.debug("No private class inherited a docstring")
        return declarations
    return updated


def _apply_inheritance(
    module_name: str,
    declarations: tuple[Declaration, ...],
    resolver: BaseResolver,
    *,
    scope: frozenset[str],
    inherited_members: frozenset[str] | None,
    inherit_docstrings: bool,
    sources: dict[str, DocstringSource] | None = None,
) -> _Inheritance:
    """Add inherited members and docstrings before selection, so filters see them.

    Only the classes in ``scope`` and their members inherit; other base modules are
    not parsed.
    """
    own: list[Declaration] = []
    appended: list[Declaration] = []
    inherited_from: dict[str, str] = {}
    # Docstrings already inherited before the scope was known (private classes).
    sources = dict(sources or {})
    members_by_class: dict[str, list[Declaration]] = {}
    for declaration in declarations:
        if declaration.member_parent is not None:
            members_by_class.setdefault(declaration.member_parent, []).append(declaration)

    classes = {
        item.qualified_name: item
        for item in declarations
        if is_class(item) and item.qualified_name in scope
    }
    for declaration in declarations:
        in_scope = (
            declaration.qualified_name in classes or declaration.member_parent in classes
        )
        own.append(
            _with_inherited_docstring(declaration, classes, resolver, sources)
            if inherit_docstrings and in_scope
            else declaration
        )
    if inherited_members is not None:
        for name, class_declaration in classes.items():
            if not class_declaration.bases:
                continue
            members = inherited_members_of(
                class_declaration,
                members_by_class.get(name, ()),
                resolver,
                inherited_members,
            )
            for member in members:
                declaration = member.declaration
                if inherit_docstrings:
                    declaration = _inherited_member_docstring(
                        declaration, member.defined_in, class_declaration, resolver, sources
                    )
                inherited_from[declaration.qualified_name] = member.defined_in
                appended.append(declaration)
    elif any(item.bases for item in classes.values()):
        logger.debug(
            "inherited-members is off; skipping unresolved bases of %s", module_name
        )
    logger.debug(
        "Inheritance in %s: %d inherited member(s), %d inherited docstring(s)",
        module_name,
        len(appended),
        len(sources),
    )
    return _Inheritance(
        declarations=(*own, *appended),
        resolver=resolver,
        inherited_from=tuple(inherited_from.items()),
        docstring_sources=tuple(sources.items()),
    )


def _with_inherited_docstring(
    declaration: Declaration,
    classes: dict[str, Declaration],
    resolver: BaseResolver,
    sources: dict[str, DocstringSource],
) -> Declaration:
    if (declaration.docstring or "").strip():
        return declaration
    if is_class(declaration):
        if not declaration.bases:
            return declaration
        found = inherited_docstring(None, resolver.linearize(declaration), resolver)
    else:
        owner = classes.get(declaration.member_parent or "")
        if owner is None or not owner.bases:
            return declaration
        found = inherited_docstring(
            short_name(declaration.qualified_name), resolver.linearize(owner), resolver
        )
    if found is None:
        return declaration
    docstring, source = found
    sources[declaration.qualified_name] = source
    return replace(declaration, docstring=docstring)


def _inherited_member_docstring(
    declaration: Declaration,
    defined_in: str,
    subclass: Declaration,
    resolver: BaseResolver,
    sources: dict[str, DocstringSource],
) -> Declaration:
    if (declaration.docstring or "").strip():
        return declaration
    order = resolver.linearize(subclass)
    names = [base.name for base in order]
    later = order[names.index(defined_in) + 1 :] if defined_in in names else ()
    found = inherited_docstring(short_name(declaration.qualified_name), later, resolver)
    if found is None:
        return declaration
    docstring, source = found
    sources[declaration.qualified_name] = source
    return replace(declaration, docstring=docstring)


def _select_module_members(
    declarations: tuple[Declaration, ...],
    options: MemberOptions,
    *,
    module_all: tuple[str, ...] | None = None,
) -> _Selection:
    members = options.members
    if members is None:
        logger.debug("No :members: requested; no member candidates")
        return _Selection()
    c_types = _c_type_names(declarations)
    if isinstance(members, _All):
        candidates = [(item, False) for item in declarations]
        entries = _member_entries(candidates, options, c_types, module_all=module_all)
        return _Selection(
            entries=_order_entries(entries, options.member_order, module_all=module_all)
        )

    listed = {
        item.qualified_name
        for item in declarations
        if any(_matches_member(item.qualified_name, member) for member in members)
    }
    listed_classes = {
        item.qualified_name
        for item in declarations
        if has_members(item) and item.qualified_name in listed
    }
    candidates = [
        (item, item.qualified_name in listed)
        for item in declarations
        if item.qualified_name in listed or item.member_parent in listed_classes
    ]
    unmatched = tuple(
        member
        for member in members
        if not any(_matches_member(item.qualified_name, member) for item in declarations)
    )
    logger.debug(
        "Listed Cython members %s matched %s; unmatched: %s",
        members,
        sorted(listed),
        unmatched,
    )
    entries = _order_entries(
        _member_entries(candidates, options, c_types),
        options.member_order,
        module_all=module_all,
    )
    return _Selection(entries=entries, unmatched_members=unmatched)


def _c_type_names(declarations: tuple[Declaration, ...]) -> frozenset[str]:
    """Return the qualified names of the C types (struct, union, enum)."""
    return frozenset(item.qualified_name for item in declarations if is_c_type(item))


def _member_entries(
    candidates: list[tuple[Declaration, bool]],
    options: MemberOptions,
    c_types: frozenset[str],
    *,
    module_all: tuple[str, ...] | None = None,
) -> tuple[DocumentationEntry, ...]:
    entries = []
    for declaration, listed in candidates:
        if declaration.member_parent in c_types:
            reason = _c_type_member_reason(declaration, options)
        else:
            reason = _skip_reason(
                declaration, options, listed=listed, module_all=module_all
            )
        parent_kind: ParentKind = (
            "module" if declaration.member_parent is None else "class"
        )
        logger.debug(
            "Candidate %s: skip=%s reason=%s listed=%s",
            declaration.qualified_name,
            reason is not None,
            reason,
            listed,
        )
        entries.append(
            DocumentationEntry(
                declaration=declaration,
                default_skip=reason is not None,
                skip_reason=reason,
                parent_kind=parent_kind,
            )
        )
    return tuple(entries)


def _c_type_member_reason(
    declaration: Declaration, options: MemberOptions
) -> SkipReason | None:
    """Skip a field or value of a C type only when ``exclude-members`` names it.

    C types document their fields and values as part of their definition, as the
    C domain does, so the docstring and privacy rules do not apply to them.
    """
    reason: SkipReason | None = (
        "excluded"
        if short_name(declaration.qualified_name) in options.exclude_members
        else None
    )
    logger.debug(
        "Member %s of C type %s is part of its definition; skip reason: %s",
        declaration.qualified_name,
        declaration.member_parent,
        reason,
    )
    return reason


def _skip_reason(
    declaration: Declaration,
    options: MemberOptions,
    *,
    listed: bool,
    module_all: tuple[str, ...] | None = None,
) -> SkipReason | None:
    """Classify a member like autodoc's ``_should_keep_member``; None keeps it.

    With a module ``__all__``, a Python-visible module member it does not list is
    skipped first; C-level declarations are not affected.
    """
    name = short_name(declaration.qualified_name)
    if (
        module_all is not None
        and declaration.member_parent is None
        and is_python_visible(declaration)
        and name not in module_all
    ):
        logger.debug("Skipping %s: not in __all__", declaration.qualified_name)
        return "not-in-all"
    if name in options.exclude_members:
        return "excluded"
    if declaration.visibility == "extern" and not options.extern_members:
        return "extern"

    text, meta = _split_meta_fields(declaration.docstring)
    has_doc = bool(text.strip()) or options.undoc_members
    if listed:
        return None if has_doc else "undocumented"

    if _SPECIAL_MEMBER.match(name):
        return _selected_reason(name, options.special_members, has_doc, "special")
    if "private" in meta or ("public" not in meta and name.startswith("_")):
        return _selected_reason(name, options.private_members, has_doc, "private")
    return None if has_doc else "undocumented"


def _selected_reason(
    name: str,
    selection: MemberSelection,
    has_doc: bool,
    reason: SkipReason,
) -> SkipReason | None:
    if selection is None or name not in selection:
        return reason
    return None if has_doc else "undocumented"


def _split_meta_fields(docstring: str | None) -> tuple[str, set[str]]:
    """Return the docstring without ``:meta ...:`` lines and the meta field names."""
    if not docstring:
        return "", set()
    kept: list[str] = []
    meta: set[str] = set()
    for line in docstring.splitlines():
        match = _META_FIELD.match(line)
        if match:
            meta.add(match.group(1))
        else:
            kept.append(line)
    return "\n".join(kept), meta


# autodoc's ``member_order`` ranks for ``groupwise`` ordering: module 0, exception 10,
# class 20, function 30, data 40, method 50, property and attribute 60.
_GROUP_RANKS: dict[str, int] = {
    "exception": 10,
    "class": 20,
    "function": 30,
    "data": 40,
    "method": 50,
    "attribute": 60,
}


def _order_entries(
    entries: tuple[DocumentationEntry, ...],
    member_order: MemberOrder,
    *,
    module_all: tuple[str, ...] | None = None,
) -> tuple[DocumentationEntry, ...]:
    """Order each level of the class tree; members follow their class depth-first.

    The tree comes from ``member_parent``, not from adjacency in parser output. In
    ``bysource`` order, module members listed in ``__all__`` come first in its order.
    """
    all_ranks: dict[str, int] = {}
    for rank, name in enumerate(module_all or ()):
        all_ranks.setdefault(name, rank)
    names = {entry.declaration.qualified_name for entry in entries}
    # Fields and enum values are part of their C type's definition: keep them in order.
    c_types = {
        entry.declaration.qualified_name for entry in entries if is_c_type(entry.declaration)
    }
    children: dict[str | None, list[tuple[int, DocumentationEntry]]] = {}
    for index, entry in enumerate(entries):
        parent = entry.declaration.member_parent
        children.setdefault(parent if parent in names else None, []).append(
            (index, entry)
        )

    def key(item: tuple[int, DocumentationEntry]) -> tuple[int, str, int]:
        index, entry = item
        if member_order == "bysource" and all_ranks and entry.declaration.member_parent is None:
            name = short_name(entry.declaration.qualified_name)
            return (all_ranks.get(name, len(module_all or ())), "", index)
        if member_order == "bysource" or entry.declaration.member_parent in c_types:
            return (0, "", index)
        name = short_name(entry.declaration.qualified_name)
        rank = _group_rank(entry.declaration) if member_order == "groupwise" else 0
        return (rank, name, index)

    ordered: list[DocumentationEntry] = []
    visited: set[str | None] = set()

    def walk(parent: str | None) -> None:
        if parent in visited:
            return
        visited.add(parent)
        for _, entry in sorted(children.get(parent, []), key=key):
            ordered.append(entry)
            walk(entry.declaration.qualified_name)

    walk(None)
    if logger.isEnabledFor(logging.DEBUG):
        ranks = (
            [
                (entry.declaration.qualified_name, _group_rank(entry.declaration))
                for entry in entries
            ]
            if member_order == "groupwise"
            else []
        )
        logger.debug(
            "Ordered %d Cython entries by %s: %s; ranks: %s",
            len(ordered),
            member_order,
            [entry.declaration.qualified_name for entry in ordered],
            ranks,
        )
    return tuple(ordered)


def _article(word: str) -> str:
    """Return the indefinite article for ``word``: "an" before a vowel sound."""
    return "an" if word[:1].lower() in "aeiou" else "a"


def _group_rank(declaration: Declaration) -> int:
    kind = declaration.kind
    if kind == "exception":
        return _GROUP_RANKS["exception"]
    if is_class(declaration) or is_c_type(declaration) or kind == "ctypedef":
        return _GROUP_RANKS["class"]
    if kind == "enumerator":
        # A value of an anonymous enum has no parent type: it is module data.
        group = "data" if declaration.member_parent is None else "attribute"
        return _GROUP_RANKS[group]
    if kind == "variable":
        return _GROUP_RANKS["data"]
    if kind in ("field", "property"):
        return _GROUP_RANKS["attribute"]
    if declaration.member_parent is None:
        return _GROUP_RANKS["function"]
    return _GROUP_RANKS["method"]


def _select_object(
    declarations: tuple[Declaration, ...],
    qualified_target: str,
    object_kind: ObjectKind,
    options: MemberOptions,
) -> _Selection:
    named = [item for item in declarations if item.qualified_name == qualified_target]
    if not named:
        logger.debug("No Cython declaration named %s", qualified_target)
        return _Selection(
            issues=(
                ResolutionIssue(
                    "object-not-found",
                    f"No Cython declaration named {qualified_target!r} was found.",
                    severity="warning",
                ),
            )
        )

    matching = tuple(item for item in named if _has_object_kind(item, object_kind))
    if not matching:
        found = ", ".join(sorted({_object_kind_label(item) for item in named}))
        logger.debug(
            "Cython %s is a %s, but a %s was requested",
            qualified_target,
            found,
            object_kind,
        )
        return _Selection(
            issues=(
                ResolutionIssue(
                    "object-kind-mismatch",
                    f"Cython {qualified_target!r} is not {_article(object_kind)} "
                    f"{object_kind} (found: {found}).",
                    severity="warning",
                ),
            )
        )

    logger.debug(
        "Object kind %s matched %d declaration(s) of kinds %s for %s",
        object_kind,
        len(matching),
        sorted({item.kind for item in matching}),
        qualified_target,
    )
    targets = tuple(DocumentationEntry(item, is_target=True) for item in matching)
    direct = [item for item in declarations if item.member_parent == qualified_target]
    c_types = _c_type_names(declarations)
    if object_kind == "type":
        candidates = [(item, False) for item in direct]
        logger.debug(
            "Members of C type %s: %s",
            qualified_target,
            [item.qualified_name for item in direct],
        )
        entries = (*targets, *_member_entries(candidates, options, c_types))
        return _Selection(entries=_order_entries(entries, options.member_order))
    members = options.members
    if object_kind not in ("class", "exception") or members is None:
        return _Selection(entries=targets)

    unmatched: tuple[str, ...] = ()
    if isinstance(members, _All):
        candidates = [(item, False) for item in direct]
    else:
        wanted = {f"{qualified_target}.{member}": member for member in members}
        candidates = [(item, True) for item in direct if item.qualified_name in wanted]
        found_names = {item.qualified_name for item, _ in candidates}
        unmatched = tuple(
            member for name, member in wanted.items() if name not in found_names
        )
    logger.debug(
        "Member candidates of %s: %s; unmatched: %s",
        qualified_target,
        [item.qualified_name for item, _ in candidates],
        unmatched,
    )
    entries = (*targets, *_member_entries(candidates, options, c_types))
    return _Selection(
        entries=_order_entries(entries, options.member_order),
        unmatched_members=unmatched,
    )


# The declaration kinds each object kind documents, besides classes (``is_class``),
# enum values, and functions, which split by whether they have a parent.
_OBJECT_KIND_DECLARATIONS: dict[str, frozenset[str]] = {
    "exception": frozenset({"exception"}),
    "data": frozenset({"variable"}),
    "attribute": frozenset({"field"}),
    "property": frozenset({"property"}),
    "type": C_TYPE_KINDS | {"ctypedef"},
}


def _has_object_kind(declaration: Declaration, object_kind: ObjectKind) -> bool:
    has_parent = declaration.member_parent is not None
    if object_kind == "class":
        return is_class(declaration)
    if declaration.kind == "enumerator":
        # A value of a named enum is an attribute of it; an anonymous one is data.
        return object_kind == ("attribute" if has_parent else "data")
    if object_kind == "decorator":
        # Only a Python-visible module function (``def``, ``cpdef``) can decorate.
        return (
            declaration.kind == "function"
            and not has_parent
            and is_python_visible(declaration)
        )
    if declaration.kind == "function":
        return object_kind in ("function", "method") and has_parent == (
            object_kind == "method"
        )
    return declaration.kind in _OBJECT_KIND_DECLARATIONS.get(object_kind, frozenset())


def _object_kind_label(declaration: Declaration) -> str:
    if declaration.kind == "function":
        if declaration.member_parent is not None:
            return "method"
        return "function" if is_python_visible(declaration) else "cdef function"
    return {
        "extension_type": "extension type",
        "python_class": "Python class",
        "variable": "variable",
        "field": "attribute",
    }.get(declaration.kind, declaration.kind)


@dataclass(frozen=True)
class _ObjectLookup:
    """The fully qualified target and the module resolution chosen for it."""

    qualified_target: str
    resolution: ModuleResolution | None
    issues: tuple[ResolutionIssue, ...]


def _resolve_object_module(
    target: str,
    search_paths: SourceSearchPaths,
    object_kind: ObjectKind,
    module_name: str | None,
    module_aliases: Mapping[str, str],
) -> _ObjectLookup:
    qualified_target = _qualify_target(target, module_name)
    invalid = [
        name for name in (target, module_name)
        if name is not None and not _is_dotted_name(name)
    ]
    if invalid:
        logger.debug("Rejected malformed Cython object name(s) %s", invalid)
        return _ObjectLookup(
            qualified_target,
            None,
            (
                ResolutionIssue(
                    "invalid-object-name",
                    f"Invalid Cython object name: {invalid[0]!r}",
                ),
            ),
        )

    if module_name is not None:
        candidates = [module_name]
    else:
        components = qualified_target.split(".")
        last = len(components) - _OBJECT_COMPONENTS[object_kind]
        candidates = [".".join(components[:end]) for end in range(last, 0, -1)]
    logger.debug(
        "Looking up the module of Cython %s %s (explicit module=%s); candidates: %s",
        object_kind,
        qualified_target,
        module_name is not None,
        candidates,
    )

    if not candidates:
        needed = _OBJECT_COMPONENTS[object_kind]
        logger.debug("Cython %s target %s has no module prefix", object_kind, target)
        return _ObjectLookup(
            qualified_target,
            None,
            (
                ResolutionIssue(
                    "module-not-found",
                    f"Cython {object_kind} target {qualified_target!r} has no module "
                    f"prefix; it needs {needed} name(s) after the module name.",
                ),
            ),
        )

    tried: list[str] = []
    for candidate in candidates:
        found = _aliased_object_module(
            candidate, qualified_target, search_paths, module_aliases
        )
        if found is not None:
            return found
        resolution = resolve_module_source(candidate, search_paths)
        tried.append(candidate)
        codes = [issue.code for issue in resolution.issues]
        logger.debug(
            "Module candidate %s for %s: sources=%s, issues=%s",
            candidate,
            qualified_target,
            resolution.sources is not None,
            codes,
        )
        if (
            resolution.sources is not None
            or search_paths.issues
            or any(code != "module-not-found" for code in codes)
        ):
            logger.debug(
                "Chose module %s for Cython %s %s",
                candidate,
                object_kind,
                qualified_target,
            )
            return _ObjectLookup(qualified_target, resolution, resolution.issues)

    tried_names = ", ".join(repr(name) for name in tried) or "none"
    logger.debug("No module resolved for %s; tried %s", qualified_target, tried_names)
    return _ObjectLookup(
        qualified_target,
        None,
        (
            ResolutionIssue(
                "module-not-found",
                f"No .pxd or .pyx source found for the module of {qualified_target!r} "
                f"(tried modules: {tried_names})",
            ),
        ),
    )


def _aliased_object_module(
    candidate: str,
    qualified_target: str,
    search_paths: SourceSearchPaths,
    module_aliases: Mapping[str, str],
) -> _ObjectLookup | None:
    """Look ``qualified_target`` up in the source modules behind a public ``candidate``.

    A source module is chosen only when it declares the target, renamed to its source
    module; the lookup then works in source names.
    """
    for source in source_modules(candidate, module_aliases):
        source_target = source + qualified_target[len(candidate) :]
        resolution = resolve_module_source(source, search_paths)
        if resolution.sources is None:
            logger.debug("Alias candidate %s of %s has no sources", source, candidate)
            continue
        parsed = parse_module_sources(resolution.sources, resolution.include_dirs)
        declares = any(
            declaration.qualified_name == source_target
            for declaration in parsed.declarations
        )
        logger.debug(
            "Alias candidate %s of %s declares %s: %s",
            source,
            candidate,
            source_target,
            declares,
        )
        if declares:
            return _ObjectLookup(source_target, resolution, resolution.issues)
    return None


def _qualify_target(target: str, module_name: str | None) -> str:
    if module_name is None or target.startswith(f"{module_name}."):
        return target
    return f"{module_name}.{target}"


def _is_dotted_name(name: str) -> bool:
    return bool(name) and all(part.isidentifier() for part in name.split("."))


def _parsed_documentation(
    module_name: str,
    resolution: ModuleResolution,
    parsed: ModuleParseResult,
    selection: _Selection,
) -> CythonDocumentation:
    c_types = _c_type_names(parsed.declarations)
    entries = tuple(
        replace(
            entry,
            python_visible=python_visibility.is_python_visible(entry.declaration, c_types),
        )
        for entry in selection.entries
    )
    logger.debug(
        "Python-visible entries of %s: %d of %d",
        module_name,
        sum(entry.python_visible for entry in entries),
        len(entries),
    )
    kept = rendered_entries(entries, lambda entry: entry.default_skip)
    declarations = tuple(entry.declaration for entry in kept)
    source_files = tuple(sorted({*parsed.source_files, *selection.extra_source_files}))
    return CythonDocumentation(
        module_name=module_name,
        sources=resolution.sources,
        declarations=declarations,
        source_files=source_files,
        emitted_counts=count_declarations(declarations),
        unmatched_members=selection.unmatched_members,
        issues=(*resolution.issues, *parsed.diagnostics, *selection.issues),
        raw_diagnostics=parsed.raw_diagnostics,
        entries=entries,
        module_docstring=parsed.module_docstring,
        module_docstring_path=parsed.module_docstring_path,
        module_docstring_line=parsed.module_docstring_line,
        class_bases=selection.class_bases,
        class_members=selection.class_members,
        class_mro=selection.class_mro,
        docstring_sources=selection.docstring_sources,
        module_all=parsed.module_all,
        imports=parsed.imports,
    )


def _unresolved_documentation(
    qualified_target: str,
    issues: tuple[ResolutionIssue, ...],
) -> CythonDocumentation:
    return CythonDocumentation(
        module_name=qualified_target,
        sources=None,
        declarations=(),
        source_files=(),
        emitted_counts=count_declarations(()),
        unmatched_members=(),
        issues=issues,
    )


def _matches_member(qualified_name: str, member: str) -> bool:
    return qualified_name == member or qualified_name.endswith(f".{member}")
