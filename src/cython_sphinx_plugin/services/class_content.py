"""Class signatures, class docstrings, and docstring signatures, as autodoc builds them."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from cython_sphinx_plugin.cython_core.model import Declaration
from cython_sphinx_plugin.services.cython_documentation_service import (
    ALL,
    MemberSelection,
)
from cython_sphinx_plugin.services.inheritance import short_name

ClassContent = Literal["class", "init", "both"]
CLASS_CONTENTS: tuple[ClassContent, ...] = ("class", "init", "both")

logger = logging.getLogger(__name__)

# Constructor lookup order (Reconciliation item 6). Cython forbids ``__new__`` in
# ``cdef class``; extension types commonly take their arguments in ``__cinit__``.
_CONSTRUCTORS: dict[str, tuple[str, ...]] = {
    "python_class": ("__new__", "__init__"),
    "extension_type": ("__init__", "__cinit__"),
}
# Docstring sources for ``class-doc-from: init`` (Reconciliation item 8).
_INIT_DOCSTRINGS: dict[str, tuple[str, ...]] = {
    "python_class": ("__init__", "__new__"),
    "extension_type": ("__init__", "__new__", "__cinit__"),
}
# Added to ``special-members`` by ``autodoc_class_signature = "separated"``.
SEPARATED_CONSTRUCTORS: tuple[str, ...] = ("__init__", "__new__", "__cinit__")
# The receiver parameters dropped from a constructor signature.
_RECEIVERS = frozenset({"self", "cls"})

# autodoc's ``py_ext_sig_re``: ``[module::][Class.]name[[types]](args)[ -> ret]``.
_SIGNATURE_LINE = re.compile(
    r"""^ ([\w.]+::)?            # explicit module name
          ([\w.]+\.)?            # module and/or class name(s)
          (\w+)  \s*             # thing name
          (?: \[\s*(.*)\s*])?    # optional: type parameters list
          (?: \((.*)\)           # optional: arguments
           (?:\s* -> \s* (.*))?  #           return annotation
          )? $
    """,
    re.VERBOSE,
)


@dataclass(frozen=True)
class ClassDocstringPart:
    """One part of a class docstring and the declaration it was written on."""

    text: str
    source: Declaration


def constructor_parameters(
    class_declaration: Declaration, members: Iterable[Declaration]
) -> str | None:
    """Return the constructor parameters without ``self``/``cls``; None if none."""
    by_name = _members_by_short_name(members)
    for name in _CONSTRUCTORS.get(class_declaration.kind, ()):
        member = by_name.get(name)
        if member is None or not member.signature:
            continue
        parameters = _parameter_text(member.signature)
        if parameters is None:
            logger.debug("Cannot read the parameters of %s", member.qualified_name)
            continue
        kept = [
            parameter for parameter in split_top_level(parameters)
            if parameter.split(":")[0].split("=")[0].strip() not in _RECEIVERS
        ]
        result = ", ".join(kept)
        logger.debug(
            "Constructor of %s: %s (%r)", class_declaration.qualified_name, name, result
        )
        return result
    logger.debug("No constructor found for %s", class_declaration.qualified_name)
    return None


def class_docstring(
    class_declaration: Declaration,
    members: Iterable[Declaration],
    content: ClassContent,
) -> tuple[ClassDocstringPart, ...]:
    """Return the class docstring parts for ``autoclass_content`` / ``class-doc-from``."""
    parts: list[ClassDocstringPart] = []
    if content in ("class", "both") and _has_text(class_declaration.docstring):
        parts.append(ClassDocstringPart(class_declaration.docstring or "", class_declaration))
    if content in ("init", "both"):
        by_name = _members_by_short_name(members)
        for name in _INIT_DOCSTRINGS.get(class_declaration.kind, ()):
            member = by_name.get(name)
            if member is not None and _has_text(member.docstring):
                parts.append(ClassDocstringPart(member.docstring or "", member))
                break
    logger.debug(
        "Class docstring of %s (%s) from: %s",
        class_declaration.qualified_name,
        content,
        [part.source.qualified_name for part in parts],
    )
    return tuple(parts)


def split_docstring_signatures(
    docstring: str | None, short_name: str
) -> tuple[tuple[str, ...], str | None]:
    """Remove leading signature lines of ``short_name`` from a docstring.

    Returns the signatures as ``(args)`` or ``(args) -> ret`` and the rest of the
    docstring (None when nothing is left), as ``autodoc_docstring_signature`` does.
    """
    if not docstring:
        return (), docstring
    lines = docstring.splitlines()
    signatures: list[str] = []
    for line in lines:
        match = _SIGNATURE_LINE.match(line.strip())
        if match is None or match.group(3) != short_name or match.group(5) is None:
            break
        arguments, annotation = match.group(5), match.group(6)
        signature = f"({arguments})" + (f" -> {annotation}" if annotation else "")
        signatures.append(signature)
        logger.debug("Docstring signature of %s: %s", short_name, signature)
    if not signatures:
        return (), docstring
    rest = "\n".join(lines[len(signatures) :]).strip("\n")
    return tuple(signatures), rest if rest.strip() else None


def separated_special_members(selection: MemberSelection) -> MemberSelection:
    """Add the constructor methods to a ``special-members`` selection."""
    if selection is ALL:
        return ALL
    current = tuple(selection or ())
    added = tuple(name for name in SEPARATED_CONSTRUCTORS if name not in current)
    logger.debug("Separated class signature adds special members %s", added)
    return (*current, *added)


def split_top_level(text: str) -> list[str]:
    """Split on commas outside brackets and string quotes; strip each part."""
    parts: list[str] = []
    depth = 0
    quote: str | None = None
    escaped = False
    current: list[str] = []
    for character in text:
        if quote is not None:
            current.append(character)
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == quote:
                quote = None
            continue
        if character in "'\"":
            quote = character
        elif character in "([{":
            depth += 1
        elif character in ")]}":
            depth -= 1
        elif character == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
            continue
        current.append(character)
    tail = "".join(current).strip()
    if tail or parts:
        parts.append(tail)
    return [part for part in parts if part]


def _parameter_text(signature: str) -> str | None:
    """Return the text between the signature's outer parentheses."""
    start = signature.find("(")
    if start < 0:
        return None
    depth = 0
    quote: str | None = None
    for index in range(start, len(signature)):
        character = signature[index]
        if quote is not None:
            if character == quote and signature[index - 1] != "\\":
                quote = None
            continue
        if character in "'\"":
            quote = character
        elif character in "([{":
            depth += 1
        elif character in ")]}":
            depth -= 1
            if depth == 0:
                return signature[start + 1 : index]
    return None


def _members_by_short_name(members: Iterable[Declaration]) -> dict[str, Declaration]:
    by_name: dict[str, Declaration] = {}
    for member in members:
        by_name.setdefault(short_name(member.qualified_name), member)
    return by_name


def _has_text(docstring: str | None) -> bool:
    return bool(docstring and docstring.strip())
