"""Tests for reading function headers as written in Cython and Python sources."""

from __future__ import annotations

import textwrap
from pathlib import Path

from cython_sphinx_plugin.cython_core.function_headers import (
    FunctionHeader,
    FunctionHeaders,
    read_function_headers,
)


def _headers(tmp_path: Path, text: str, name: str = "mod.pyx") -> FunctionHeaders:
    path = tmp_path / name
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return read_function_headers(path)


def _header(headers: FunctionHeaders, name: str, line: int) -> FunctionHeader:
    header = headers.for_function(name, line)
    assert header is not None
    return header


def test_python_def_defaults_as_written(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path, "def f(a=None, b=1 << 3, c=(1, 2), h=dict()):\n    pass\n"
    )

    header = _header(headers, "f", 1)

    assert header.kind == "def"
    assert [p.name for p in header.parameters] == ["a", "b", "c", "h"]
    assert [p.default for p in header.parameters] == ["None", "1 << 3", "(1, 2)", "dict()"]
    assert all(p.declarator is None for p in header.parameters)


def test_annotations_and_return(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path,
        'def f(x: int = 3, *args: str, y: "List[int]", **kw) -> Dict[str, int]:\n'
        "    pass\n",
    )

    header = _header(headers, "f", 1)
    x, args, y, kw = header.parameters

    assert (x.name, x.annotation, x.default) == ("x", "int", "3")
    assert (args.name, args.star, args.annotation) == ("args", "*", "str")
    assert (y.name, y.annotation, y.default) == ("y", '"List[int]"', None)
    assert (kw.name, kw.star, kw.annotation) == ("kw", "**", None)
    assert header.return_annotation == "Dict[str, int]"
    assert header.tail is None


def test_markers_are_not_parameters(tmp_path: Path) -> None:
    headers = _headers(tmp_path, "def f(a, /, b, *, c):\n    pass\n")

    assert [p.name for p in _header(headers, "f", 1).parameters] == ["a", "b", "c"]


def test_lambda_default_keeps_its_commas_and_colon(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path, "def f(key=lambda a, b: a, other: int = 1):\n    pass\n"
    )

    key, other = _header(headers, "f", 1).parameters

    assert (key.name, key.default, key.annotation) == ("key", "lambda a, b: a", None)
    assert (other.name, other.annotation, other.default) == ("other", "int", "1")


def test_c_typed_def_parameters(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path, "def f(int x=1, Point p not None, list xs):\n    pass\n"
    )

    x, p, xs = _header(headers, "f", 1).parameters

    assert (x.name, x.declarator, x.type_text, x.default) == ("x", "int x", "int", "1")
    assert (p.name, p.declarator, p.type_text) == ("p", "Point p", "Point")
    assert (xs.name, xs.declarator, xs.type_text) == ("xs", "list xs", "list")


def test_cpdef_header(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path,
        "cpdef bulk_copy(self, table_name, elements, column_ids=None, batch_size=1000):\n"
        "    pass\n",
    )

    header = _header(headers, "bulk_copy", 1)

    assert header.kind == "cpdef"
    assert header.head == "bulk_copy"
    assert header.return_text is None
    assert [p.name for p in header.parameters] == [
        "self",
        "table_name",
        "elements",
        "column_ids",
        "batch_size",
    ]
    assert header.parameters[0].declarator is None
    assert [p.default for p in header.parameters[3:]] == ["None", "1000"]


def test_cdef_header_with_except_and_nogil(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path, "cdef int *f(int a, int *p, int b=*) except? -1 nogil:\n    pass\n"
    )

    header = _header(headers, "f", 1)
    a, p, b = header.parameters

    assert header.kind == "cdef"
    assert header.head == "int *f"
    assert header.return_text == "int *"
    assert (a.name, a.declarator, a.type_text) == ("a", "int a", "int")
    assert (p.name, p.declarator, p.type_text) == ("p", "int *p", "int *")
    assert (b.name, b.default) == ("b", "*")
    assert header.tail == "except? -1 nogil"
    assert header.varargs is False


def test_storage_keywords_are_not_the_return_type(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path, "cdef inline public api double g(double x) noexcept:\n    return x\n"
    )

    header = _header(headers, "g", 1)

    assert header.head == "double g"
    assert header.return_text == "double"
    assert header.tail == "noexcept"


def test_extern_declarations(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path,
        'cdef extern from "x.h":\n'
        "    int g(const char *s, ...) except +\n"
        "    void h(int, char *)\n",
        name="mod.pxd",
    )

    g = _header(headers, "g", 2)
    h = _header(headers, "h", 3)

    assert g.kind == "c"
    assert [(p.name, p.declarator) for p in g.parameters] == [("s", "const char *s")]
    assert g.parameters[0].type_text == "const char *"
    assert g.varargs is True
    assert g.tail == "except +"
    assert [(p.name, p.declarator, p.type_text) for p in h.parameters] == [
        ("", "int", "int"),
        ("", "char *", "char *"),
    ]
    assert h.return_text == "void"


def test_function_pointer_parameter(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path, "cdef int h(int (*cb)(int) noexcept) noexcept\n", name="mod.pxd"
    )

    header = _header(headers, "h", 1)
    (cb,) = header.parameters

    assert cb.name == "cb"
    assert cb.declarator == "int (*cb)(int) noexcept"
    assert cb.type_text == "int (*)(int) noexcept"
    assert header.tail == "noexcept"


def test_multiline_header_with_comments(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path,
        """\
        cpdef int g(int a,  # the first
                    # a comment line
                    double b=1.5,
                    object c=None,
                    ):
            return a
        """,
    )

    header = _header(headers, "g", 1)

    assert [(p.name, p.declarator, p.default) for p in header.parameters] == [
        ("a", "int a", None),
        ("b", "double b", "1.5"),
        ("c", "object c", "None"),
    ]
    assert header.tail is None


def test_decorated_def_found_from_decorator_line(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path,
        "@staticmethod\n@cython.boundscheck(False)\ndef f(a):\n    pass\n",
    )

    header = _header(headers, "f", 1)

    assert header.line == 3


def test_lookup_does_not_skip_to_a_later_function(tmp_path: Path) -> None:
    headers = _headers(tmp_path, "def g(a):\n    pass\ndef f(b):\n    pass\n")

    assert headers.for_function("f", 1) is None
    assert _header(headers, "f", 3).parameters[0].name == "b"


def test_async_def(tmp_path: Path) -> None:
    headers = _headers(tmp_path, "async def f(a):\n    pass\n")

    header = _header(headers, "f", 1)

    assert header.kind == "async def"
    assert [p.name for p in header.parameters] == ["a"]


def test_tokenize_error_gives_empty_headers(tmp_path: Path) -> None:
    headers = _headers(tmp_path, "def f(a:\n")

    assert headers.for_function("f", 1) is None


def test_missing_file_gives_empty_headers(tmp_path: Path) -> None:
    headers = read_function_headers(tmp_path / "missing.pyx")

    assert headers.for_function("f", 1) is None


def test_class_and_ctypedef_lines_are_not_headers(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path,
        "cdef class K:\n    cdef int m(self, int a)\nctypedef int (*fp)(int)\n",
        name="mod.pxd",
    )

    method = _header(headers, "m", 2)

    assert [(p.name, p.declarator) for p in method.parameters] == [
        ("self", None),
        ("a", "int a"),
    ]
    assert headers.for_function("fp", 3) is None
    assert headers.for_function("K", 1) is None


def test_assignment_calls_are_not_headers(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path, "x = f(1)\nprint(x)\nobj.method(x)\nreturn g(x)\ndef f(a):\n    pass\n"
    )

    assert [(header.name, header.line) for header in headers.headers] == [("f", 5)]


def test_docstring_line_follows_the_header(tmp_path: Path) -> None:
    headers = _headers(
        tmp_path,
        """\
        def one(a):
            \"\"\"One.\"\"\"

        def wrapped(a,
                    b):
            \"\"\"Wrapped.\"\"\"

        cpdef spread(self,
                     a,
                     b=1):
            # a comment before the docstring
            \"\"\"Spread.\"\"\"

        def annotated(a) -> "Result":
            '''Annotated.'''

        def bare(a):
            return a

        cdef int declared(int x)

        @deco
        def decorated(a):
            \"\"\"Decorated.\"\"\"
        """,
    )

    expected = {
        ("one", 1): 2,
        ("wrapped", 4): 6,
        ("spread", 8): 12,
        ("annotated", 14): 15,
        ("bare", 17): None,
        ("declared", 20): None,
        ("decorated", 22): 24,
    }
    found = {
        (name, line): _header(headers, name, line).docstring_line
        for name, line in expected
    }
    assert found == expected
