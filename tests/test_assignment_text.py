"""Tests for reading assignment values and docstrings from Cython source text."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from cython_sphinx_plugin.cython_core.assignment_text import (
    AssignmentTexts,
    read_assignment_texts,
)


def _texts(tmp_path: Path, source: str) -> AssignmentTexts:
    """Write ``source`` to a ``.pyx`` file and read its assignment texts."""
    path = tmp_path / "m.pyx"
    path.write_text(source, encoding="utf-8")
    return read_assignment_texts(path)


def _value(tmp_path: Path, source: str, line: int = 1) -> str | None:
    text = _texts(tmp_path, source).for_statement(line)
    assert text is not None, source
    return text.value


def test_simple_value(tmp_path: Path) -> None:
    text = _texts(tmp_path, "X = 1\n").for_statement(1)

    assert text is not None
    assert text.value == "1"
    assert text.docstring is None
    assert text.docstring_line is None


def test_annotated_value(tmp_path: Path) -> None:
    assert _value(tmp_path, "Y: int = 2\n") == "2"


def test_value_keeps_source_spelling(tmp_path: Path) -> None:
    texts = _texts(tmp_path, "S = 'a' \"b\"\nH = 0x10\nT = (1, 2)\n")

    assert [texts.for_statement(line).value for line in (1, 2, 3)] == [
        "'a' \"b\"",
        "0x10",
        "(1, 2)",
    ]


def test_cascaded_targets_share_the_value(tmp_path: Path) -> None:
    assert _value(tmp_path, "a = b = 3\n") == "3"


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("F = lambda x=1: x\n", "lambda x=1: x"),
        ("G = lambda *, k=2: k\n", "lambda *, k=2: k"),
        ("H = I = lambda a, b=(1, 2), *c, d=3: a\n", "lambda a, b=(1, 2), *c, d=3: a"),
        ("J = 1 if K else 2\n", "1 if K else 2"),
        ("KEY = sorted(items, key=lambda i=0: i)\n", "sorted(items, key=lambda i=0: i)"),
    ],
)
def test_equals_and_commas_inside_the_value_stay_in_the_value(
    tmp_path: Path, source: str, expected: str
) -> None:
    assert _value(tmp_path, source) == expected


@pytest.mark.parametrize("source", ["c, d = 4, 5\n", "[e, f] = g\n", "*h, i = j\n"])
def test_tuple_targets_have_no_value(tmp_path: Path, source: str) -> None:
    assert _value(tmp_path, source) is None


@pytest.mark.parametrize(
    ("source", "value"),
    [
        ("M = [\n    1,\n    2,\n]\n", "[1, 2,]"),
        ("N = (1 +\n     2)\n", "(1 + 2)"),
        ("D = {\n    'a': 1,  # note\n}\n", "{'a': 1,}"),
    ],
)
def test_multiline_value_is_normalized(tmp_path: Path, source: str, value: str) -> None:
    assert _value(tmp_path, source) == value


def test_end_line_is_the_last_line_of_the_statement(tmp_path: Path) -> None:
    texts = _texts(tmp_path, "M = [\n    1,\n]  #: M\nX = 1\n")

    assert texts.for_statement(1).end_line == 3
    assert texts.for_statement(4).end_line == 4


def test_backslash_continuation(tmp_path: Path) -> None:
    assert _value(tmp_path, "V = 1 + \\\n    2\n") == "1 + 2"


def test_docstring_after_assignment(tmp_path: Path) -> None:
    text = _texts(tmp_path, 'X = 1\n"""X doc."""\n').for_statement(1)

    assert text is not None
    assert text.docstring == "X doc."
    assert text.docstring_line == 2


@pytest.mark.parametrize(
    ("source", "docstring"),
    [
        ("X = 1\n\"  a\" 'b  '\n", "ab"),
        ('X = 1\n"""\n    Text.\n"""\n', "Text."),
    ],
)
def test_docstring_concatenation_and_strip(
    tmp_path: Path, source: str, docstring: str
) -> None:
    text = _texts(tmp_path, source).for_statement(1)

    assert text is not None
    assert text.docstring == docstring


def test_indented_docstring_in_class(tmp_path: Path) -> None:
    text = _texts(tmp_path, 'class P:\n    k = 7\n    """k doc"""\n').for_statement(2)

    assert text is not None
    assert text.value == "7"
    assert text.docstring == "k doc"


@pytest.mark.parametrize(
    ("source", "line"),
    [
        ('class A:\n    x = 1\n"""Module string."""\n', 2),
        ('if A:\n    x = 1\n"""Module string."""\n', 2),
        ('class A:\n    class B:\n        x = 1\n    """A string."""\n', 3),
        ('if A: x = 1\n"""Module string."""\n', 1),
    ],
)
def test_docstring_outside_the_assignments_block_is_not_its_docstring(
    tmp_path: Path, source: str, line: int
) -> None:
    text = _texts(tmp_path, source).for_statement(line)

    assert text is not None
    assert text.value == "1"
    assert text.docstring is None


@pytest.mark.parametrize(
    "source",
    [
        'X = 1\n\n"""doc"""\n',
        'X = 1\n# note\n"""doc"""\n',
        'X = 1\nY = 2\n"""doc"""\n',
    ],
)
def test_docstring_must_follow_directly(tmp_path: Path, source: str) -> None:
    text = _texts(tmp_path, source).for_statement(1)

    assert text is not None
    assert text.docstring is None


@pytest.mark.parametrize(
    "source",
    [
        'X = 1\nprint("x")\n',
        'X = 1\nb"bytes"\n',
        'X = 1\nf"{X}"\n',
        'X = 1\n"a" + "b"\n',
    ],
)
def test_non_string_and_special_strings_are_not_docstrings(
    tmp_path: Path, source: str
) -> None:
    text = _texts(tmp_path, source).for_statement(1)

    assert text is not None
    assert text.docstring is None


def test_semicolon_statements_have_no_text(tmp_path: Path) -> None:
    assert _texts(tmp_path, 'X = 1; Y = 2\n"""doc"""\n').for_statement(1) is None


@pytest.mark.parametrize(
    "source",
    ["def f():\n    pass\n", "x == 1\n", "f(a=1)\n", "lambda: 0\n", "x += 1\n"],
)
def test_non_assignments_are_absent(tmp_path: Path, source: str) -> None:
    assert _texts(tmp_path, source).for_statement(1) is None


def test_cython_syntax_is_tolerated(tmp_path: Path) -> None:
    texts = _texts(tmp_path, "cdef int counter = 3\nX = 1\n")

    assert texts.for_statement(1) is None
    assert texts.for_statement(2).value == "1"


def test_untokenizable_file_returns_nothing(tmp_path: Path) -> None:
    assert _texts(tmp_path, 'X = """unterminated\n').for_statement(1) is None
    assert read_assignment_texts(tmp_path / "missing.pyx").for_statement(1) is None


def test_reader_logs(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(
        logging.DEBUG, logger="cython_sphinx_plugin.cython_core.assignment_text"
    )

    _texts(tmp_path, "X = 1\nY = 2\n")

    assert any("2 assignment" in record.getMessage() for record in caplog.records)
