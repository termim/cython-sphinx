"""Read function headers as written: parameters, defaults, and except clauses."""

from __future__ import annotations

import bisect
import logging
import tokenize
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal

from cython_sphinx_plugin.cython_core.assignment_text import (
    read_source_tokens,
    spell_tokens,
)

logger = logging.getLogger(__name__)

HeaderKind = Literal["def", "async def", "cdef", "cpdef", "c"]
Tokens = tuple[tokenize.TokenInfo, ...]

_LAYOUT_TOKENS = frozenset(
    {tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING}
)
_OPENING = frozenset({"(", "[", "{"})
_CLOSING = frozenset({")", "]", "}"})
# Leading words that are not part of a C function's return type.
_STORAGE_KEYWORDS = frozenset(
    {"def", "async", "cdef", "cpdef", "inline", "public", "api", "extern", "static", "readonly"}
)
# A line whose first word (after the storage keywords) is one of these is no header.
_NOT_HEADERS = frozenset(
    {
        "class", "cppclass", "ctypedef", "struct", "union", "enum", "fused", "cimport",
        "import", "from", "include", "DEF", "IF", "ELIF", "ELSE", "return", "print",
        "del", "assert", "raise", "yield", "await", "global", "nonlocal", "if", "elif",
        "else", "while", "for", "with", "try", "except", "finally", "lambda", "pass",
        "not", "and", "or", "in", "is",
    }
)  # fmt: skip
# Tokens allowed before a function's name: its return type.
_RETURN_TYPE_OPS = frozenset({"*", "&", ".", "[", "]", ","})
# Words of a C declarator that are never the parameter's name.
_TYPE_WORDS = frozenset(
    {
        "const", "volatile", "unsigned", "signed", "short", "long", "int", "char",
        "float", "double", "void", "noexcept", "nogil", "except",
    }
)  # fmt: skip


@dataclass(frozen=True)
class WrittenParameter:
    """One parameter of a function header, as written.

    ``declarator`` is the text without default and annotation when a C type is written
    (``int *p``, ``Point p``); ``type_text`` is that declarator without the name
    (``int *``), or the whole declarator of an unnamed parameter. Both are None for a
    bare name.
    """

    name: str
    star: str
    declarator: str | None
    type_text: str | None
    annotation: str | None
    default: str | None


@dataclass(frozen=True)
class FunctionHeader:
    """The written header of one function: head, parameters, and tail.

    ``head`` is the return type and the name without storage keywords (``int *f``);
    ``tail`` is the text after the parameter list (``except? -1 nogil``) without a
    ``-> annotation``, which is ``return_annotation``. ``docstring_line`` is the line
    where a docstring right after the header starts, or None.
    """

    name: str
    line: int
    kind: HeaderKind
    head: str
    return_text: str | None
    parameters: tuple[WrittenParameter, ...]
    varargs: bool
    tail: str | None
    return_annotation: str | None
    docstring_line: int | None = None


@dataclass(frozen=True)
class FunctionHeaders:
    """The function headers of one source file, sorted by line."""

    headers: tuple[FunctionHeader, ...] = ()

    def for_function(self, name: str, line: int) -> FunctionHeader | None:
        """Return the first header on or after ``line`` when it is the header of ``name``.

        A decorated function is found from its first decorator line; a different
        function in between means that ``name`` has no header there.
        """
        lines = [header.line for header in self.headers]
        index = bisect.bisect_left(lines, line)
        if index < len(self.headers) and self.headers[index].name == name:
            return self.headers[index]
        logger.debug("No header of %s at or after line %d", name, line)
        return None


def read_function_headers(path: Path) -> FunctionHeaders:
    """Return the function headers of ``path``; never raise for bad input."""
    source = read_source_tokens(path, "function headers")
    if source is None:
        logger.debug("No function headers read from %s", path)
        return FunctionHeaders()
    text, tokens = source
    lines = text.splitlines()
    headers: list[FunctionHeader] = []
    logical_lines = _logical_lines(tokens)
    for index, logical_line in enumerate(logical_lines):
        header = _header(logical_line, lines)
        if header is None:
            continue
        following = logical_lines[index + 1] if index + 1 < len(logical_lines) else None
        header = replace(header, docstring_line=_docstring_line(logical_line, following))
        logger.debug(
            "Header of %s at line %d: %d parameter(s), tail %r, docstring at %s",
            header.name,
            header.line,
            len(header.parameters),
            header.tail,
            header.docstring_line,
        )
        headers.append(header)
    logger.debug("Read %d function header(s) from %s", len(headers), path)
    return FunctionHeaders(tuple(headers))


def _logical_lines(tokens: list[tokenize.TokenInfo]) -> list[Tokens]:
    """Split tokens into logical lines of code tokens, without comments and layout."""
    logical_lines: list[Tokens] = []
    current: list[tokenize.TokenInfo] = []
    for token in tokens:
        if token.type in _LAYOUT_TOKENS or token.type == tokenize.ENDMARKER:
            continue
        if token.type == tokenize.NEWLINE:
            if current:
                logical_lines.append(tuple(current))
            current = []
            continue
        current.append(token)
    if current:
        logical_lines.append(tuple(current))
    return logical_lines


def _is_op(token: tokenize.TokenInfo, string: str) -> bool:
    return token.type == tokenize.OP and token.string == string


def _is_name(token: tokenize.TokenInfo, string: str | None = None) -> bool:
    return token.type == tokenize.NAME and (string is None or token.string == string)


def _header_kind(tokens: Tokens) -> HeaderKind:
    first = tokens[0].string
    if first == "async" and len(tokens) > 1 and _is_name(tokens[1], "def"):
        return "async def"
    if first in ("def", "cdef", "cpdef"):
        return first  # type: ignore[return-value]
    return "c"


def _header(tokens: Tokens, lines: list[str]) -> FunctionHeader | None:
    """Return the header of one logical line, or None when it is not a header."""
    if not _is_name(tokens[0]) or tokens[0].string in _NOT_HEADERS:
        return None
    kind = _header_kind(tokens)
    start = 0
    while start < len(tokens) and _is_name(tokens[start]):
        if tokens[start].string not in _STORAGE_KEYWORDS:
            break
        start += 1
    if start == len(tokens) or tokens[start].string in _NOT_HEADERS:
        return None
    name_index = _name_index(tokens, start)
    if name_index is None:
        return None
    if kind == "c" and not _is_c_declaration(tokens, start, name_index):
        return None
    close = _matching_close(tokens, name_index + 1)
    if close is None:
        return None

    parameters, varargs = _parameters(tokens[name_index + 2 : close], lines)
    tail, return_annotation = _tail(tokens[close + 1 :], lines)
    return_tokens = tokens[start:name_index]
    return FunctionHeader(
        name=tokens[name_index].string,
        line=tokens[0].start[0],
        kind=kind,
        head=spell_tokens(tokens[start : name_index + 1], lines),
        return_text=spell_tokens(return_tokens, lines).strip() if return_tokens else None,
        parameters=parameters,
        varargs=varargs,
        tail=tail,
        return_annotation=return_annotation,
    )


def _name_index(tokens: Tokens, start: int) -> int | None:
    """Return the index of the function's name: the first name followed by ``(``."""
    depth = 0
    for index in range(start, len(tokens) - 1):
        token = tokens[index]
        if depth == 0 and _is_name(token) and _is_op(tokens[index + 1], "("):
            return index
        if token.type == tokenize.OP:
            if token.string in _OPENING:
                depth += 1
            elif token.string in _CLOSING:
                depth -= 1
            elif depth == 0 and token.string not in _RETURN_TYPE_OPS:
                return None
        elif depth == 0 and token.type != tokenize.NAME:
            return None
    return None


def _is_c_declaration(tokens: Tokens, start: int, name_index: int) -> bool:
    """Return whether a line without ``def``/``cdef``/``cpdef`` declares a C function.

    A declaration in a ``cdef extern`` block or a ``cdef:`` block has a return type; a
    call statement (``f(x)``, ``obj.method(x)``) has none, or a ``.`` before the name.
    """
    if name_index == start:
        return False
    return not _is_op(tokens[name_index - 1], ".")


def _matching_close(tokens: Tokens, open_index: int) -> int | None:
    depth = 0
    for index in range(open_index, len(tokens)):
        token = tokens[index]
        if token.type != tokenize.OP:
            continue
        if token.string in _OPENING:
            depth += 1
        elif token.string in _CLOSING:
            depth -= 1
            if depth == 0:
                return index
    return None


def _segments(tokens: Tokens) -> list[Tokens]:
    """Split a parameter list at its top-level commas.

    A comma or ``:`` inside a ``lambda`` default belongs to the lambda's own parameters.
    """
    segments: list[Tokens] = []
    current: list[tokenize.TokenInfo] = []
    depth = 0
    lambdas = 0
    for token in tokens:
        if token.type == tokenize.OP:
            if token.string in _OPENING:
                depth += 1
            elif token.string in _CLOSING:
                depth -= 1
            elif depth == 0 and token.string == ":" and lambdas:
                lambdas -= 1
            elif depth == 0 and token.string == "," and not lambdas:
                segments.append(tuple(current))
                current = []
                continue
        elif depth == 0 and _is_name(token, "lambda"):
            lambdas += 1
        current.append(token)
    if current:
        segments.append(tuple(current))
    return [segment for segment in segments if segment]


def _parameters(
    tokens: Tokens, lines: list[str]
) -> tuple[tuple[WrittenParameter, ...], bool]:
    """Return the written parameters of a parameter list, and whether it has ``...``."""
    parameters: list[WrittenParameter] = []
    varargs = False
    for segment in _segments(tokens):
        if len(segment) == 1 and segment[0].string in ("/", "*"):
            continue
        if len(segment) == 1 and segment[0].string == "...":
            varargs = True
            continue
        parameters.append(_written_parameter(segment, lines))
    return tuple(parameters), varargs


def _split_at(tokens: Tokens, string: str) -> tuple[Tokens, Tokens | None]:
    """Split at the first top-level ``string`` operator before any ``lambda``."""
    depth = 0
    for index, token in enumerate(tokens):
        if depth == 0 and _is_name(token, "lambda"):
            break
        if token.type != tokenize.OP:
            continue
        if token.string in _OPENING:
            depth += 1
        elif token.string in _CLOSING:
            depth -= 1
        elif depth == 0 and token.string == string:
            return tokens[:index], tokens[index + 1 :]
    return tokens, None


def _written_parameter(segment: Tokens, lines: list[str]) -> WrittenParameter:
    declared, default_tokens = _split_at(segment, "=")
    default = spell_tokens(default_tokens, lines).strip() if default_tokens else None
    star = ""
    if declared and declared[0].type == tokenize.OP and declared[0].string in ("*", "**"):
        star = declared[0].string
        declared = declared[1:]
    named, annotation_tokens = _split_at(declared, ":")
    if annotation_tokens is not None:
        annotation = spell_tokens(annotation_tokens, lines).strip() or None
        name = named[-1].string if named else ""
        return WrittenParameter(name, star, None, None, annotation, default)
    declared = _without_none_check(declared)
    if (
        len(declared) == 1
        and _is_name(declared[0])
        and declared[0].string not in _TYPE_WORDS
    ):
        return WrittenParameter(declared[0].string, star, None, None, None, default)
    declarator = spell_tokens(declared, lines).strip() if declared else None
    name_index = _declarator_name(declared)
    if name_index is None:
        return WrittenParameter("", star, declarator, declarator, None, default)
    before, after = declared[:name_index], declared[name_index + 1 :]
    type_text = (
        (spell_tokens(before, lines) if before else "")
        + (spell_tokens(after, lines) if after else "")
    ).strip()
    return WrittenParameter(
        declared[name_index].string, star, declarator, type_text or None, None, default
    )


def _without_none_check(tokens: Tokens) -> Tokens:
    """Drop a trailing ``not None`` or ``or None`` argument clause."""
    if (
        len(tokens) > 2
        and _is_name(tokens[-1], "None")
        and tokens[-2].type == tokenize.NAME
        and tokens[-2].string in ("not", "or")
    ):
        return tokens[:-2]
    return tokens


def _declarator_name(tokens: Tokens) -> int | None:
    """Return the index of a C declarator's name; None for an unnamed parameter."""
    for index in range(len(tokens) - 1, 0, -1):
        token = tokens[index]
        if not _is_name(token) or token.string in _TYPE_WORDS:
            continue
        following = tokens[index + 1] if index + 1 < len(tokens) else None
        if following is None or following.type != tokenize.NAME:
            return index
    return None


def _tail(tokens: Tokens, lines: list[str]) -> tuple[str | None, str | None]:
    """Return the text after the parameter list, and a ``->`` return annotation."""
    end = len(tokens)
    depth = 0
    arrow: int | None = None
    for index, token in enumerate(tokens):
        if token.type != tokenize.OP:
            continue
        if token.string in _OPENING:
            depth += 1
        elif token.string in _CLOSING:
            depth -= 1
        elif depth == 0 and token.string == "->" and arrow is None:
            arrow = index
        elif depth == 0 and token.string == ":":
            end = index
            break
    if arrow is not None:
        tail_tokens, annotation_tokens = tokens[:arrow], tokens[arrow + 1 : end]
    else:
        tail_tokens, annotation_tokens = tokens[:end], ()
    tail = spell_tokens(tail_tokens, lines).strip() if tail_tokens else None
    annotation = (
        spell_tokens(annotation_tokens, lines).strip() if annotation_tokens else None
    )
    return tail or None, annotation or None


def _docstring_line(tokens: Tokens, following: Tokens | None) -> int | None:
    """Return the line where the docstring after a header starts, or None.

    The header ends at its first ``:`` outside brackets after the parameter list. A
    string right after it on the same logical line, or a string that starts the next
    logical line, is the docstring. A header without ``:`` (a ``.pxd`` or extern
    declaration) has none.
    """
    depth = 0
    opened = False
    for index, token in enumerate(tokens):
        if token.type == tokenize.OP and token.string in _OPENING:
            depth += 1
            opened = True
        elif token.type == tokenize.OP and token.string in _CLOSING:
            depth -= 1
        elif opened and depth == 0 and _is_op(token, ":"):
            if index + 1 < len(tokens):
                after = tokens[index + 1]
                return after.start[0] if after.type == tokenize.STRING else None
            if following and following[0].type == tokenize.STRING:
                return following[0].start[0]
            return None
    return None
