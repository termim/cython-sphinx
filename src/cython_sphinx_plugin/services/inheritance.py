"""Resolve Cython base classes, inherited members, and inherited docstrings."""

from __future__ import annotations

import builtins
import logging
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from cython_sphinx_plugin.cython_core.model import (
    ClassBase,
    Declaration,
    ModuleParseResult,
)
from cython_sphinx_plugin.cython_core.parser import parse_module_sources
from cython_sphinx_plugin.services.source_resolver import (
    ResolutionIssue,
    SourceSearchPaths,
    resolve_module_source,
)

logger = logging.getLogger(__name__)

# The implicit root base; it has no members to inherit and never warns.
OBJECT = "object"
_CLASS_KINDS = frozenset({"extension_type", "python_class", "exception"})
# C types document their fields or values as part of their definition.
C_TYPE_KINDS = frozenset({"struct", "union", "enum"})


@dataclass(frozen=True)
class ResolvedBase:
    """A base class: its Cython declaration when resolved, else its name as written."""

    name: str
    declaration: Declaration | None


@dataclass(frozen=True)
class InheritedMember:
    """A base member re-qualified under a subclass, and the class that defines it."""

    declaration: Declaration
    defined_in: str


@dataclass(frozen=True)
class DocstringSource:
    """Where an inherited docstring was written."""

    path: Path
    # The 0-based offset of the docstring's first line, as ``docstring_offset``.
    line: int


def is_class(declaration: Declaration) -> bool:
    """Return whether ``declaration`` is an extension type, Python class or exception."""
    return declaration.kind in _CLASS_KINDS


def is_c_type(declaration: Declaration) -> bool:
    """Return whether ``declaration`` is a struct, union, or enum."""
    return declaration.kind in C_TYPE_KINDS


def has_members(declaration: Declaration) -> bool:
    """Return whether ``declaration`` can own members: a class or a C type."""
    return is_class(declaration) or is_c_type(declaration)


_PYTHON_FUNCTION_PREFIXES = ("def ", "async def ", "cpdef ")


def is_python_visible(declaration: Declaration) -> bool:
    """Return whether Python code can import the declaration, so ``__all__`` applies to it.

    Python variables are importable; ``cdef`` variables are not.
    """
    signature = declaration.signature or ""
    if is_class(declaration):
        return True
    if declaration.kind == "function":
        return signature.startswith(_PYTHON_FUNCTION_PREFIXES)
    if declaration.kind == "variable":
        return declaration.signature_key == ("python",)
    return declaration.kind == "enum" and signature.startswith("cpdef ")


def short_name(qualified_name: str) -> str:
    """Return the last component of a dotted name."""
    return qualified_name.rsplit(".", maxsplit=1)[-1]


class BaseResolver:
    """Find base classes in the documented module or by parsing their own module.

    Parsed modules are cached for the lifetime of the resolver (one directive run).
    """

    def __init__(
        self,
        module_name: str,
        declarations: tuple[Declaration, ...],
        search_paths: SourceSearchPaths,
        *,
        parsed: ModuleParseResult | None = None,
    ) -> None:
        self._search_paths = search_paths
        self._modules: dict[str, tuple[Declaration, ...] | None] = {}
        self._parsed: dict[str, ModuleParseResult | None] = {}
        if parsed is not None:
            self._parsed[module_name] = parsed
        self._classes: dict[str, Declaration] = {}
        self._members: dict[str, list[Declaration]] = {}
        self._source_files: set[Path] = set()
        self._linearized: dict[str, tuple[ResolvedBase, ...]] = {}
        self._add_module(module_name, declarations)

    @property
    def source_files(self) -> tuple[Path, ...]:
        """Source files read to resolve bases from other modules."""
        return tuple(sorted(self._source_files))

    def module_parse(self, module_name: str) -> ModuleParseResult | None:
        """Return the parse result of a module, parsing it once; None if not found."""
        self._load_module(module_name)
        return self._parsed.get(module_name)

    def add_declarations(self, declarations: Iterable[Declaration]) -> None:
        """Register more classes and members, such as imported ones, for lookup."""
        for declaration in declarations:
            self._register(declaration)

    def resolve(self, base: ClassBase) -> ResolvedBase:
        """Return the Cython declaration of ``base``, or its name when unresolved."""
        if base.cython_name is None or base.module_name is None:
            logger.debug("Base %s is not a Cython class; unresolved", base.spelling)
            return ResolvedBase(base.spelling, None)
        self._load_module(base.module_name)
        declaration = self._classes.get(base.cython_name)
        if declaration is None:
            logger.debug(
                "Base %s (%s) not found in module %s; unresolved",
                base.spelling,
                base.cython_name,
                base.module_name,
            )
            return ResolvedBase(base.spelling, None)
        logger.debug("Resolved base %s to %s", base.spelling, base.cython_name)
        return ResolvedBase(base.cython_name, declaration)

    def direct_bases(self, class_declaration: Declaration) -> tuple[ResolvedBase, ...]:
        """Resolve the bases written in the class statement, in order."""
        return tuple(self.resolve(base) for base in class_declaration.bases)

    def members(self, class_name: str) -> tuple[Declaration, ...]:
        """Return the direct members of a resolved class in source order."""
        return tuple(self._members.get(class_name, ()))

    def linearize(self, class_declaration: Declaration) -> tuple[ResolvedBase, ...]:
        """Return the class's bases in method resolution order, without the class.

        Python's C3 order over resolved bases; unresolved bases are leaves. A base
        that leads back to a class being linearized is dropped (cycle guard); if C3
        has no consistent order, a depth-first order without duplicates is used.
        """
        name = class_declaration.qualified_name
        cached = self._linearized.get(name)
        if cached is not None:
            logger.debug("Linearization cache hit for %s", name)
            return cached
        result = self._linearize(class_declaration, frozenset())
        self._linearized[name] = result
        return result

    def _linearize(
        self, class_declaration: Declaration, active: frozenset[str]
    ) -> tuple[ResolvedBase, ...]:
        name = class_declaration.qualified_name
        active = active | {name}
        direct = [
            base for base in self.direct_bases(class_declaration) if base.name not in active
        ]
        sequences = [
            [base, *(self._linearize(base.declaration, active) if base.declaration else ())]
            for base in direct
        ]
        order = _c3_merge([*sequences, list(direct)])
        if order is None:
            logger.debug("No consistent C3 order for %s; using depth-first order", name)
            order = _unique(item for sequence in sequences for item in sequence)
        logger.debug("Linearized bases of %s: %s", name, [base.name for base in order])
        return tuple(order)

    def _load_module(self, module_name: str) -> None:
        if module_name in self._modules:
            logger.debug("Base module cache hit for %s", module_name)
            return
        self._modules[module_name] = None
        self._parsed.setdefault(module_name, None)
        resolution = resolve_module_source(
            module_name, self._search_paths, search_include_dirs=True
        )
        if resolution.sources is None:
            logger.debug(
                "Cannot resolve base module %s: %s",
                module_name,
                [issue.message for issue in resolution.issues],
            )
            return
        parsed = parse_module_sources(resolution.sources, resolution.include_dirs)
        for diagnostic in parsed.diagnostics:
            logger.debug(
                "Diagnostic in base module %s (not reported here): %s",
                module_name,
                diagnostic.message,
            )
        self._source_files.update(parsed.source_files)
        self._parsed[module_name] = parsed
        logger.debug(
            "Parsed base module %s: %d declarations from %s",
            module_name,
            len(parsed.declarations),
            [str(path) for path in parsed.source_files],
        )
        self._add_module(module_name, parsed.declarations)

    def _add_module(
        self, module_name: str, declarations: tuple[Declaration, ...]
    ) -> None:
        self._modules[module_name] = declarations
        for declaration in declarations:
            self._register(declaration)

    def _register(self, declaration: Declaration) -> None:
        if is_class(declaration):
            self._classes.setdefault(declaration.qualified_name, declaration)
        if declaration.member_parent is not None:
            self._members.setdefault(declaration.member_parent, []).append(declaration)


def linearize(
    class_declaration: Declaration, resolver: BaseResolver
) -> tuple[ResolvedBase, ...]:
    """Return the bases of ``class_declaration`` in method resolution order."""
    return resolver.linearize(class_declaration)


def _c3_merge(sequences: list[list[ResolvedBase]]) -> list[ResolvedBase] | None:
    pending = [list(sequence) for sequence in sequences if sequence]
    merged: list[ResolvedBase] = []
    while pending:
        for sequence in pending:
            head = sequence[0]
            if not any(head.name in _names(other[1:]) for other in pending):
                break
        else:
            return None
        merged.append(head)
        pending = [
            [item for item in sequence if item.name != head.name] for sequence in pending
        ]
        pending = [sequence for sequence in pending if sequence]
    return merged


def _names(items: Iterable[ResolvedBase]) -> set[str]:
    return {item.name for item in items}


def _unique(items: Iterable[ResolvedBase]) -> list[ResolvedBase]:
    seen: set[str] = set()
    unique: list[ResolvedBase] = []
    for item in items:
        if item.name not in seen:
            seen.add(item.name)
            unique.append(item)
    return unique


def is_listed(base_name: str, listed: frozenset[str]) -> bool:
    """Return whether ``inherited-members`` names this class (short or qualified)."""
    return base_name in listed or short_name(base_name) in listed


def inherited_members(
    class_declaration: Declaration,
    own_members: Iterable[Declaration],
    resolver: BaseResolver,
    exclude: frozenset[str],
) -> tuple[InheritedMember, ...]:
    """Return base members not overridden by the class, re-qualified under it.

    A member is excluded, as autodoc does, when a class named in ``exclude``
    comes at or before the class defining it in the linearized base order.
    """
    subclass = class_declaration.qualified_name
    seen = {short_name(member.qualified_name) for member in own_members}
    inherited: list[InheritedMember] = []
    excluding = False
    for base in resolver.linearize(class_declaration):
        excluding = excluding or is_listed(base.name, exclude)
        if base.declaration is None:
            continue
        for member in resolver.members(base.name):
            name = short_name(member.qualified_name)
            if name in seen:
                logger.debug(
                    "%s.%s is overridden; not inherited from %s", subclass, name, base.name
                )
                continue
            seen.add(name)
            if excluding:
                logger.debug(
                    "Excluded inherited member %s.%s (from %s) by inherited-members %s",
                    subclass,
                    name,
                    base.name,
                    sorted(exclude),
                )
                continue
            if is_class(member):
                logger.debug(
                    "Not inheriting nested class %s into %s", member.qualified_name, subclass
                )
                continue
            copy = replace(
                member, qualified_name=f"{subclass}.{name}", member_parent=subclass
            )
            logger.debug("Inherited %s from %s into %s", name, base.name, subclass)
            inherited.append(InheritedMember(copy, base.name))
    return tuple(inherited)


def _is_builtin_type(name: str) -> bool:
    """Return whether ``name`` spells a builtin type such as ``Exception`` or ``dict``."""
    attribute = name.removeprefix("builtins.")
    return "." not in attribute and isinstance(getattr(builtins, attribute, None), type)


def docstring_offset(declaration: Declaration) -> int:
    """The 0-based offset of a declaration's first docstring line in its source.

    ``Declaration.line`` serves as the offset of the line after the declaration,
    where a docstring starts; a ``#:`` doc comment starts at ``docstring_line``.
    """
    if declaration.docstring_line:
        return declaration.docstring_line - 1
    return declaration.line


def unresolved_base_issue(
    class_declaration: Declaration,
    resolver: BaseResolver,
    exclude: frozenset[str],
) -> ResolutionIssue | None:
    """Return one warning for the unresolved bases whose members would be inherited."""
    needed: list[str] = []
    excluding = False
    for base in resolver.linearize(class_declaration):
        excluding = excluding or is_listed(base.name, exclude)
        if base.declaration is not None or base.name == OBJECT:
            continue
        if _is_builtin_type(base.name):
            logger.debug(
                "Builtin base %s of %s has no Cython members; no warning",
                base.name,
                class_declaration.qualified_name,
            )
            continue
        if excluding:
            logger.debug(
                "Unresolved base %s of %s is excluded by inherited-members; no warning",
                base.name,
                class_declaration.qualified_name,
            )
            continue
        needed.append(base.name)
    if not needed:
        return None
    names = ", ".join(needed)
    logger.debug("Unresolved bases of %s: %s", class_declaration.qualified_name, names)
    return ResolutionIssue(
        "unresolved-base",
        f"Cannot document the members inherited by {class_declaration.qualified_name} "
        f"from {names}: not a Cython class found on the source paths.",
        severity="warning",
        subject=class_declaration.qualified_name,
    )


def inherited_docstring(
    short: str | None,
    bases: Iterable[ResolvedBase],
    resolver: BaseResolver,
) -> tuple[str, DocstringSource] | None:
    """Return the first non-blank docstring of ``short`` (a class when None) in bases."""
    for base in bases:
        if base.declaration is None:
            continue
        if short is None:
            candidate: Declaration | None = base.declaration
        else:
            candidate = next(
                (
                    member for member in resolver.members(base.name)
                    if short_name(member.qualified_name) == short
                ),
                None,
            )
        if candidate is None or not (candidate.docstring or "").strip():
            continue
        logger.debug(
            "Inheriting the docstring of %s from %s", short or "the class", base.name
        )
        return candidate.docstring or "", DocstringSource(
            candidate.source_path, docstring_offset(candidate)
        )
    return None
