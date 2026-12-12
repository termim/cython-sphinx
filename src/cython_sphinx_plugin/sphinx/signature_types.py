"""Find the type names and the value name in a rendered Cython signature.

The cython domain turns each span into a cross-reference. The scan is plain text
processing so that hand-written directives, docstring signatures and signatures changed
by event handlers are covered the same way as generated ones. A data or field value that
is one dotted name is found too.
"""

from __future__ import annotations

import builtins
import re
from collections.abc import Iterator
from dataclasses import dataclass

from sphinx.util import logging

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TypeNameSpan:
    """A type or value name in a signature: ``signature[start:end] == name``."""

    start: int
    end: int
    name: str


_KEYWORDS = frozenset(
    {
        "cdef", "cpdef", "def", "async", "class", "ctypedef", "struct", "union", "enum",
        "fused", "inline", "api", "public", "readonly", "extern", "static", "packed",
        "property", "const", "volatile", "unsigned", "signed", "except", "noexcept",
        "nogil", "with", "gil", "not", "or", "and", "is", "in", "lambda", "await",
        "None", "True", "False", "NULL", "Python",
    }
)  # fmt: skip
_C_TYPES = frozenset(
    {
        "void", "char", "short", "int", "long", "float", "double", "bint", "complex",
        "size_t", "ssize_t", "Py_ssize_t", "Py_hash_t", "Py_UCS4", "Py_UNICODE",
        "ptrdiff_t", "intptr_t", "uintptr_t", "int8_t", "int16_t", "int32_t", "int64_t",
        "uint8_t", "uint16_t", "uint32_t", "uint64_t",
    }
)  # fmt: skip
_PYTHON_TYPES = frozenset(
    name for name, value in vars(builtins).items() if isinstance(value, type)
) | {"object", "unicode", "basestring"}
_NOT_TYPES = _KEYWORDS | _C_TYPES | _PYTHON_TYPES
# Cython's pure-Python type namespace (``cython.int``) has no link target.
_CYTHON_NAMESPACE = "cython"
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
_TAIL_KEYWORDS = frozenset({"except", "noexcept", "nogil", "with"})
_CALLABLE_TYPES = frozenset({"function", "class", "type", "exception"})
_ANNOTATED_TYPES = frozenset({"data", "field", "property"})
_NO_TYPES = frozenset({"module", "decorator", "enumerator", "struct", "union", "enum"})
_NONE_CHECK = re.compile(r"\s+(?:not|or)\s+None\s*$")
# Object types whose signature may end with `` = value``.
_VALUE_TYPES = frozenset({"data", "field"})
# Builtins (``None``, ``len``, ``int``) are never documented objects.
_BUILTIN_NAMES = frozenset(dir(builtins))
_VALUE_SEPARATOR = " = "
_OPENERS = "([{"
_CLOSERS = ")]}"
_QUOTES = "'\""


def _layout(text: str) -> tuple[list[int], list[bool]]:
    """Return the bracket depth and whether it is quoted, for every character."""
    depths: list[int] = []
    quoted: list[bool] = []
    depth = 0
    quote: str | None = None
    escaped = False
    for char in text:
        if quote is not None:
            depths.append(depth)
            quoted.append(True)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in _QUOTES:
            quote = char
            depths.append(depth)
            quoted.append(True)
            continue
        if char in _CLOSERS:
            depth = max(depth - 1, 0)
        depths.append(depth)
        quoted.append(False)
        if char in _OPENERS:
            depth += 1
    return depths, quoted


def _words(text: str, offset: int) -> Iterator[tuple[int, int, str, int]]:
    """Yield ``(start, end, word, depth)`` for every unquoted name in ``text``.

    Offsets are absolute (``offset`` is where ``text`` starts). C++ ``a::b`` names and
    names that continue a number or an attribute access are skipped.
    """
    depths, quoted = _layout(text)
    for match in _WORD.finditer(text):
        start, end = match.span()
        if quoted[start]:
            continue
        if text[end : end + 2] == "::" or (start >= 2 and text[start - 2 : start] == "::"):
            continue
        if start > 0 and (text[start - 1].isdigit() or text[start - 1] == "."):
            continue
        yield offset + start, offset + end, match.group(), depths[start]


def _is_type_name(word: str) -> bool:
    """Whether ``word`` may name a documented type (not a keyword or builtin)."""
    return word not in _NOT_TYPES and word.split(".", 1)[0] != _CYTHON_NAMESPACE


def _type_words(text: str, offset: int) -> list[TypeNameSpan]:
    """Return the type names in a type or annotation text."""
    return [
        TypeNameSpan(start, end, word)
        for start, end, word, _ in _words(text, offset)
        if _is_type_name(word)
    ]


def _top_level(text: str, token: str) -> int:
    """Return the index of the first ``token`` outside brackets and quotes, else -1."""
    depths, quoted = _layout(text)
    index = text.find(token)
    while index >= 0:
        if depths[index] == 0 and not quoted[index]:
            return index
        index = text.find(token, index + 1)
    return -1


def _matching_paren(text: str, open_index: int) -> int:
    """Return the index of the ``)`` closing ``text[open_index]``, else -1."""
    depths, quoted = _layout(text)
    level = depths[open_index]
    for index in range(open_index + 1, len(text)):
        if text[index] == ")" and not quoted[index] and depths[index] == level:
            return index
    return -1


def _split_top_level(text: str, offset: int) -> Iterator[tuple[str, int]]:
    """Split ``text`` on commas outside brackets and quotes, with absolute offsets."""
    depths, quoted = _layout(text)
    start = 0
    for index, char in enumerate(text):
        if char == "," and depths[index] == 0 and not quoted[index]:
            yield text[start:index], offset + start
            start = index + 1
    yield text[start:], offset + start


def _parameter_types(segment: str, offset: int) -> list[TypeNameSpan]:
    """Return the type names of one parameter; its name and default are skipped."""
    equals = _top_level(segment, "=")
    head = segment if equals < 0 else segment[:equals]
    none_check = _NONE_CHECK.search(head)
    if none_check is not None:
        head = head[: none_check.start()]
    colon = _top_level(head, ":")
    if colon >= 0:
        # A Python annotation: the name is before the colon.
        return _type_words(head[colon + 1 :], offset + colon + 1)
    # A C-typed or untyped parameter: the last top-level name is the parameter name.
    words = list(_words(head, offset))
    top_level = [word for word in words if word[3] == 0]
    name = top_level[-1] if top_level else None
    return [
        TypeNameSpan(start, end, word)
        for start, end, word, depth in words
        if (start, end, word, depth) != name and _is_type_name(word)
    ]


def _return_annotation(tail: str, offset: int) -> list[TypeNameSpan]:
    """Return the type names of a ``-> annotation`` after the parameter list."""
    arrow = _top_level(tail, "->")
    if arrow < 0:
        return []
    start = arrow + 2
    annotation = tail[start:]
    for word_start, _, word, depth in _words(annotation, 0):
        if depth == 0 and word in _TAIL_KEYWORDS:
            annotation = annotation[:word_start]
            break
    annotation = annotation.rstrip().removesuffix(":")
    return _type_words(annotation, offset + start)


def _parameters(rest: str, offset: int) -> list[TypeNameSpan] | None:
    """Return the type names of ``(parameters) -> annotation``; None when unterminated."""
    close = _matching_paren(rest, 0)
    if close < 0:
        return None
    spans: list[TypeNameSpan] = []
    for segment, segment_offset in _split_top_level(rest[1:close], offset + 1):
        stripped = segment.lstrip()
        segment_offset += len(segment) - len(stripped)
        for stars in ("**", "*"):
            if stripped.startswith(stars):
                stripped = stripped[len(stars) :]
                segment_offset += len(stars)
                break
        if stripped.strip() in {"", "/", "..."}:
            continue
        spans.extend(_parameter_types(stripped, segment_offset))
    spans.extend(_return_annotation(rest[close + 1 :], offset + close + 1))
    return spans


def _annotation(rest: str, offset: int) -> list[TypeNameSpan]:
    """Return the type names of ``: annotation = value`` after a data or field name."""
    stripped = rest.lstrip()
    if not stripped.startswith(":"):
        return []
    start = len(rest) - len(stripped) + 1
    annotation = rest[start:]
    value = _top_level(annotation, " = ")
    if value >= 0:
        annotation = annotation[:value]
    return _type_words(annotation, offset + start)


def signature_type_names(
    signature: str, object_type: str, name_start: int, name_end: int
) -> tuple[TypeNameSpan, ...]:
    """Return the type names in ``signature`` whose name is ``[name_start, name_end)``."""
    if object_type in _NO_TYPES:
        logger.debug("A Cython %s signature has no type names: %r", object_type, signature)
        return ()
    if not 0 <= name_start < name_end <= len(signature):
        logger.debug(
            "Name span %d-%d is outside the signature %r", name_start, name_end, signature
        )
        return ()
    spans = _type_words(signature[:name_start], 0)
    rest = signature[name_end:]
    if object_type in _CALLABLE_TYPES and rest.startswith("("):
        parameters = _parameters(rest, name_end)
        if parameters is None:
            logger.debug("Unterminated parameter list in %r", signature)
        else:
            spans.extend(parameters)
    elif object_type in _ANNOTATED_TYPES:
        spans.extend(_annotation(rest, name_end))
    spans.sort(key=lambda span: span.start)
    logger.debug(
        "Type names in %s signature %r: %s",
        object_type,
        signature,
        [span.name for span in spans],
    )
    return tuple(spans)


def signature_value_name(
    signature: str, object_type: str, name_start: int, name_end: int
) -> TypeNameSpan | None:
    """Return the value of a data or field signature when it is one dotted name."""
    if object_type not in _VALUE_TYPES:
        return None
    if not 0 <= name_start < name_end <= len(signature):
        logger.debug(
            "Name span %d-%d is outside the signature %r", name_start, name_end, signature
        )
        return None
    rest = signature[name_end:]
    separator = _top_level(rest, _VALUE_SEPARATOR)
    if separator < 0:
        return None
    raw = rest[separator + len(_VALUE_SEPARATOR) :]
    value = raw.strip()
    if _WORD.fullmatch(value) is None:
        logger.debug("The value of %r is not a single name", signature)
        return None
    first = value.split(".", 1)[0]
    if first in _KEYWORDS or first in _BUILTIN_NAMES or first == _CYTHON_NAMESPACE:
        logger.debug("The value %r of %r is a keyword or builtin", value, signature)
        return None
    start = name_end + separator + len(_VALUE_SEPARATOR) + len(raw) - len(raw.lstrip())
    logger.debug("Value name in %s signature %r: %s", object_type, signature, value)
    return TypeNameSpan(start, start + len(value), value)
