"""Resolve ``cython:autosummary`` names to summary items without importing anything."""

from __future__ import annotations

import inspect
import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from cython_sphinx_plugin.cython_core.model import Declaration, DeclarationKind
from cython_sphinx_plugin.cython_core.signatures import format_parameters
from cython_sphinx_plugin.services.class_content import (
    ClassContent,
    class_docstring,
    constructor_parameters,
    split_docstring_signatures,
)
from cython_sphinx_plugin.services.cython_documentation_service import (
    ALL,
    CythonDocumentation,
    MemberOptions,
    document_cython_module,
)
from cython_sphinx_plugin.services.inheritance import is_c_type, is_class, short_name
from cython_sphinx_plugin.services.module_aliases import (
    ModuleAliases,
    apply_module_aliases,
    public_name,
    source_modules,
)
from cython_sphinx_plugin.services.source_resolver import (
    ResolutionIssue,
    SourceSearchPaths,
    list_package_modules,
)

logger = logging.getLogger(__name__)

# The ``cython:auto*`` directive that documents an item (``module``: automodule).
DirectiveKind = Literal[
    "module",
    "function",
    "method",
    "class",
    "exception",
    "type",
    "data",
    "attribute",
    "property",
]
ItemKind = DeclarationKind | Literal["module"]

# Every candidate of a module, so that any declaration can be looked up by name.
_LOOKUP_OPTIONS = MemberOptions(
    members=ALL,
    undoc_members=True,
    private_members=ALL,
    special_members=ALL,
    extern_members=True,
    inherited_members=frozenset({"object"}),
    ignore_module_all=True,
)


@dataclass(frozen=True)
class SummaryItem:
    """One resolved ``cython:autosummary`` name.

    ``parameters`` is the untyped parameter list without parentheses; ``None`` when
    the item has no signature. ``declaration`` is ``None`` for a module item.
    ``module_name`` is public (``cython_module_aliases``); ``source_module_name`` is
    the module whose sources were parsed, the same name when it has no alias.
    """

    display_name: str
    qualified_name: str
    kind: ItemKind
    directive_kind: DirectiveKind
    module_name: str
    docstring: str | None
    parameters: str | None
    declaration: Declaration | None
    source_module_name: str = ""


# Decides whether a member is listed: True drops it, False lists it as public even
# when private, None keeps the default (``_private`` names are in the ``all_*`` lists
# only). Receives the declaration and the default (``True`` for a private name).
SkipMember = Callable[[Declaration, bool], bool | None]


@dataclass(frozen=True)
class ModuleMembers:
    """A module's member names for stub templates; ``all_*`` include private names."""

    module_name: str
    functions: tuple[str, ...] = ()
    all_functions: tuple[str, ...] = ()
    classes: tuple[str, ...] = ()
    all_classes: tuple[str, ...] = ()
    exceptions: tuple[str, ...] = ()
    all_exceptions: tuple[str, ...] = ()
    attributes: tuple[str, ...] = ()
    all_attributes: tuple[str, ...] = ()
    types: tuple[str, ...] = ()
    all_types: tuple[str, ...] = ()
    # The ``cython:auto*`` directive kind of every listed name.
    kinds: tuple[tuple[str, DirectiveKind], ...] = ()
    issues: tuple[ResolutionIssue, ...] = ()
    sources: tuple[Path, ...] = ()


@dataclass(frozen=True)
class ClassMembers:
    """A class's member names for stub templates; ``all_*`` include private names."""

    class_name: str
    methods: tuple[str, ...] = ()
    all_methods: tuple[str, ...] = ()
    attributes: tuple[str, ...] = ()
    all_attributes: tuple[str, ...] = ()
    # Names the class gets from its bases.
    inherited_members: tuple[str, ...] = ()
    kinds: tuple[tuple[str, DirectiveKind], ...] = ()
    issues: tuple[ResolutionIssue, ...] = ()
    sources: tuple[Path, ...] = ()


@dataclass(frozen=True)
class Submodules:
    """A package's submodule names; ``modules`` holds the public ones."""

    package_name: str
    modules: tuple[str, ...] = ()
    all_modules: tuple[str, ...] = ()
    issues: tuple[ResolutionIssue, ...] = ()


@dataclass(frozen=True)
class Summary:
    """Resolved items, issues for names that were not found, and the sources read."""

    items: tuple[SummaryItem, ...]
    issues: tuple[ResolutionIssue, ...]
    sources: tuple[Path, ...]


def directive_kind(declaration: Declaration) -> DirectiveKind:
    """Return the ``cython:auto*`` directive name that documents ``declaration``."""
    kind = declaration.kind
    has_parent = declaration.member_parent is not None
    if kind == "exception":
        return "exception"
    if is_class(declaration):
        return "class"
    if is_c_type(declaration) or kind == "ctypedef":
        return "type"
    if kind == "enumerator":
        # A value of a named enum is an attribute of it; an anonymous one is data.
        return "attribute" if has_parent else "data"
    if kind == "variable":
        return "data"
    if kind == "field":
        return "attribute"
    if kind == "property":
        return "property"
    return "method" if has_parent else "function"


def summarize(
    names: Iterable[str],
    search_paths: SourceSearchPaths,
    *,
    module: str | None = None,
    current_module: str | None = None,
    class_content: ClassContent = "class",
    docstring_signature: bool = True,
    inherit_docstrings: bool = True,
    module_aliases: ModuleAliases | None = None,
) -> Summary:
    """Resolve each name against ``module``, then ``current_module``, then as absolute.

    With ``module_aliases``, names are found by their public or their source path and
    listed under the public one.
    """
    aliases = module_aliases or {}
    lookup = _ModuleLookup(
        search_paths, inherit_docstrings=inherit_docstrings, module_aliases=aliases
    )
    prefixes = [prefix for prefix in (module, current_module) if prefix] + [None]
    items: list[SummaryItem] = []
    issues: list[ResolutionIssue] = []
    for name in names:
        display_name, bare = _display_name(name)
        display_name = public_name(display_name, aliases)
        logger.debug("Summarizing %r (prefixes: %s)", name, prefixes)
        found = None
        for prefix in prefixes:
            full_name = f"{prefix}.{bare}" if prefix else bare
            logger.debug("Trying %s for %r", full_name, name)
            found = lookup.find(full_name)
            if found is not None:
                break
        if found is None:
            logger.debug("No Cython object found for %r", name)
            issues.append(
                ResolutionIssue(
                    "name-not-found",
                    f"No Cython object found for {bare!r} "
                    f"(tried: {', '.join(_tried(bare, prefixes))})",
                    severity="warning",
                )
            )
            continue
        documentation, declaration = found
        item = _item(
            display_name,
            documentation,
            declaration,
            class_content=class_content,
            docstring_signature=docstring_signature,
        )
        logger.debug(
            "Resolved %r to %s %s in %s",
            name,
            item.kind,
            item.qualified_name,
            item.module_name,
        )
        items.append(item)
    return Summary(tuple(items), tuple(issues), lookup.sources())


def _display_name(name: str) -> tuple[str, str]:
    """Return the shown name and the name to resolve; ``~`` shows the last part only."""
    name = name.strip()
    if name.startswith("~"):
        bare = name[1:]
        return short_name(bare), bare
    return name, name


def _tried(bare: str, prefixes: list[str | None]) -> list[str]:
    return [f"{prefix}.{bare}" if prefix else bare for prefix in prefixes]


class _ModuleLookup:
    """Parse each module at most once and find declarations by qualified name."""

    def __init__(
        self,
        search_paths: SourceSearchPaths,
        *,
        inherit_docstrings: bool,
        module_aliases: ModuleAliases | None = None,
    ) -> None:
        self._search_paths = search_paths
        self._inherit_docstrings = inherit_docstrings
        self._aliases: ModuleAliases = module_aliases or {}
        # By source module name; the documentation is renamed to the public module.
        self._documented: dict[str, CythonDocumentation] = {}
        self._used: dict[str, CythonDocumentation] = {}

    def find(
        self, full_name: str
    ) -> tuple[CythonDocumentation, Declaration | None] | None:
        """Return the module documentation and the declaration (None: the module).

        Each module prefix is tried as the public name of its source modules first,
        then as a source module itself.
        """
        if not _is_dotted_name(full_name):
            return None
        parts = full_name.split(".")
        for end in range(len(parts), 0, -1):
            module_name = ".".join(parts[:end])
            sources = source_modules(module_name, self._aliases)
            for source in dict.fromkeys([*sources, module_name]):
                documentation = self._document(source)
                if documentation.sources is None:
                    continue
                if end == len(parts):
                    self._used[source] = documentation
                    return documentation, None
                public_full = documentation.module_name + full_name[len(module_name) :]
                declaration = _declaration(documentation, public_full)
                logger.debug(
                    "%s as %s in source module %s: %s",
                    full_name,
                    public_full,
                    source,
                    "found" if declaration is not None else "not declared",
                )
                if declaration is not None:
                    self._used[source] = documentation
                    return documentation, declaration
        return None

    def sources(self) -> tuple[Path, ...]:
        paths: dict[Path, None] = {}
        for documentation in self._used.values():
            paths.update(dict.fromkeys(documentation.source_files))
        return tuple(paths)

    def _document(self, module_name: str) -> CythonDocumentation:
        documentation = self._documented.get(module_name)
        if documentation is None:
            documentation = apply_module_aliases(
                document_cython_module(
                    module_name,
                    self._search_paths,
                    options=_LOOKUP_OPTIONS,
                    inherit_docstrings=self._inherit_docstrings,
                ),
                self._aliases,
            )
            logger.debug(
                "Module candidate %s: resolved=%s, %d entries",
                module_name,
                documentation.sources is not None,
                len(documentation.entries),
            )
            self._documented[module_name] = documentation
        return documentation


def _declaration(documentation: CythonDocumentation, full_name: str) -> Declaration | None:
    """The last candidate named ``full_name``: the own member, after inherited copies."""
    matches = [
        entry.declaration
        for entry in documentation.entries
        if entry.declaration.qualified_name == full_name
    ]
    return matches[-1] if matches else None


def _item(
    display_name: str,
    documentation: CythonDocumentation,
    declaration: Declaration | None,
    *,
    class_content: ClassContent,
    docstring_signature: bool,
) -> SummaryItem:
    module_name = documentation.module_name
    source_module_name = documentation.source_module_name or module_name
    if declaration is None:
        return SummaryItem(
            display_name=display_name,
            qualified_name=module_name,
            kind="module",
            directive_kind="module",
            module_name=module_name,
            docstring=documentation.module_docstring,
            parameters=None,
            declaration=None,
            source_module_name=source_module_name,
        )
    members = dict(documentation.class_members).get(declaration.qualified_name, ())
    docstring = _docstring(declaration, members, class_content)
    parameters = _declared_parameters(declaration, members)
    if docstring_signature and (is_class(declaration) or declaration.kind == "function"):
        names = _signature_names(declaration, dict(documentation.class_mro))
        found, rest = split_docstring_signatures(
            docstring, names, is_class=is_class(declaration)
        )
        if found:
            logger.debug(
                "Docstring signature of %s: %s", declaration.qualified_name, found[0]
            )
            parameters, docstring = _signature_parameters(found[0]), rest
    return SummaryItem(
        display_name=display_name,
        qualified_name=declaration.qualified_name,
        kind=declaration.kind,
        directive_kind=directive_kind(declaration),
        module_name=module_name,
        docstring=docstring,
        parameters=parameters,
        declaration=declaration,
        source_module_name=source_module_name,
    )


def _docstring(
    declaration: Declaration,
    members: Iterable[Declaration],
    class_content: ClassContent,
) -> str | None:
    if not is_class(declaration):
        return inspect.cleandoc(declaration.docstring) if declaration.docstring else None
    parts = [
        inspect.cleandoc(part.text)
        for part in class_docstring(declaration, members, class_content)
    ]
    return "\n\n".join(parts) if parts else None


def _declared_parameters(
    declaration: Declaration, members: Iterable[Declaration]
) -> str | None:
    """Untyped parameters of a function or a class constructor.

    The parser has already dropped the receiver of a method; a static method keeps its
    first parameter.
    """
    if is_class(declaration):
        return constructor_parameters(declaration, members, typed=False)
    if declaration.kind != "function" or declaration.parameters is None:
        return None
    return format_parameters(declaration.parameters, typed=False)


def _signature_names(
    declaration: Declaration, class_mro: Mapping[str, tuple[str, ...]]
) -> tuple[str, ...]:
    """Names a docstring signature line may start with, as autodoc accepts them."""
    own = short_name(declaration.qualified_name)
    if not is_class(declaration):
        return (own,)
    return (own, "__init__", *class_mro.get(declaration.qualified_name, ()))


def _signature_parameters(signature: str) -> str:
    """``(a, b) -> int`` → ``a, b``: the text inside the outer parentheses."""
    arguments = signature.split(" -> ", maxsplit=1)[0].strip()
    return arguments.removeprefix("(").removesuffix(")").strip()


def _is_dotted_name(name: str) -> bool:
    return bool(name) and all(part.isidentifier() for part in name.split("."))


# Template groups of module members, by directive kind.
_MODULE_GROUPS: dict[str, str] = {
    "function": "functions",
    "class": "classes",
    "exception": "exceptions",
    "data": "attributes",
    "type": "types",
}
# Template groups of class members, by directive kind.
_CLASS_GROUPS: dict[str, str] = {
    "method": "methods",
    "attribute": "attributes",
    "property": "attributes",
}
# Private names that are still public in a class's ``methods``, as in autosummary.
_PUBLIC_METHODS = frozenset({"__init__"})


def module_members(
    module_name: str,
    search_paths: SourceSearchPaths,
    *,
    ignore_module_all: bool = True,
    imported_members: bool = False,
    skip: SkipMember | None = None,
    inherit_docstrings: bool = True,
) -> ModuleMembers:
    """List a module's members by group, as autosummary's module template sees them.

    ``extern`` declarations are never listed. With ``ignore_module_all`` off and an
    ``__all__``, only the names it lists are public.
    """
    documentation = document_cython_module(
        module_name,
        search_paths,
        options=MemberOptions(
            members=ALL,
            undoc_members=True,
            private_members=ALL,
            special_members=ALL,
            ignore_module_all=ignore_module_all,
            imported_members=imported_members,
        ),
        inherit_docstrings=inherit_docstrings,
    )
    if documentation.sources is None:
        logger.debug("Module %s has no sources; no members listed", module_name)
        return ModuleMembers(module_name, issues=_resolution_issues(documentation))
    module_all = None if ignore_module_all else documentation.module_all
    declarations = [
        entry.declaration
        for entry in documentation.entries
        if entry.declaration.member_parent is None and entry.skip_reason != "extern"
    ]
    groups = _grouped(
        declarations,
        _MODULE_GROUPS,
        skip,
        public=lambda name: name in module_all if module_all is not None else None,
    )
    logger.debug(
        "Members of module %s (__all__ %s): %s",
        module_name,
        module_all,
        {key: len(value) for key, value in groups.items() if key != "kinds"},
    )
    return ModuleMembers(module_name, **groups, sources=documentation.source_files)


def class_members(
    class_name: str,
    search_paths: SourceSearchPaths,
    *,
    skip: SkipMember | None = None,
    inherit_docstrings: bool = True,
    module_aliases: ModuleAliases | None = None,
) -> ClassMembers:
    """List a class's methods and attributes, own and inherited."""
    lookup = _ModuleLookup(
        search_paths, inherit_docstrings=inherit_docstrings, module_aliases=module_aliases
    )
    found = lookup.find(class_name)
    if found is None or found[1] is None:
        logger.debug("No Cython class found for %s", class_name)
        return ClassMembers(
            class_name,
            issues=(
                ResolutionIssue(
                    "name-not-found",
                    f"No Cython class found for {class_name!r}",
                    severity="warning",
                ),
            ),
        )
    documentation, class_declaration = found
    entries = [
        entry
        for entry in documentation.entries
        if entry.declaration.member_parent == class_declaration.qualified_name
        and entry.skip_reason != "extern"
    ]
    # Inherited copies come first; keep one declaration per name, the own one last.
    by_name = {short_name(entry.declaration.qualified_name): entry for entry in entries}
    inherited = tuple(
        sorted(name for name, entry in by_name.items() if entry.inherited_from is not None)
    )
    groups = _grouped(
        [entry.declaration for entry in by_name.values()],
        _CLASS_GROUPS,
        skip,
        public=lambda name: True if name in _PUBLIC_METHODS else None,
    )
    logger.debug(
        "Members of class %s: %s; inherited %s",
        class_name,
        {key: len(value) for key, value in groups.items() if key != "kinds"},
        inherited,
    )
    return ClassMembers(
        class_name,
        **groups,
        inherited_members=inherited,
        sources=lookup.sources(),
    )


def package_submodules(
    package_name: str,
    search_paths: SourceSearchPaths,
    *,
    public_names: Iterable[str] | None = None,
) -> Submodules:
    """List a package's submodules; ``public_names`` (its ``__all__``) limits ``modules``."""
    listing = list_package_modules(package_name, search_paths)
    allowed = None if public_names is None else frozenset(public_names)
    modules = tuple(
        name
        for name in listing.names
        if (name in allowed if allowed is not None else not name.startswith("_"))
    )
    logger.debug(
        "Submodules of %s: %s (public: %s)", package_name, listing.names, modules
    )
    return Submodules(package_name, modules, listing.names, listing.issues)


def _grouped(
    declarations: Iterable[Declaration],
    groups: Mapping[str, str],
    skip: SkipMember | None,
    *,
    public: Callable[[str], bool | None],
) -> dict[str, object]:
    """Sort names into ``<group>`` and ``all_<group>`` lists plus their kinds."""
    public_names: dict[str, list[str]] = {group: [] for group in groups.values()}
    all_names: dict[str, list[str]] = {group: [] for group in groups.values()}
    kinds: dict[str, DirectiveKind] = {}
    for declaration in declarations:
        kind = directive_kind(declaration)
        group = groups.get(kind)
        if group is None:
            continue
        name = short_name(declaration.qualified_name)
        listed = public(name)
        default_private = name.startswith("_") if listed is None else not listed
        decision = skip(declaration, default_private) if skip is not None else None
        if decision is True:
            logger.debug("Skipping %s: skip handler", declaration.qualified_name)
            continue
        kinds[name] = kind
        all_names[group].append(name)
        if decision is False or not default_private:
            public_names[group].append(name)
        else:
            logger.debug("%s is listed as private only", declaration.qualified_name)
    result: dict[str, object] = {}
    for group in groups.values():
        result[group] = tuple(sorted(set(public_names[group])))
        result[f"all_{group}"] = tuple(sorted(set(all_names[group])))
    result["kinds"] = tuple(sorted(kinds.items()))
    return result


def _resolution_issues(documentation: CythonDocumentation) -> tuple[ResolutionIssue, ...]:
    return tuple(
        issue for issue in documentation.issues if isinstance(issue, ResolutionIssue)
    )
