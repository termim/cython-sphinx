"""Signature type names: the spans that the cython domain turns into links."""

from __future__ import annotations

import re

import pytest

from cython_sphinx_plugin.sphinx.signature_types import (
    TypeNameSpan,
    signature_type_names,
    signature_value_name,
)


def _names(signature: str, object_type: str, name: str) -> list[str]:
    """Return the type names of ``signature``; ``name`` is its first whole-word match."""
    match = re.search(rf"(?<![\w.]){re.escape(name)}(?![\w.])", signature)
    assert match is not None, (signature, name)
    spans = signature_type_names(signature, object_type, match.start(), match.end())
    for span in spans:
        assert signature[span.start : span.end] == span.name, (signature, span)
    return [span.name for span in spans]


def _value(signature: str, object_type: str, name: str) -> str | None:
    """Return the linked value of ``signature``; ``name`` is its first whole-word match."""
    match = re.search(rf"(?<![\w.]){re.escape(name)}(?![\w.])", signature)
    assert match is not None, (signature, name)
    span = signature_value_name(signature, object_type, match.start(), match.end())
    if span is None:
        return None
    assert signature[span.start : span.end] == span.name, (signature, span)
    return span.name


@pytest.mark.parametrize(
    ("signature", "object_type", "name", "expected"),
    [
        (
            "cpdef double geometry.distance(Point a, Point b) except *",
            "function",
            "geometry.distance",
            ["Point", "Point"],
        ),
        (
            "cpdef double area(Box self, Pair * p, const char * name, "
            "double[:, ::1] grid, unsigned long long n) except? -1.0",
            "function",
            "area",
            ["Box", "Pair"],
        ),
        (
            "cdef int call(Box self, int (*)(int, double) except * f, Callback cb) "
            "except * nogil",
            "function",
            "call",
            ["Box", "Callback"],
        ),
        (
            "cpdef Pair make(PairAlias alias, Pair * arr, FILE * fp, list object items, "
            "Python object o, number x)",
            "function",
            "make",
            ["Pair", "PairAlias", "Pair", "FILE", "number"],
        ),
        (
            "def m(self, Box other, Pair p, list xs=[1, 2]) -> Box",
            "function",
            "m",
            ["Box", "Pair", "Box"],
        ),
        (
            "def ta.norm(v: geometry.Vector, scale: float=1.0) -> Scalar",
            "function",
            "ta.norm",
            ["geometry.Vector", "Scalar"],
        ),
        (
            "def pairs(items: list[geometry.Vector]) -> dict[str, geometry.Vector]",
            "function",
            "pairs",
            ["geometry.Vector", "geometry.Vector"],
        ),
        (
            "def f(int a, b: str='x', *args, c: Mode=Mode.FAST, **kw: Opts) -> int",
            "function",
            "f",
            ["Mode", "Opts"],
        ),
        ("def g(a, *, b=Point, key=lambda x: x)", "function", "g", []),
        (
            "def h(p: 'Point', q: Optional[Point] = None) -> Point | None",
            "function",
            "h",
            ["Optional", "Point", "Point"],
        ),
        ("cdef Pair * global_ptr", "data", "global_ptr", ["Pair"]),
        (
            "SampleCount records.Series.count",
            "field",
            "records.Series.count",
            ["SampleCount"],
        ),
        ("const char * label", "field", "label", []),
        (
            "settings.DEFAULT_TIMEOUT: float = 30.0",
            "data",
            "settings.DEFAULT_TIMEOUT",
            [],
        ),
        (
            "settings.Options.mode: Mode = Mode.FAST",
            "field",
            "settings.Options.mode",
            ["Mode"],
        ),
        (
            "property records.Series.empty: Flag",
            "property",
            "records.Series.empty",
            ["Flag"],
        ),
        ("ctypedef Pair PairAlias", "ctypedef", "PairAlias", ["Pair"]),
        ("ctypedef int (*)(int, void *) except * Callback", "ctypedef", "Callback", []),
        (
            "cdef class geometry.Point(double x=0.0, Point other=None)",
            "type",
            "geometry.Point",
            ["Point"],
        ),
        ("class settings.Options(name: Name)", "class", "settings.Options", ["Name"]),
        ("cdef struct records.Sample", "struct", "records.Sample", []),
        ("records.Unit.METRE = Base", "enumerator", "records.Unit.METRE", []),
        ("plugins.register(name: Name)", "decorator", "plugins.register", []),
        ("cdef vector[Pair] items", "data", "items", ["vector", "Pair"]),
        ("cdef std::vector[Pair] items", "data", "items", ["Pair"]),
        ("def k(geometry.Point p not None)", "function", "k", ["geometry.Point"]),
        ("def p(n: cython.int, v: Vec) -> cython.double", "function", "p", ["Vec"]),
    ],
)
def test_type_names_in_signatures(
    signature: str, object_type: str, name: str, expected: list[str]
) -> None:
    assert _names(signature, object_type, name) == expected


def test_spans_are_offsets_into_the_signature() -> None:
    assert signature_type_names("def g(a: Point) -> Point", "function", 4, 5) == (
        TypeNameSpan(9, 14, "Point"),
        TypeNameSpan(19, 24, "Point"),
    )


def test_a_name_inside_the_type_text_is_not_mistaken_for_the_name() -> None:
    spans = signature_type_names("cpdef Point Point(Point p)", "function", 12, 17)
    assert [(span.start, span.name) for span in spans] == [(6, "Point"), (18, "Point")]


def test_an_unterminated_parameter_list_gives_no_parameter_types() -> None:
    assert _names("def f(a: Point", "function", "f") == []


@pytest.mark.parametrize(
    ("signature", "object_type", "name", "expected"),
    [
        (
            "pymssql._mssql.SQLBINARY = SYBBINARY",
            "data",
            "pymssql._mssql.SQLBINARY",
            "SYBBINARY",
        ),
        ("settings.DEFAULT_MODE = Mode.FAST", "data", "settings.DEFAULT_MODE", "Mode.FAST"),
        (
            "settings.Options.mode: Mode = Mode.FAST",
            "field",
            "settings.Options.mode",
            "Mode.FAST",
        ),
        ("x: Mapping[str, int] = DEFAULTS", "data", "x", "DEFAULTS"),
        ("x: Annotated[int, Field(default = 1)] = LIMIT", "data", "x", "LIMIT"),
        ("cdef int counter = LIMIT", "data", "counter", "LIMIT"),
        ("settings.Mode.ALIAS = FAST", "field", "settings.Mode.ALIAS", "FAST"),
        (
            "settings.DEFAULT_TIMEOUT: float = 30.0",
            "data",
            "settings.DEFAULT_TIMEOUT",
            None,
        ),
        ('settings.LEVELS = ("debug", "info")', "data", "settings.LEVELS", None),
        ("x = None", "data", "x", None),
        ("x = True", "data", "x", None),
        ("x = NULL", "data", "x", None),
        ("x = int", "data", "x", None),
        ("x = len", "data", "x", None),
        ("x = int.from_bytes", "data", "x", None),
        ("x = cython.int", "data", "x", None),
        ("x = Mode.FAST | Mode.SAFE", "data", "x", None),
        ("x = make()", "data", "x", None),
        ("x = table[0]", "data", "x", None),
        ("x = 'Mode'", "data", "x", None),
        ("x = -LIMIT", "data", "x", None),
        ("x = lambda: Mode", "data", "x", None),
        ("settings.Options.name: str", "field", "settings.Options.name", None),
        ("cdef Pair * global_ptr", "data", "global_ptr", None),
        ("records.Unit.METRE = Base", "enumerator", "records.Unit.METRE", None),
        ("property records.Series.empty: Flag", "property", "records.Series.empty", None),
        ("def f(a=LIMIT)", "function", "f", None),
    ],
)  # fmt: skip
def test_value_names_in_signatures(
    signature: str, object_type: str, name: str, expected: str | None
) -> None:
    assert _value(signature, object_type, name) == expected


def test_value_span_is_an_offset_into_the_signature() -> None:
    assert signature_value_name("a.b: T = c.D", "data", 0, 3) == TypeNameSpan(9, 12, "c.D")


def test_extra_spaces_around_the_value_are_not_part_of_the_span() -> None:
    assert signature_value_name("a =  LIMIT ", "data", 0, 1) == TypeNameSpan(5, 10, "LIMIT")


def test_a_name_span_outside_the_signature_gives_no_value() -> None:
    assert signature_value_name("a = B", "data", 3, 99) is None
