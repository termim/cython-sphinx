"""Type hints of declarations, for ``autodoc_typehints``-style rendering."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass

from cython_sphinx_plugin.cython_core.model import Declaration, Parameter
from cython_sphinx_plugin.services.class_content import constructor
from cython_sphinx_plugin.services.inheritance import is_class

logger = logging.getLogger(__name__)

_PREFIXES = {"var_positional": "*", "var_keyword": "**"}
_RECEIVERS = frozenset({"self", "cls"})


@dataclass(frozen=True)
class HintedParameter:
    """A named parameter with its type; ``prefix`` is ``""``, ``"*"`` or ``"**"``."""

    name: str
    prefix: str
    type_spelling: str


@dataclass(frozen=True)
class TypeHints:
    """Parameter types in signature order and the return type (None: no hint)."""

    parameters: tuple[HintedParameter, ...]
    return_type: str | None


def declaration_type_hints(
    declaration: Declaration, members: Iterable[Declaration] = ()
) -> TypeHints | None:
    """Return the hints autodoc would record, or None when there are none.

    Functions give their parameter and return types; classes give the parameter
    types of their constructor and no return type; other kinds give none.
    """
    hints: TypeHints | None = None
    if declaration.kind == "function":
        hints = _function_hints(declaration, keep_return=True)
    elif is_class(declaration):
        member = constructor(declaration, members)
        if member is not None:
            hints = _function_hints(member, keep_return=False)
    logger.debug("Type hints of %s: %s", declaration.qualified_name, hints)
    return hints


def _function_hints(declaration: Declaration, *, keep_return: bool) -> TypeHints | None:
    """Return the hints of one function; the receiver of a method is not a hint."""
    if declaration.parameters is None:
        return None
    parameters: tuple[Parameter, ...] = declaration.parameters
    if (
        declaration.member_parent is not None
        and parameters
        and parameters[0].name in _RECEIVERS
    ):
        parameters = parameters[1:]
    hinted = tuple(
        HintedParameter(
            parameter.name, _PREFIXES.get(parameter.kind, ""), parameter.type_spelling
        )
        for parameter in parameters
        if parameter.name and parameter.type_spelling is not None
    )
    return_type = declaration.return_type if keep_return else None
    if not hinted and return_type is None:
        return None
    return TypeHints(hinted, return_type)
