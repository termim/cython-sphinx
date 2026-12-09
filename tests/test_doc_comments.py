"""Tests for the autodoc-style ``#:`` doc comment reader."""

from __future__ import annotations

from pathlib import Path

from cython_sphinx_plugin.cython_core.doc_comments import DocComments, read_doc_comments


def _read(tmp_path: Path, source: str) -> DocComments:
    """Write ``source`` to a ``.pxd`` file and read its doc comments."""
    path = tmp_path / "sample.pxd"
    path.write_text(source, encoding="utf-8")
    return read_doc_comments(path)


def test_leading_block_documents_the_next_line(tmp_path: Path) -> None:
    comments = _read(tmp_path, "#: First.\n#: Second.\ncdef int x\n")

    comment = comments.for_line(3)

    assert comment is not None
    assert comment.text == "First.\nSecond."
    assert comment.line == 1


def test_trailing_comment_wins_over_a_leading_block(tmp_path: Path) -> None:
    comments = _read(tmp_path, "#: Above.\ncdef int x  #: Beside.\n")

    comment = comments.for_line(2)

    assert comment is not None
    assert comment.text == "Beside."
    assert comment.line == 2


def test_blank_line_breaks_the_block(tmp_path: Path) -> None:
    comments = _read(tmp_path, "#: Above.\n\ncdef int x\n")

    assert comments.for_line(3) is None


def test_plain_comment_breaks_the_block(tmp_path: Path) -> None:
    comments = _read(tmp_path, "#: Above.\n# plain\ncdef int x\n")

    assert comments.for_line(3) is None


def test_indented_block_documents_a_struct_field(tmp_path: Path) -> None:
    comments = _read(tmp_path, "cdef struct S:\n    #: The x.\n    double x\n")

    comment = comments.for_line(3)

    assert comment is not None
    assert comment.text == "The x."
    assert comment.line == 2


def test_one_space_after_the_marker_is_removed(tmp_path: Path) -> None:
    comments = _read(tmp_path, "#:  two spaces\ncdef int x\n#:\ncdef int y\n")

    assert comments.for_line(2).text == " two spaces"
    assert comments.for_line(4).text == ""


def test_hash_colon_inside_a_string_is_not_a_comment(tmp_path: Path) -> None:
    comments = _read(tmp_path, 'cdef char* s = "#: no"\n')

    assert comments.for_line(1) is None


def test_untokenizable_source_falls_back_to_line_scanning(tmp_path: Path) -> None:
    comments = _read(tmp_path, '#: Count.\ncdef int counter\nx = """unterminated\n')

    comment = comments.for_line(2)

    assert comment is not None
    assert comment.text == "Count."
    assert comment.line == 1


def test_line_fallback_ignores_markers_in_comments_and_strings(tmp_path: Path) -> None:
    source = (
        "cdef int x  # note #: not doc\n"
        "cdef char* s = 'a #: b'\n"
        'doc = """\n'
        "#: inside a string\n"
        '"""\n'
        "cdef int y\n"
        'x = """unterminated\n'
    )
    comments = _read(tmp_path, source)

    assert comments.for_line(1) is None
    assert comments.for_line(2) is None
    assert comments.for_line(5) is None
    assert comments.for_line(6) is None


def test_unreadable_file_has_no_comments(tmp_path: Path) -> None:
    comments = read_doc_comments(tmp_path / "missing.pxd")

    assert comments == DocComments()
    assert comments.for_line(1) is None
