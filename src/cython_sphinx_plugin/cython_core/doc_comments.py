"""Read autodoc-style ``#:`` doc comments from Cython source files."""

from __future__ import annotations

import io
import logging
import re
import tokenize
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

_MARKER = "#:"
# Code without comments or strings, then a trailing ``#:``; only the line fallback
# uses it, so a line with a string or another comment is never matched.
_TRAILING_DOC_COMMENT = re.compile(
    r"^(?P<code>[^#'\"]*[^\s#'\"][^#'\"]*?)\s+#:(?P<text>.*)$"
)
_TRIPLE_QUOTES = ('"""', "'''")
_LAYOUT_TOKENS = frozenset(
    {
        tokenize.NL,
        tokenize.NEWLINE,
        tokenize.INDENT,
        tokenize.DEDENT,
        tokenize.ENCODING,
        tokenize.ENDMARKER,
        tokenize.COMMENT,
    }
)


@dataclass(frozen=True)
class DocComment:
    """The text of one ``#:`` doc comment and its first 1-based source line."""

    text: str
    line: int


@dataclass(frozen=True)
class DocComments:
    """Doc comments of one file, keyed by the 1-based line they document."""

    by_line: tuple[tuple[int, DocComment], ...] = ()
    _index: dict[int, DocComment] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_index", dict(self.by_line))

    def for_line(self, line: int) -> DocComment | None:
        """Return the doc comment that documents ``line``, if there is one."""
        return self._index.get(line)


@dataclass(frozen=True)
class _ScannedComments:
    """The ``#:`` comments of a file, split into line-only and trailing ones."""

    line_only: dict[int, str]
    trailing: dict[int, str]


def read_doc_comments(source_path: Path) -> DocComments:
    """Return the ``#:`` doc comments of ``source_path``; never raise for bad input."""
    try:
        with tokenize.open(source_path) as stream:
            text = stream.read()
    except (OSError, UnicodeError, SyntaxError) as error:
        logger.debug("No doc comments read from %s: %s", source_path, error)
        return DocComments()

    lines = text.splitlines()
    try:
        scanned = _scan_tokens(text)
    except (tokenize.TokenError, IndentationError, SyntaxError) as error:
        logger.debug(
            "Tokenizing %s failed (%s); scanning lines for doc comments",
            source_path,
            error,
        )
        scanned = _scan_lines(lines)

    by_line = _documented_lines(lines, scanned)
    logger.debug("Read %d doc comment(s) from %s", len(by_line), source_path)
    return DocComments(by_line)


def _scan_tokens(text: str) -> _ScannedComments:
    """Find ``#:`` comments with the Python tokenizer, so strings are never mistaken."""
    line_only: dict[int, str] = {}
    trailing: dict[int, str] = {}
    code_rows: set[int] = set()
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type not in _LAYOUT_TOKENS:
            code_rows.update(range(token.start[0], token.end[0] + 1))
            continue
        if token.type != tokenize.COMMENT or not token.string.startswith(_MARKER):
            continue
        row = token.start[0]
        target = trailing if row in code_rows else line_only
        target[row] = _comment_text(token.string)
    return _ScannedComments(line_only, trailing)


def _scan_lines(lines: list[str]) -> _ScannedComments:
    """Find ``#:`` comments line by line when the tokenizer rejects the file."""
    line_only: dict[int, str] = {}
    trailing: dict[int, str] = {}
    open_quote: str | None = None
    for row, line in enumerate(lines, start=1):
        starting_quote = open_quote
        open_quote = _open_triple_quote(line, open_quote)
        if starting_quote is not None:
            logger.debug("Line %d is inside a triple-quoted string; no doc comment", row)
            continue
        stripped = line.lstrip()
        if stripped.startswith(_MARKER):
            line_only[row] = _comment_text(stripped)
            continue
        match = _TRAILING_DOC_COMMENT.match(line)
        if match is not None:
            trailing[row] = _comment_text(_MARKER + match.group("text"))
    return _ScannedComments(line_only, trailing)


def _open_triple_quote(line: str, open_quote: str | None) -> str | None:
    """Return the triple quote still open after ``line``, given the one open before."""
    position = 0
    while True:
        if open_quote is not None:
            end = line.find(open_quote, position)
            if end < 0:
                return open_quote
            position, open_quote = end + 3, None
            continue
        starts = [
            (index, quote)
            for quote in _TRIPLE_QUOTES
            if (index := line.find(quote, position)) >= 0
        ]
        if not starts:
            return None
        index, open_quote = min(starts)
        position = index + 3


def _documented_lines(
    lines: list[str],
    scanned: _ScannedComments,
) -> tuple[tuple[int, DocComment], ...]:
    """Map each documented code line to its trailing comment or leading block."""
    documented = {
        row: DocComment(text, row) for row, text in scanned.trailing.items()
    }
    for row, line in enumerate(lines, start=1):
        if row in documented or not line.strip() or line.lstrip().startswith("#"):
            continue
        block = _leading_block(row, scanned.line_only)
        if block:
            first_line = row - len(block)
            documented[row] = DocComment("\n".join(block), first_line)
    return tuple(sorted(documented.items()))


def _leading_block(row: int, line_only: dict[int, str]) -> list[str]:
    """Return the contiguous ``#:`` lines directly above ``row``, top first."""
    block: list[str] = []
    above = row - 1
    while above in line_only:
        block.append(line_only[above])
        above -= 1
    block.reverse()
    return block


def _comment_text(comment: str) -> str:
    """Drop the ``#:`` marker and one following space, then trailing whitespace."""
    text = comment[len(_MARKER) :]
    if text.startswith(" "):
        text = text[1:]
    return text.rstrip()
