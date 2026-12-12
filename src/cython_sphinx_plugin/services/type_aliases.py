"""Apply type aliases (``cython_type_aliases``) to Python annotations of declarations."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import replace

from cython_sphinx_plugin.cython_core.model import Declaration, Overload, Parameter
from cython_sphinx_plugin.cython_core.signatures import format_parameters

logger = logging.getLogger(__name__)

_PYTHON_KEY = ("python",)


def alias_text(text: str, aliases: Mapping[str, str]) -> str:
    """Replace each whole (dotted) name that is an alias key with its value.

    ``Vector`` matches in ``list[Vector]`` but not in ``Vectors`` or ``geo.Vector``.
    """
    if not aliases or not text:
        return text
    keys = sorted(aliases, key=len, reverse=True)
    pattern = re.compile(
        "|".join(rf"(?<![\w.]){re.escape(key)}(?![\w.])" for key in keys)
    )
    return pattern.sub(lambda match: aliases[match.group(0)], text)


def apply_type_aliases(declaration: Declaration, aliases: Mapping[str, str]) -> Declaration:
    """Return ``declaration`` with aliases applied to its Python annotations.

    C declarations, C-typed ``def`` parameters and parameter names or defaults are
    never aliased; the same object is returned when nothing changes.
    """
    if not aliases or declaration.signature_key != _PYTHON_KEY:
        return declaration
    if declaration.kind == "function":
        aliased = _aliased_function(declaration, aliases)
    elif declaration.kind in ("variable", "field") and declaration.type_spelling:
        aliased = _aliased_data(declaration, aliases)
    elif declaration.kind == "property" and declaration.signature:
        aliased = _aliased_property(declaration, aliases)
    else:
        return declaration
    if aliased == declaration:
        return declaration
    logger.debug(
        "Aliased %s: %r -> %r",
        declaration.qualified_name,
        declaration.signature,
        aliased.signature,
    )
    return aliased


def _aliased_function(declaration: Declaration, aliases: Mapping[str, str]) -> Declaration:
    if declaration.parameters is None or declaration.signature is None:
        return declaration
    parameters = _aliased_parameters(declaration.parameters, aliases)
    return_type = _aliased_optional(declaration.return_type, aliases)
    overloads = tuple(_aliased_overload(item, aliases) for item in declaration.overloads)
    if (
        parameters == declaration.parameters
        and return_type == declaration.return_type
        and overloads == declaration.overloads
    ):
        return declaration
    return replace(
        declaration,
        parameters=parameters,
        return_type=return_type,
        signature=_function_signature(declaration.signature, parameters, return_type),
        overloads=overloads,
    )


def _aliased_overload(overload: Overload, aliases: Mapping[str, str]) -> Overload:
    parameters = _aliased_parameters(overload.parameters, aliases)
    return_type = _aliased_optional(overload.return_type, aliases)
    if parameters == overload.parameters and return_type == overload.return_type:
        return overload
    return replace(
        overload,
        parameters=parameters,
        return_type=return_type,
        signature=_function_signature(overload.signature, parameters, return_type),
    )


def _aliased_parameters(
    parameters: tuple[Parameter, ...], aliases: Mapping[str, str]
) -> tuple[Parameter, ...]:
    """Alias the annotations of parameters; C-typed parameters keep their type."""
    return tuple(
        replace(parameter, type_spelling=alias_text(parameter.type_spelling, aliases))
        if parameter.annotated and parameter.type_spelling
        else parameter
        for parameter in parameters
    )


def _aliased_optional(text: str | None, aliases: Mapping[str, str]) -> str | None:
    return None if text is None else alias_text(text, aliases)


def _function_signature(
    signature: str, parameters: tuple[Parameter, ...], return_type: str | None
) -> str:
    """Rebuild ``head(parameters) -> return`` keeping the text before the ``(``."""
    head = signature.partition("(")[0]
    rebuilt = f"{head}({format_parameters(parameters, typed=True)})"
    return f"{rebuilt} -> {return_type}" if return_type else rebuilt


def _aliased_data(declaration: Declaration, aliases: Mapping[str, str]) -> Declaration:
    old = declaration.type_spelling or ""
    new = alias_text(old, aliases)
    if new == old:
        return declaration
    name = declaration.qualified_name.rsplit(".", 1)[-1]
    signature = declaration.signature or ""
    prefix = f"{name}: {old}"
    if signature.startswith(prefix):
        signature = f"{name}: {new}{signature[len(prefix):]}"
    else:
        logger.debug("Unexpected data signature %r of %s", signature, name)
    return replace(declaration, type_spelling=new, signature=signature)


def _aliased_property(declaration: Declaration, aliases: Mapping[str, str]) -> Declaration:
    signature = declaration.signature or ""
    head, separator, annotation = signature.partition(": ")
    if not separator or not head.startswith("property "):
        return declaration
    new = alias_text(annotation, aliases)
    if new == annotation:
        return declaration
    return replace(declaration, signature=f"{head}: {new}")
