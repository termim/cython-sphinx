"""Signature type names: the spans that the cython domain turns into links."""

from __future__ import annotations

import re

import pytest

from cython_sphinx_plugin.sphinx.signature_types import (
    TypeNameSpan,
    signature_type_names,
)


def _names(signature: str, object_type: str, name: str) -> list[str]:
    """Return the type names of ``signature``; ``name`` is its first whole-word match."""
    match = re.search(rf"(?<![\w.]){re.escape(name)}(?![\w.])", signature)
    assert match is not None, (signature, name)
    spans = signature_type_names(signature, object_type, match.start(), match.end())
    for span in spans:
        assert signature[span.start : span.end] == span.name, (signature, span)
    return [span.name for span in spans]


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
