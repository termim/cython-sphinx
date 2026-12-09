"""Resolve imported names to the declarations of their own Cython modules."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace

from cython_sphinx_plugin.cython_core.model import Declaration, ModuleParseResult
from cython_sphinx_plugin.services.inheritance import BaseResolver, short_name

logger = logging.getLogger(__name__)

_IMPORT_DEPTH = 8


def imported_declarations(
    module_name: str,
    parsed: ModuleParseResult,
    wanted: Callable[[str], bool],
    resolver: BaseResolver,
) -> tuple[Declaration, ...]:
    """Return the wanted imported names as declarations of ``module_name``.

    Each name is looked up in the module it is imported from, following re-exports
    (``from a import X`` in that module) up to a fixed depth; a name the module
    declares itself is not replaced. Members of an imported class come with it.
    """
    own_names = {
        short_name(item.qualified_name)
        for item in parsed.declarations
        if item.member_parent is None
    }
    found: list[Declaration] = []
    for imported in parsed.imports:
        local_name = imported.local_name
        if not wanted(local_name):
            continue
        if local_name in own_names:
            logger.debug("Own declaration %s.%s wins over its import", module_name, local_name)
            continue
        origin = _find(
            imported.module_name, imported.imported_name, resolver, 0, frozenset()
        )
        if origin is None:
            logger.debug(
                "Imported name %s from %s is not a Cython declaration; skipped",
                imported.imported_name,
                imported.module_name,
            )
            continue
        origin_name, declarations = origin
        new_name = f"{module_name}.{local_name}"
        logger.debug(
            "Imported %s as %s from %s", origin_name, new_name, imported.module_name
        )
        found.extend(_renamed(origin_name, new_name, declarations))
    return tuple(found)


def _find(
    module: str,
    name: str,
    resolver: BaseResolver,
    depth: int,
    visited: frozenset[tuple[str, str]],
) -> tuple[str, tuple[Declaration, ...]] | None:
    """Return the qualified name and module declarations defining ``module.name``."""
    if (module, name) in visited or depth > _IMPORT_DEPTH:
        logger.debug("Stopping at %s.%s: cycle or depth %d", module, name, depth)
        return None
    other = resolver.module_parse(module)
    if other is None:
        return None
    origin_name = f"{module}.{name}"
    if any(
        item.qualified_name == origin_name and item.member_parent is None
        for item in other.declarations
    ):
        return origin_name, other.declarations
    for imported in other.imports:
        if imported.local_name == name:
            return _find(
                imported.module_name,
                imported.imported_name,
                resolver,
                depth + 1,
                visited | {(module, name)},
            )
    return None


def _renamed(
    origin_name: str, new_name: str, declarations: tuple[Declaration, ...]
) -> list[Declaration]:
    """Return the origin and its transitive members renamed under ``new_name``."""
    included = {origin_name}
    renamed: list[Declaration] = []

    def rename(name: str) -> str:
        return new_name + name[len(origin_name) :]

    for declaration in declarations:
        name = declaration.qualified_name
        parent = declaration.member_parent
        if name == origin_name and parent is None:
            renamed.append(replace(declaration, qualified_name=new_name))
            continue
        if parent is None or parent not in included:
            continue
        included.add(name)
        renamed.append(
            replace(declaration, qualified_name=rename(name), member_parent=rename(parent))
        )
    return renamed
