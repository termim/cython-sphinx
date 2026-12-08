"""Prepare Cython declaration records for Sphinx documentation."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Literal

from cython_sphinx_plugin.cython_core.model import (
    Declaration,
    ModuleParseResult,
    ParseDiagnostic,
)
from cython_sphinx_plugin.cython_core.parser import parse_module_sources
from cython_sphinx_plugin.services.source_resolver import (
    ModuleResolution,
    ModuleSources,
    ResolutionIssue,
    SourceSearchPaths,
    resolve_module_source,
)

ObjectKind = Literal["class", "method", "function"]
MemberOrder = Literal["alphabetical", "bysource", "groupwise"]
SkipReason = Literal["excluded", "extern", "undocumented", "private", "special"]
ParentKind = Literal["module", "class"]

logger = logging.getLogger(__name__)

# Name components a target needs after its module: ``Class.method`` for a method.
_OBJECT_COMPONENTS: dict[str, int] = {"class": 1, "method": 2, "function": 1}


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


@dataclass(frozen=True)
class DocumentationEntry:
    """One candidate declaration and the default decision on whether to skip it."""

    declaration: Declaration
    default_skip: bool = False
    skip_reason: SkipReason | None = None
    parent_kind: ParentKind | None = None
    is_target: bool = False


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


def document_cython_module(
    module_name: str,
    search_paths: SourceSearchPaths,
    *,
    options: MemberOptions,
) -> CythonDocumentation:
    """Resolve and parse one module, then select its members like autodoc."""
    resolution = resolve_module_source(module_name, search_paths)
    if resolution.sources is None:
        return _unresolved_documentation(module_name, resolution.issues)

    parsed = parse_module_sources(resolution.sources, resolution.include_dirs)
    selection = _select_module_members(parsed.declarations, options)
    return _parsed_documentation(module_name, resolution, parsed, selection)


def document_cython_object(
    target: str,
    search_paths: SourceSearchPaths,
    *,
    object_kind: ObjectKind,
    module_name: str | None = None,
    options: MemberOptions | None = None,
) -> CythonDocumentation:
    """Resolve the module of one class, method, or function and select it.

    Without ``options`` only the target itself is selected.
    """
    options = options or MemberOptions()
    if object_kind not in _OBJECT_COMPONENTS:
        raise ValueError(f"Unsupported Cython object kind: {object_kind!r}")

    lookup = _resolve_object_module(target, search_paths, object_kind, module_name)
    resolution = lookup.resolution
    if resolution is None or resolution.sources is None:
        return _unresolved_documentation(lookup.qualified_target, lookup.issues)

    parsed = parse_module_sources(resolution.sources, resolution.include_dirs)
    selection = _select_object(
        parsed.declarations, lookup.qualified_target, object_kind, options
    )
    return _parsed_documentation(resolution.module_name, resolution, parsed, selection)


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
    """Count declarations per declaration kind, in a fixed kind order."""
    kinds = ("function", "python_class", "extension_type", "field")
    return tuple(
        (kind, sum(declaration.kind == kind for declaration in declarations))
        for kind in kinds
    )


@dataclass(frozen=True)
class _Selection:
    """Candidate entries, unmatched member names, and selection problems."""

    entries: tuple[DocumentationEntry, ...] = ()
    unmatched_members: tuple[str, ...] = ()
    issues: tuple[ResolutionIssue, ...] = ()


def _select_module_members(
    declarations: tuple[Declaration, ...],
    options: MemberOptions,
) -> _Selection:
    members = options.members
    if members is None:
        logger.debug("No :members: requested; no member candidates")
        return _Selection()
    if isinstance(members, _All):
        candidates = [(item, False) for item in declarations]
        entries = _member_entries(candidates, options)
        return _Selection(entries=_order_entries(entries, options.member_order))

    listed = {
        item.qualified_name
        for item in declarations
        if any(_matches_member(item.qualified_name, member) for member in members)
    }
    listed_classes = {
        item.qualified_name
        for item in declarations
        if _is_class(item) and item.qualified_name in listed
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
    entries = _order_entries(_member_entries(candidates, options), options.member_order)
    return _Selection(entries=entries, unmatched_members=unmatched)


def _member_entries(
    candidates: list[tuple[Declaration, bool]],
    options: MemberOptions,
) -> tuple[DocumentationEntry, ...]:
    entries = []
    for declaration, listed in candidates:
        reason = _skip_reason(declaration, options, listed=listed)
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


def _skip_reason(
    declaration: Declaration,
    options: MemberOptions,
    *,
    listed: bool,
) -> SkipReason | None:
    """Classify a member like autodoc's ``_should_keep_member``; None keeps it."""
    name = declaration.qualified_name.rsplit(".", maxsplit=1)[-1]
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


# autodoc's ``member_order`` ranks for ``groupwise`` ordering.
_GROUP_RANKS: dict[str, int] = {"class": 20, "function": 30, "method": 50, "field": 60}


def _order_entries(
    entries: tuple[DocumentationEntry, ...],
    member_order: MemberOrder,
) -> tuple[DocumentationEntry, ...]:
    """Order each level of the class tree; members follow their class depth-first.

    The tree comes from ``member_parent``, not from adjacency in parser output.
    """
    names = {entry.declaration.qualified_name for entry in entries}
    children: dict[str | None, list[tuple[int, DocumentationEntry]]] = {}
    for index, entry in enumerate(entries):
        parent = entry.declaration.member_parent
        children.setdefault(parent if parent in names else None, []).append(
            (index, entry)
        )

    def key(item: tuple[int, DocumentationEntry]) -> tuple[int, str, int]:
        index, entry = item
        if member_order == "bysource":
            return (0, "", index)
        name = entry.declaration.qualified_name.rsplit(".", maxsplit=1)[-1]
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
    logger.debug(
        "Ordered %d Cython entries by %s: %s",
        len(ordered),
        member_order,
        [entry.declaration.qualified_name for entry in ordered],
    )
    return tuple(ordered)


def _group_rank(declaration: Declaration) -> int:
    if _is_class(declaration):
        return _GROUP_RANKS["class"]
    if declaration.kind == "field":
        return _GROUP_RANKS["field"]
    if declaration.member_parent is None:
        return _GROUP_RANKS["function"]
    return _GROUP_RANKS["method"]


def _is_class(declaration: Declaration) -> bool:
    return declaration.kind in ("extension_type", "python_class")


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
                    f"Cython {qualified_target!r} is not a {object_kind} (found: {found}).",
                    severity="warning",
                ),
            )
        )

    logger.debug(
        "Matched %d declaration(s) for Cython %s %s",
        len(matching),
        object_kind,
        qualified_target,
    )
    targets = tuple(DocumentationEntry(item, is_target=True) for item in matching)
    members = options.members
    if object_kind != "class" or members is None:
        return _Selection(entries=targets)

    direct = [item for item in declarations if item.member_parent == qualified_target]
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
    entries = (*targets, *_member_entries(candidates, options))
    return _Selection(
        entries=_order_entries(entries, options.member_order),
        unmatched_members=unmatched,
    )


def _has_object_kind(declaration: Declaration, object_kind: ObjectKind) -> bool:
    if object_kind == "class":
        return declaration.kind in ("extension_type", "python_class")
    if declaration.kind != "function":
        return False
    return (declaration.member_parent is not None) == (object_kind == "method")


def _object_kind_label(declaration: Declaration) -> str:
    if declaration.kind == "function":
        return "function" if declaration.member_parent is None else "method"
    return {
        "extension_type": "extension type",
        "python_class": "Python class",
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
    kept = rendered_entries(selection.entries, lambda entry: entry.default_skip)
    declarations = tuple(entry.declaration for entry in kept)
    return CythonDocumentation(
        module_name=module_name,
        sources=resolution.sources,
        declarations=declarations,
        source_files=parsed.source_files,
        emitted_counts=count_declarations(declarations),
        unmatched_members=selection.unmatched_members,
        issues=(*resolution.issues, *parsed.diagnostics, *selection.issues),
        raw_diagnostics=parsed.raw_diagnostics,
        entries=selection.entries,
        module_docstring=parsed.module_docstring,
        module_docstring_path=parsed.module_docstring_path,
        module_docstring_line=parsed.module_docstring_line,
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
