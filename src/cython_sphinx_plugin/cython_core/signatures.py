"""Format parameter lists of Cython and Python signatures."""

from __future__ import annotations

from collections.abc import Sequence

from cython_sphinx_plugin.cython_core.model import Parameter

_STAR_PREFIXES = {"var_positional": "*", "var_keyword": "**"}


def format_parameter(parameter: Parameter, *, typed: bool) -> str:
    """Spell one parameter, with or without its type."""
    name = parameter.name
    type_spelling = parameter.type_spelling
    if parameter.kind == "c":
        if not typed or type_spelling is None:
            return name or (type_spelling or "")
        return f"{type_spelling} {name}" if name else type_spelling

    spelling = f"{_STAR_PREFIXES.get(parameter.kind, '')}{name}"
    if typed and type_spelling is not None:
        if parameter.annotated:
            spelling = f"{spelling}: {type_spelling}"
        else:
            spelling = f"{type_spelling} {spelling}"
    if parameter.default is not None:
        spelling = f"{spelling}={parameter.default}"
    return spelling


def format_parameters(
    parameters: Sequence[Parameter], *, typed: bool, varargs: bool = False
) -> str:
    """Join parameters with the ``/`` and ``*`` markers and an optional ``...``."""
    has_var_positional = any(item.kind == "var_positional" for item in parameters)
    last_positional_only = max(
        (
            index
            for index, item in enumerate(parameters)
            if item.kind == "positional_only"
        ),
        default=None,
    )
    spellings: list[str] = []
    keyword_marker_added = has_var_positional
    for index, parameter in enumerate(parameters):
        if parameter.kind == "keyword_only" and not keyword_marker_added:
            spellings.append("*")
            keyword_marker_added = True
        spellings.append(format_parameter(parameter, typed=typed))
        if index == last_positional_only:
            spellings.append("/")
    if varargs:
        spellings.append("...")
    return ", ".join(spellings)
