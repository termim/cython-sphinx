"""Read PEP 484 function type comments (``# type: (int) -> str``) from source text."""

from __future__ import annotations

import ast
import io
import logging
import re
import tokenize
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

_TYPE_COMMENT = re.compile(r"^#\s*type:\s*(.+)$")
_OPENING = frozenset({"(", "[", "{"})
_CLOSING = frozenset({")", "]", "}"})
_SKIPPED = frozenset({tokenize.NL, tokenize.INDENT, tokenize.DEDENT})


@dataclass(frozen=True)
class TypeComment:
    """The argument types (None for ``(...)``) and return type of one function."""

    argument_types: tuple[str, ...] | None
    return_type: str


@dataclass(frozen=True)
class TypeComments:
    """Function type comments of one source file, by ``def`` line and name."""

    _by_function: tuple[tuple[int, str, TypeComment], ...] = ()

    def for_function(self, name: str, line: int) -> TypeComment | None:
        """Return the comment of the first ``def name`` on or after ``line``."""
        for def_line, def_name, comment in self._by_function:
            if def_name == name and def_line >= line:
                return comment
        return None


def read_type_comments(source_path: Path) -> TypeComments:
    """Return the function type comments of ``source_path``; never raise for bad input."""
    try:
        with tokenize.open(source_path) as stream:
            text = stream.read()
    except (OSError, UnicodeError, SyntaxError) as error:
        logger.debug("No type comments for %s: %s", source_path, error)
        return TypeComments()
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError) as error:
        logger.debug("Cannot tokenize %s for type comments: %s", source_path, error)
        return TypeComments()

    found: list[tuple[int, str, TypeComment]] = []
    for index, token in enumerate(tokens[:-1]):
        name_token = tokens[index + 1]
        if not (
            token.type == tokenize.NAME
            and token.string == "def"
            and name_token.type == tokenize.NAME
        ):
            continue
        comment_text = _comment_after_header(tokens, index + 2)
        if comment_text is None:
            continue
        comment = _parse(comment_text, token.start[0])
        if comment is not None:
            found.append((token.start[0], name_token.string, comment))
    logger.debug("Read %d function type comment(s) from %s", len(found), source_path)
    return TypeComments(tuple(found))


def _comment_after_header(tokens: list[tokenize.TokenInfo], start: int) -> str | None:
    """Return the type comment after the ``:`` that ends a ``def`` header, or None.

    The comment is on the header's last line, after the colon, or alone on the next
    line, as PEP 484 places function type comments.
    """
    depth = 0
    for index in range(start, len(tokens)):
        token = tokens[index]
        if token.type != tokenize.OP:
            continue
        if token.string in _OPENING:
            depth += 1
        elif token.string in _CLOSING:
            depth -= 1
        elif token.string == ":" and depth == 0:
            return _type_comment_text(tokens, index)
    return None


def _type_comment_text(tokens: list[tokenize.TokenInfo], colon: int) -> str | None:
    following = tokens[colon + 1] if colon + 1 < len(tokens) else None
    if following is None:
        return None
    if following.type == tokenize.COMMENT and following.start[0] == tokens[colon].start[0]:
        return _match(following.string)
    if following.type != tokenize.NEWLINE:
        return None
    for token in tokens[colon + 2 :]:
        if token.type in _SKIPPED:
            continue
        if token.type == tokenize.COMMENT and token.start[0] == following.start[0] + 1:
            return _match(token.string)
        return None
    return None


def _match(comment: str) -> str | None:
    match = _TYPE_COMMENT.match(comment.strip())
    return match.group(1).strip() if match else None


def _parse(text: str, line: int) -> TypeComment | None:
    """Parse ``(types) -> type``; None (with a debug log) when it is not one."""
    try:
        function_type = ast.parse(text, mode="func_type")
    except (SyntaxError, ValueError) as error:
        logger.debug("Ignoring type comment %r at line %d: %s", text, line, error)
        return None
    argument_types = tuple(ast.unparse(argument) for argument in function_type.argtypes)
    if argument_types == ("...",):
        argument_types = None
    return TypeComment(argument_types, ast.unparse(function_type.returns))
