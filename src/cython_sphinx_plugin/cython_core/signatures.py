"""Format parameter lists of Cython and Python signatures."""

from __future__ import annotations

from collections.abc import Sequence

from cython_sphinx_plugin.cython_core.model import Parameter, SignatureParts

_STAR_PREFIXES = {"var_positional": "*", "var_keyword": "**"}


def format_parameter(parameter: Parameter, *, typed: bool) -> str:
    """Spell one parameter, with or without its type, and its default."""
    spelling = (
        _c_parameter(parameter, typed=typed)
        if parameter.kind == "c"
        else _python_parameter(parameter, typed=typed)
    )
    if parameter.default is not None:
        spelling = f"{spelling}={parameter.default}"
    return spelling


def _c_parameter(parameter: Parameter, *, typed: bool) -> str:
    name = parameter.name
    type_spelling = parameter.type_spelling
    if not typed or type_spelling is None:
        return name or (type_spelling or "")
    if parameter.annotated:
        return f"{name}: {type_spelling}"
    if parameter.spelling:
        return parameter.spelling
    return f"{type_spelling} {name}" if name else type_spelling


def _python_parameter(parameter: Parameter, *, typed: bool) -> str:
    star = _STAR_PREFIXES.get(parameter.kind, "")
    spelling = f"{star}{parameter.name}"
    type_spelling = parameter.type_spelling
    if not typed or type_spelling is None:
        return spelling
    if parameter.annotated:
        return f"{spelling}: {type_spelling}"
    if parameter.spelling:
        return f"{star}{parameter.spelling}"
    return f"{type_spelling} {spelling}"


def format_signature(
    parts: SignatureParts,
    parameters: Sequence[Parameter],
    return_type: str | None,
    *,
    typed: bool,
) -> str:
    """Spell a whole function signature from its written parts and parameters."""
    spelled = format_parameters(parameters, typed=typed, varargs=parts.varargs)
    head = parts.head if typed else parts.untyped_head
    if parts.python:
        signature = f"{head}({spelled})"
        return f"{signature} -> {return_type}" if typed and return_type else signature
    return f"{head}({spelled}){parts.tail}"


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
