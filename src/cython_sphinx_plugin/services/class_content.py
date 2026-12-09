"""Class signatures, class docstrings, and docstring signatures, as autodoc builds them."""

from __future__ import annotations

import logging
import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import Literal

from cython_sphinx_plugin.cython_core.model import Declaration
from cython_sphinx_plugin.cython_core.signatures import format_parameters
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
    "exception": ("__new__", "__init__"),
    "extension_type": ("__init__", "__cinit__"),
}
# Docstring sources for ``class-doc-from: init`` (Reconciliation item 8).
_INIT_DOCSTRINGS: dict[str, tuple[str, ...]] = {
    "python_class": ("__init__", "__new__"),
    "exception": ("__init__", "__new__"),
    "extension_type": ("__init__", "__new__", "__cinit__"),
}
# Added to ``special-members`` by ``autodoc_class_signature = "separated"``.
SEPARATED_CONSTRUCTORS: tuple[str, ...] = ("__init__", "__new__", "__cinit__")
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


def _constructor_kind(class_declaration: Declaration) -> str:
    """The kind whose constructors apply: a ``cdef class`` exception is an extension type."""
    signature = class_declaration.signature or ""
    if class_declaration.kind == "exception" and signature.startswith("cdef class "):
        return "extension_type"
    return class_declaration.kind


def constructor(
    class_declaration: Declaration, members: Iterable[Declaration]
) -> Declaration | None:
    """Return the first constructor with a signature, in autodoc's lookup order."""
    by_name = _members_by_short_name(members)
    for name in _CONSTRUCTORS.get(_constructor_kind(class_declaration), ()):
        member = by_name.get(name)
        if member is None or not member.signature:
            continue
        logger.debug("Constructor of %s: %s", class_declaration.qualified_name, name)
        return member
    logger.debug("No constructor found for %s", class_declaration.qualified_name)
    return None


def constructor_parameters(
    class_declaration: Declaration,
    members: Iterable[Declaration],
    *,
    typed: bool = True,
) -> str | None:
    """Return the constructor parameters without ``self``/``cls``; None if none."""
    member = constructor(class_declaration, members)
    if member is None:
        return None
    if member.parameters is not None:
        parameters = member.parameters
        if parameters and parameters[0].kind not in _STAR_KINDS:
            parameters = parameters[1:]
        result = format_parameters(parameters, typed=typed)
    else:
        text = _parameter_text(member.signature or "")
        if text is None:
            logger.debug("Cannot read the parameters of %s", member.qualified_name)
            return None
        result = ", ".join(_without_receiver(split_top_level(text)))
    logger.debug(
        "Constructor parameters of %s (typed=%s): %r",
        class_declaration.qualified_name,
        typed,
        result,
    )
    return result


_STAR_KINDS = frozenset({"var_positional", "var_keyword"})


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
        for name in _INIT_DOCSTRINGS.get(_constructor_kind(class_declaration), ()):
            member = by_name.get(name)
            if member is not None and _has_text(member.docstring):
                parts.append(ClassDocstringPart(member.docstring or "", member))
                break
        if not parts and content == "init" and _has_text(class_declaration.docstring):
            # autodoc keeps the class docstring when no constructor has one.
            logger.debug(
                "No constructor docstring for %s; using the class docstring",
                class_declaration.qualified_name,
            )
            parts.append(
                ClassDocstringPart(class_declaration.docstring or "", class_declaration)
            )
    logger.debug(
        "Class docstring of %s (%s) from: %s",
        class_declaration.qualified_name,
        content,
        [part.source.qualified_name for part in parts],
    )
    return tuple(parts)


def split_docstring_signatures(
    docstring: str | None,
    names: str | Collection[str],
    *,
    is_class: bool = False,
) -> tuple[tuple[str, ...], str | None]:
    """Remove leading signature lines of one of ``names`` from a docstring.

    Returns the signatures as ``(args)`` or ``(args) -> ret`` and the rest of the
    docstring (None when nothing is left), as ``autodoc_docstring_signature`` does.
    For a class, ``names`` holds the class, ``__init__``, and its bases, and a
    ``-> None`` return annotation is dropped, as autodoc does.
    """
    if not docstring:
        return (), docstring
    accepted = {names} if isinstance(names, str) else set(names)
    lines = docstring.splitlines()
    signatures: list[str] = []
    for line in lines:
        match = _SIGNATURE_LINE.match(line.strip())
        if match is None or match.group(3) not in accepted or match.group(5) is None:
            break
        arguments, annotation = match.group(5), match.group(6)
        if is_class and annotation == "None":
            annotation = None
        signature = f"({arguments})" + (f" -> {annotation}" if annotation else "")
        signatures.append(signature)
        logger.debug("Docstring signature of %s: %s", match.group(3), signature)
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


def _without_receiver(parameters: list[str]) -> list[str]:
    """Drop the first parameter (``self``/``cls``, typed or not), as autodoc does.

    A first ``*args`` or ``**kwargs`` is not a receiver and is kept.
    """
    if parameters and not parameters[0].startswith("*"):
        return parameters[1:]
    return parameters


def _members_by_short_name(members: Iterable[Declaration]) -> dict[str, Declaration]:
    by_name: dict[str, Declaration] = {}
    for member in members:
        by_name.setdefault(short_name(member.qualified_name), member)
    return by_name


def _has_text(docstring: str | None) -> bool:
    return bool(docstring and docstring.strip())
