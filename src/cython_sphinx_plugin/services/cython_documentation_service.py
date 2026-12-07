"""Prepare Cython declaration records for Sphinx documentation."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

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

logger = logging.getLogger(__name__)

# Name components a target needs after its module: ``Class.method`` for a method.
_OBJECT_COMPONENTS: dict[str, int] = {"class": 1, "method": 2, "function": 1}


@dataclass(frozen=True)
class CythonDocumentation:
    """Resolved declarations, source dependencies, counts, and diagnostics."""

    module_name: str
    sources: ModuleSources | None
    declarations: tuple[Declaration, ...]
    source_files: tuple[Path, ...]
    emitted_counts: tuple[tuple[str, int], ...]
    unmatched_members: tuple[str, ...]
    issues: tuple[ResolutionIssue | ParseDiagnostic, ...]
    raw_diagnostics: str = ""


def document_cython_module(
    module_name: str,
    search_paths: SourceSearchPaths,
    *,
    members: tuple[str, ...] | None = None,
    include_private: bool = False,
    include_extern: bool = False,
) -> CythonDocumentation:
    """Resolve and parse one module, then apply its visibility/member filters."""
    resolution = resolve_module_source(module_name, search_paths)
    if resolution.sources is None:
        return _unresolved_documentation(module_name, resolution.issues)

    parsed = parse_module_sources(resolution.sources, resolution.include_dirs)
    eligible = tuple(
        declaration
        for declaration in parsed.declarations
        if _is_visible(declaration, include_private, include_extern)
    )
    declarations, unmatched_members = _select_members(eligible, members)
    return _parsed_documentation(
        module_name,
        resolution,
        parsed,
        _Selection(declarations=declarations, unmatched_members=unmatched_members),
    )


def document_cython_object(
    target: str,
    search_paths: SourceSearchPaths,
    *,
    object_kind: ObjectKind,
    module_name: str | None = None,
    members: tuple[str, ...] | None = None,
    include_private: bool = False,
    include_extern: bool = False,
) -> CythonDocumentation:
    """Resolve the module of one class, method, or function and select it."""
    if object_kind not in _OBJECT_COMPONENTS:
        raise ValueError(f"Unsupported Cython object kind: {object_kind!r}")

    lookup = _resolve_object_module(target, search_paths, object_kind, module_name)
    resolution = lookup.resolution
    if resolution is None or resolution.sources is None:
        return _unresolved_documentation(lookup.qualified_target, lookup.issues)

    parsed = parse_module_sources(resolution.sources, resolution.include_dirs)
    selection = _select_object(
        parsed.declarations,
        lookup.qualified_target,
        object_kind,
        members,
        include_private,
        include_extern,
    )
    return _parsed_documentation(resolution.module_name, resolution, parsed, selection)


@dataclass(frozen=True)
class _Selection:
    """Selected declarations, unmatched member names, and selection problems."""

    declarations: tuple[Declaration, ...] = ()
    unmatched_members: tuple[str, ...] = ()
    issues: tuple[ResolutionIssue, ...] = ()


def _select_object(
    declarations: tuple[Declaration, ...],
    qualified_target: str,
    object_kind: ObjectKind,
    members: tuple[str, ...] | None,
    include_private: bool,
    include_extern: bool,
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
    if object_kind != "class" or members is None:
        return _Selection(declarations=matching)

    eligible = tuple(
        item
        for item in declarations
        if item.member_parent == qualified_target
        and _is_visible(item, include_private, include_extern)
    )
    unmatched: tuple[str, ...] = ()
    if members and "*" not in members:
        wanted = {f"{qualified_target}.{member}": member for member in members}
        eligible = tuple(item for item in eligible if item.qualified_name in wanted)
        found_names = {item.qualified_name for item in eligible}
        unmatched = tuple(
            member for name, member in wanted.items() if name not in found_names
        )
    logger.debug(
        "Selected members of %s: %s; unmatched: %s",
        qualified_target,
        [item.qualified_name for item in eligible],
        unmatched,
    )
    return _Selection(
        declarations=(*matching, *eligible),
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
    return CythonDocumentation(
        module_name=module_name,
        sources=resolution.sources,
        declarations=selection.declarations,
        source_files=parsed.source_files,
        emitted_counts=_declaration_counts(selection.declarations),
        unmatched_members=selection.unmatched_members,
        issues=(*resolution.issues, *parsed.diagnostics, *selection.issues),
        raw_diagnostics=parsed.raw_diagnostics,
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
        emitted_counts=_declaration_counts(()),
        unmatched_members=(),
        issues=issues,
    )


def _is_visible(
    declaration: Declaration,
    include_private: bool,
    include_extern: bool,
) -> bool:
    if declaration.qualified_name.rsplit(".", maxsplit=1)[-1].startswith("_"):
        if not include_private:
            return False
    return include_extern or declaration.visibility != "extern"


def _select_members(
    declarations: tuple[Declaration, ...],
    members: tuple[str, ...] | None,
) -> tuple[tuple[Declaration, ...], tuple[str, ...]]:
    if not members or "*" in members:
        return declarations, ()

    selected_names = {
        declaration.qualified_name
        for declaration in declarations
        if any(
            _matches_member(declaration.qualified_name, member)
            for member in members
        )
    }
    selected_types = {
        declaration.qualified_name
        for declaration in declarations
        if declaration.kind in ("extension_type", "python_class")
        and declaration.qualified_name in selected_names
    }
    selected = tuple(
        declaration
        for declaration in declarations
        if declaration.qualified_name in selected_names
        or declaration.member_parent in selected_types
    )
    unmatched = tuple(
        member
        for member in members
        if not any(
            _matches_member(declaration.qualified_name, member)
            for declaration in declarations
        )
    )
    return selected, unmatched


def _matches_member(qualified_name: str, member: str) -> bool:
    return qualified_name == member or qualified_name.endswith(f".{member}")


def _declaration_counts(
    declarations: tuple[Declaration, ...],
) -> tuple[tuple[str, int], ...]:
    kinds = ("function", "python_class", "extension_type", "field")
    return tuple(
        (kind, sum(declaration.kind == kind for declaration in declarations))
        for kind in kinds
    )
