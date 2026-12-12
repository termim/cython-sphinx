"""Find the source block (decorators, header, body) of a declaration's line."""

from __future__ import annotations

import logging
import tokenize
from dataclasses import dataclass
from pathlib import Path

from cython_sphinx_plugin.cython_core.assignment_text import read_source_tokens

logger = logging.getLogger(__name__)

# Tokens that never start or end a logical line's significant content.
_SKIPPED = frozenset(
    {
        tokenize.NL,
        tokenize.COMMENT,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.ENCODING,
        tokenize.ENDMARKER,
    }
)


@dataclass(frozen=True)
class _LogicalLine:
    """One logical line: its physical lines, block depth, and shape."""

    first: int
    last: int
    depth: int
    opens_block: bool
    is_decorator: bool


@dataclass(frozen=True)
class SourceBlocks:
    """The logical lines of one source file, to find declaration blocks."""

    _lines: tuple[_LogicalLine, ...] = ()

    def span(self, line: int) -> tuple[int, int]:
        """Return the first and last line of the block that starts on ``line``.

        The block takes in the decorators above it and, for a compound statement
        such as a ``def`` or ``cdef struct``, its indented body. A line that does not
        start a logical line gives ``(line, line)``.
        """
        index = next(
            (i for i, logical in enumerate(self._lines) if logical.first == line), None
        )
        if index is None:
            return line, line
        header = self._lines[index]
        return self._start(index, header), self._end(index, header)

    def _start(self, index: int, header: _LogicalLine) -> int:
        start = header.first
        for logical in reversed(self._lines[:index]):
            if not (logical.is_decorator and logical.depth == header.depth):
                break
            start = logical.first
        return start

    def _end(self, index: int, header: _LogicalLine) -> int:
        end = header.last
        if not header.opens_block:
            return end
        for logical in self._lines[index + 1 :]:
            if logical.depth <= header.depth:
                break
            end = logical.last
        return end


def read_source_blocks(source_path: Path) -> SourceBlocks:
    """Return the logical lines of ``source_path``; never raise for bad input."""
    source = read_source_tokens(source_path, "source blocks")
    if source is None:
        return SourceBlocks()
    _, tokens = source

    lines: list[_LogicalLine] = []
    depth = 0
    current: list[tuple[tokenize.TokenInfo, int]] = []
    for token in tokens:
        if token.type == tokenize.INDENT:
            depth += 1
        elif token.type == tokenize.DEDENT:
            depth -= 1
        if token.type == tokenize.NEWLINE:
            if current:
                lines.append(_logical_line(current, token.start[0]))
            current = []
        elif token.type not in _SKIPPED:
            current.append((token, depth))
    logger.debug("Read %d logical line(s) from %s", len(lines), source_path)
    return SourceBlocks(tuple(lines))


def _logical_line(tokens: list[tuple[tokenize.TokenInfo, int]], last: int) -> _LogicalLine:
    first, depth = tokens[0]
    final = tokens[-1][0]
    return _LogicalLine(
        first=first.start[0],
        last=last,
        depth=depth,
        opens_block=final.type == tokenize.OP and final.string == ":",
        is_decorator=first.type == tokenize.OP and first.string == "@",
    )
