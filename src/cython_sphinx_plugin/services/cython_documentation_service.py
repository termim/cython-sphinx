"""Prepare Cython declaration records for Sphinx documentation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from cython_sphinx_plugin.cython_core.model import (
    Declaration,
    ParseDiagnostic,
)
from cython_sphinx_plugin.cython_core.parser import parse_module_sources
from cython_sphinx_plugin.services.source_resolver import (
    ModuleSources,
    ResolutionIssue,
    SourceSearchPaths,
    resolve_module_source,
)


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
        return CythonDocumentation(
            module_name=module_name,
            sources=None,
            declarations=(),
            source_files=(),
            emitted_counts=_declaration_counts(()),
            unmatched_members=(),
            issues=resolution.issues,
        )

    parsed = parse_module_sources(resolution.sources, resolution.include_dirs)
    eligible = tuple(
        declaration
        for declaration in parsed.declarations
        if _is_visible(declaration, include_private, include_extern)
    )
    declarations, unmatched_members = _select_members(eligible, members)
    return CythonDocumentation(
        module_name=module_name,
        sources=resolution.sources,
        declarations=declarations,
        source_files=parsed.source_files,
        emitted_counts=_declaration_counts(declarations),
        unmatched_members=unmatched_members,
        issues=(*resolution.issues, *parsed.diagnostics),
        raw_diagnostics=parsed.raw_diagnostics,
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
