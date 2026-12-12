"""Read assignment values and docstrings from Cython source text."""

from __future__ import annotations

import ast
import io
import logging
import tokenize
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

# Tokens that carry no code: layout and comments.
_LAYOUT_TOKENS = frozenset(
    {tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING}
)
# Statements whose ``=`` is not a binding of a Python name: Cython declarations,
# definitions, and keyword arguments of other statements.
_NOT_ASSIGNMENTS = frozenset(
    {"def", "class", "cdef", "cpdef", "ctypedef", "lambda", "return", "print"}
)
# Keywords that start a compound statement. An assignment after one on the same line
# (``if A: x = 1``) is the whole body, so the next line cannot be its docstring.
_COMPOUND_KEYWORDS = frozenset(
    {"if", "elif", "else", "for", "while", "with", "try", "except", "finally", "async"}
)
_OPENING = frozenset({"(", "[", "{"})
_CLOSING = frozenset({")", "]", "}"})


@dataclass(frozen=True)
class AssignmentText:
    """The right-hand side and following docstring of one assignment statement.

    ``end_line`` is the statement's last line, where a trailing ``#:`` comment
    documents a statement that spans several lines.
    """

    value: str | None
    docstring: str | None
    docstring_line: int | None
    end_line: int


@dataclass(frozen=True)
class AssignmentTexts:
    """Assignment texts of one source file, by the statement's first line."""

    _by_line: dict[int, AssignmentText] = field(default_factory=dict)

    def for_statement(self, line: int) -> AssignmentText | None:
        """Return the text of the assignment that starts on ``line``."""
        return self._by_line.get(line)


@dataclass(frozen=True)
class _LogicalLine:
    """The code tokens of one logical line and the row of its ``NEWLINE``."""

    tokens: tuple[tokenize.TokenInfo, ...]
    newline_row: int


def read_source_tokens(
    source_path: Path, purpose: str
) -> tuple[str, list[tokenize.TokenInfo]] | None:
    """Return the text and tokens of ``source_path``, or None (logged) when unreadable.

    ``purpose`` names what the tokens are read for, in the debug messages.
    """
    try:
        with tokenize.open(source_path) as stream:
            text = stream.read()
    except (OSError, UnicodeError, SyntaxError) as error:
        logger.debug("No %s for %s: %s", purpose, source_path, error)
        return None
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError) as error:
        logger.debug("Cannot tokenize %s for %s: %s", source_path, purpose, error)
        return None
    return text, tokens


def read_assignment_texts(source_path: Path) -> AssignmentTexts:
    """Return the assignment texts of ``source_path``; never raise for bad input."""
    source = read_source_tokens(source_path, "assignment texts")
    if source is None:
        return AssignmentTexts()
    text, tokens = source

    lines = text.splitlines()
    logical_lines = _logical_lines(tokens)
    by_line: dict[int, AssignmentText] = {}
    for index, logical_line in enumerate(logical_lines):
        following = logical_lines[index + 1] if index + 1 < len(logical_lines) else None
        found = _assignment_text(logical_line, following, lines)
        if found is not None:
            by_line[logical_line.tokens[0].start[0]] = found
    logger.debug("Read %d assignment text(s) from %s", len(by_line), source_path)
    return AssignmentTexts(by_line)


def _logical_lines(tokens: list[tokenize.TokenInfo]) -> list[_LogicalLine]:
    """Split tokens into logical lines of code tokens, dropping empty ones."""
    logical_lines: list[_LogicalLine] = []
    current: list[tokenize.TokenInfo] = []
    for token in tokens:
        if token.type in _LAYOUT_TOKENS or token.type == tokenize.ENDMARKER:
            continue
        if token.type == tokenize.NEWLINE:
            if current:
                logical_lines.append(_LogicalLine(tuple(current), token.start[0]))
            current = []
            continue
        current.append(token)
    if current:
        logical_lines.append(_LogicalLine(tuple(current), current[-1].end[0]))
    return logical_lines


def _assignment_text(
    logical_line: _LogicalLine, following: _LogicalLine | None, lines: list[str]
) -> AssignmentText | None:
    """Return the value and docstring of an assignment line; None for other lines."""
    tokens = logical_line.tokens
    if any(_is_op(token, ";") for token in tokens):
        return None
    if tokens[0].type == tokenize.NAME and tokens[0].string in _NOT_ASSIGNMENTS:
        return None
    equals = _top_level_equals(tokens)
    if not equals:
        return None

    starts = [0, *(index + 1 for index in equals)]
    targets = [tokens[start:end] for start, end in zip(starts, equals)]
    value_tokens = tokens[equals[-1] + 1 :]
    value = None
    if value_tokens and not any(_is_unpacking(target) for target in targets):
        value = _spell(value_tokens, lines)
    docstring, docstring_line = _docstring_after(logical_line, following)
    return AssignmentText(value, docstring, docstring_line, logical_line.newline_row)


def _is_op(token: tokenize.TokenInfo, string: str) -> bool:
    return token.type == tokenize.OP and token.string == string


def _top_level_equals(tokens: tuple[tokenize.TokenInfo, ...]) -> list[int]:
    """Return the indexes of ``=`` tokens outside brackets and before any ``lambda``.

    A ``lambda`` can only be part of the value, and the ``=`` of its default parameters
    is not an assignment.
    """
    depth = 0
    found: list[int] = []
    for index, token in enumerate(tokens):
        if depth == 0 and token.type == tokenize.NAME and token.string == "lambda":
            logger.debug(
                "Line %d: a lambda is part of the value; later '=' tokens are its defaults",
                token.start[0],
            )
            break
        if token.type != tokenize.OP:
            continue
        if token.string in _OPENING:
            depth += 1
        elif token.string in _CLOSING:
            depth -= 1
        elif token.string == "=" and depth == 0:
            found.append(index)
    return found


def _is_unpacking(target: tuple[tokenize.TokenInfo, ...]) -> bool:
    """Return whether a target binds several names: ``a, b``, ``[a, b]``, ``*a, b``."""
    if not target:
        return True
    if _is_op(target[0], "*") or _is_op(target[0], "["):
        return True
    depth = 0
    for token in target:
        if token.type != tokenize.OP:
            continue
        if token.string in _OPENING:
            depth += 1
        elif token.string in _CLOSING:
            depth -= 1
        elif token.string == "," and depth == 0:
            return True
    return False


def spell_tokens(tokens: tuple[tokenize.TokenInfo, ...], lines: list[str]) -> str:
    """Return the source text of a non-empty token run, folded into one line."""
    return _spell(tokens, lines)


def _spell(tokens: tuple[tokenize.TokenInfo, ...], lines: list[str]) -> str:
    """Return the source text of ``tokens`` with line breaks folded into one line."""
    parts = [tokens[0].string]
    for previous, token in zip(tokens, tokens[1:]):
        if previous.end[0] == token.start[0]:
            parts.append(lines[token.start[0] - 1][previous.end[1] : token.start[1]])
        elif not (previous.string in _OPENING or token.string in _CLOSING | {","}):
            parts.append(" ")
        parts.append(token.string)
    return "".join(parts)


def _docstring_after(
    logical_line: _LogicalLine, following: _LogicalLine | None
) -> tuple[str | None, int | None]:
    """Return the string-literal statement directly after an assignment, and its line.

    The string must be the next statement of the same block: on the next line and at the
    assignment's column, and not after a one-line compound statement.
    """
    if following is None:
        return None, None
    first = following.tokens[0]
    if first.start[0] != logical_line.newline_row + 1:
        return None, None
    statement = logical_line.tokens[0]
    if first.start[1] != statement.start[1] or statement.string in _COMPOUND_KEYWORDS:
        logger.debug(
            "Line %d: the string is not in the block of the assignment on line %d",
            first.start[0],
            statement.start[0],
        )
        return None, None
    if not all(_is_text_literal(token) for token in following.tokens):
        return None, None
    try:
        value = ast.literal_eval(" ".join(token.string for token in following.tokens))
    except (ValueError, SyntaxError) as error:
        logger.debug("Ignoring a docstring candidate at line %d: %s", first.start[0], error)
        return None, None
    if not isinstance(value, str) or not value.strip():
        return None, None
    return value.strip(), first.start[0]


def _is_text_literal(token: tokenize.TokenInfo) -> bool:
    """Return whether ``token`` is a plain or raw string literal (not bytes, not f)."""
    if token.type != tokenize.STRING:
        return False
    body = token.string.lstrip("rRuU")
    return bool(body) and body[0] in "'\""
