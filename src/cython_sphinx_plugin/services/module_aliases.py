"""Public module names: map source modules to the modules they are documented under."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import replace
from typing import TYPE_CHECKING

from cython_sphinx_plugin.cython_core.model import Declaration, ParseDiagnostic
from cython_sphinx_plugin.services.inheritance import ResolvedBase
from cython_sphinx_plugin.services.source_resolver import ResolutionIssue

if TYPE_CHECKING:
    # The documentation service looks objects up through ``source_modules``; the
    # records are needed for annotations only, so there is no import cycle.
    from cython_sphinx_plugin.services.cython_documentation_service import (
        CythonDocumentation,
        DocumentationEntry,
    )

logger = logging.getLogger(__name__)

# Source module name → public module name, as in ``cython_module_aliases``.
ModuleAliases = Mapping[str, str]


def public_name(name: str, aliases: ModuleAliases) -> str:
    """``name`` with its longest aliased module prefix replaced; one step only."""
    matches = [source for source in aliases if _within(name, source)]
    if not matches:
        return name
    best = max(matches, key=len)
    return aliases[best] + name[len(best) :]


def source_modules(name: str, aliases: ModuleAliases) -> tuple[str, ...]:
    """Source module names a public module name stands for, in config order.

    For each alias ``source -> public`` where ``name == public`` or
    ``name.startswith(public + ".")``, yield ``source + name[len(public):]``.
    """
    found = tuple(
        source + name[len(public) :]
        for source, public in aliases.items()
        if _within(name, public)
    )
    logger.debug("Source modules for public name %s: %s", name, found)
    return found


def _within(name: str, module: str) -> bool:
    """Whether ``name`` is ``module`` or a name inside it (whole dotted components)."""
    return name == module or name.startswith(module + ".")


def apply_module_aliases(
    documentation: CythonDocumentation, aliases: ModuleAliases
) -> CythonDocumentation:
    """Return ``documentation`` renamed to its public module.

    Returns the same object when no alias applies to its module.
    """
    module_name = documentation.module_name
    public_module = public_name(module_name, aliases)
    if public_module == module_name:
        return documentation

    def rename(name: str) -> str:
        return public_name(name, aliases)

    def declaration(item: Declaration) -> Declaration:
        return _renamed_declaration(item, rename)

    renamed = replace(
        documentation,
        module_name=public_module,
        source_module_name=module_name,
        declarations=tuple(declaration(item) for item in documentation.declarations),
        entries=tuple(_renamed_entry(entry, rename) for entry in documentation.entries),
        class_bases=tuple(
            (rename(name), tuple(_renamed_base(base, rename) for base in bases))
            for name, bases in documentation.class_bases
        ),
        class_members=tuple(
            (rename(name), tuple(declaration(member) for member in members))
            for name, members in documentation.class_members
        ),
        class_mro=tuple((rename(name), mro) for name, mro in documentation.class_mro),
        docstring_sources=tuple(
            (rename(name), source) for name, source in documentation.docstring_sources
        ),
        issues=tuple(_renamed_issue(issue, rename) for issue in documentation.issues),
    )
    logger.debug(
        "Renamed Cython module %s to %s (%d declarations)",
        module_name,
        public_module,
        len(renamed.declarations),
    )
    return renamed


def _renamed_declaration(
    declaration: Declaration, rename: Callable[[str], str]
) -> Declaration:
    parent = declaration.member_parent
    return replace(
        declaration,
        qualified_name=rename(declaration.qualified_name),
        member_parent=None if parent is None else rename(parent),
    )


def _renamed_entry(
    entry: DocumentationEntry, rename: Callable[[str], str]
) -> DocumentationEntry:
    inherited_from = entry.inherited_from
    return replace(
        entry,
        declaration=_renamed_declaration(entry.declaration, rename),
        inherited_from=None if inherited_from is None else rename(inherited_from),
    )


def _renamed_base(base: ResolvedBase, rename: Callable[[str], str]) -> ResolvedBase:
    declaration = base.declaration
    return replace(
        base,
        name=rename(base.name),
        declaration=None
        if declaration is None
        else _renamed_declaration(declaration, rename),
    )


def _renamed_issue(
    issue: ResolutionIssue | ParseDiagnostic, rename: Callable[[str], str]
) -> ResolutionIssue | ParseDiagnostic:
    if isinstance(issue, ResolutionIssue) and issue.subject is not None:
        return replace(issue, subject=rename(issue.subject))
    return issue
