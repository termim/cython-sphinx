"""Source blocks: the lines of each declaration in its source file."""

from __future__ import annotations

from pathlib import Path

BLK_PYX = '''"""Doc."""
import functools

cdef struct Pair:
    int a
    int b

#: A constant.
cdef int LIMIT = 3

@functools.cache
def deco(x,
         y=1):
    """Deco."""
    return x

cdef class Box:
    """Box."""
    cdef public int size  #: Size.

    @property
    def area(self):
        return 1

    cpdef int grow(self, int n) except -1:
        return n

class Plain:
    """Plain."""
    X = (1,
         2)

    def __init__(self):
        self.y = 3  #: Y.
'''


def _blocks(tmp_path: Path, text: str):
    from cython_sphinx_plugin.cython_core.source_blocks import read_source_blocks

    path = tmp_path / "blk.pyx"
    path.write_text(text, encoding="utf-8")
    return read_source_blocks(path)


def test_compound_blocks_span_their_body(tmp_path: Path) -> None:
    blocks = _blocks(tmp_path, BLK_PYX)

    assert blocks.span(4) == (4, 6)
    assert blocks.span(17) == (17, 26)
    assert blocks.span(25) == (25, 26)
    assert blocks.span(28) == (28, 34)
    assert blocks.span(33) == (33, 34)


def test_decorators_start_the_block(tmp_path: Path) -> None:
    blocks = _blocks(tmp_path, BLK_PYX)

    assert blocks.span(12) == (11, 15)
    assert blocks.span(22) == (21, 23)


def test_simple_statements_span_their_logical_line(tmp_path: Path) -> None:
    blocks = _blocks(tmp_path, BLK_PYX)

    assert blocks.span(9) == (9, 9)
    assert blocks.span(19) == (19, 19)
    assert blocks.span(30) == (30, 31)
    assert blocks.span(34) == (34, 34)


def test_trailing_blank_and_comment_lines_are_not_in_the_block(tmp_path: Path) -> None:
    blocks = _blocks(tmp_path, "def f():\n    return 1\n\n# note\n\nX = 1\n")

    assert blocks.span(1) == (1, 2)


def test_one_line_compound_statement(tmp_path: Path) -> None:
    assert _blocks(tmp_path, "def f(): return 1\n").span(1) == (1, 1)


def test_unreadable_or_untokenizable_source_gives_the_line(tmp_path: Path) -> None:
    from cython_sphinx_plugin.cython_core.source_blocks import read_source_blocks

    assert read_source_blocks(tmp_path / "missing.pyx").span(5) == (5, 5)
    assert _blocks(tmp_path, "x = (1,\n").span(5) == (5, 5)


def test_line_inside_a_logical_line(tmp_path: Path) -> None:
    assert _blocks(tmp_path, BLK_PYX).span(13) == (13, 13)


def test_declarations_carry_source_spans(parse_module) -> None:
    result = parse_module({"blk.pyx": BLK_PYX}, module_name="blk")
    spans = {d.qualified_name: d.source_span for d in result.declarations}

    assert spans["blk.Pair"] == (4, 6)
    assert spans["blk.Pair.a"] == (5, 5)
    assert spans["blk.deco"] == (11, 15)
    assert spans["blk.Box"] == (17, 26)
    assert spans["blk.Box.area"] == (21, 23)
    assert spans["blk.Plain.X"] == (30, 31)
    assert spans["blk.Plain.y"] == (34, 34)


def test_pxd_declarations_use_their_own_file(parse_module) -> None:
    result = parse_module(
        {
            "p.pxd": "cdef struct S:\n    int a\n\ncdef int f(int x)\n",
            "p.pyx": 'cdef int f(int x):\n    """F."""\n    return x\n',
        },
        module_name="p",
    )
    declarations = {d.qualified_name: d for d in result.declarations}

    struct = declarations["p.S"]
    assert struct.source_path.name == "p.pxd"
    assert struct.source_span == (1, 2)
    function = declarations["p.f"]
    start, end = function.source_span
    assert start <= function.line <= end
