"""Sphinx builds: types in Cython signatures link to the documented types."""

from __future__ import annotations

from pathlib import Path

from support import (
    assert_sphinx_success,
    build_sphinx,
    cython_signature_links,
    cython_signatures,
)

DISTANCE = "cpdef double geo.distance(Point a, const Pair * b, Real r=0.0) except *"
MAKE = "def geo.make(shape: Shape, extra: geo.Pair = None) -> Point"
GEO_PAGE = f"""\
.. cython:module:: geo

.. cython:type:: geo.Point

.. cython:struct:: geo.Pair

.. cython:class:: geo.Shape

.. cython:ctypedef:: ctypedef double geo.Real

.. cython:function:: {DISTANCE}

.. cython:function:: {MAKE}

.. cython:data:: cdef Pair geo.origin

.. cython:field:: geo.Shape.size: Real = 1.0
"""
OPEN_FILE = "cpdef FILE * geo.open_file(const char * path, Missing m, double x)"
OPEN_FILE_PAGE = f".. cython:module:: geo\n\n.. cython:function:: {OPEN_FILE}\n"
TWO_POINTS = ".. cython:type:: a.Point\n\n.. cython:type:: b.Point\n\n"


def _project(make_sphinx_project, body: str, conf_extra: str = "") -> Path:
    return make_sphinx_project(
        pages={"index.rst": f"API\n===\n\n{body}"}, conf_extra=conf_extra
    )


def _html(project: Path, output_name: str = "html-1") -> str:
    return (project / "_build" / output_name / "index.html").read_text(encoding="utf-8")


def _links(make_sphinx_project, body: str) -> dict[str, list[tuple[str, str]]]:
    project = _project(make_sphinx_project, body)
    assert_sphinx_success(build_sphinx(project))
    return cython_signature_links(_html(project))


def _warnings(result) -> list[str]:
    return [line for line in (result.stdout + result.stderr).splitlines() if "WARNING" in line]


GEO_LINKS = {
    DISTANCE: [("Point", "geo.Point"), ("Pair", "geo.Pair"), ("Real", "geo.Real")],
    MAKE: [("Shape", "geo.Shape"), ("geo.Pair", "geo.Pair"), ("Point", "geo.Point")],
    "cdef Pair geo.origin": [("Pair", "geo.Pair")],
    "geo.Shape.size: Real = 1.0": [("Real", "geo.Real")],
}


def _assert_geo_links(links: dict[str, list[tuple[str, str]]]) -> None:
    for signature, expected in GEO_LINKS.items():
        assert links[signature] == expected, signature


def test_types_in_signatures_link_to_documented_types(make_sphinx_project) -> None:
    _assert_geo_links(_links(make_sphinx_project, GEO_PAGE))


def test_signature_text_is_unchanged_by_links(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, GEO_PAGE)
    assert_sphinx_success(build_sphinx(project))
    signatures = cython_signatures(_html(project))
    assert DISTANCE in signatures
    assert MAKE in signatures


def test_builtin_and_undocumented_types_stay_plain_without_warnings(
    make_sphinx_project,
) -> None:
    links = _links(make_sphinx_project, OPEN_FILE_PAGE)
    assert links[OPEN_FILE] == []


def test_undocumented_signature_type_warns_in_nitpicky_mode(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, OPEN_FILE_PAGE, "nitpicky = True\n")
    warnings = _warnings(build_sphinx(project, warning_is_error=False))
    missing = [line for line in warnings if "Missing" in line]
    files = [line for line in warnings if "FILE" in line]
    assert len(missing) == 1, warnings
    assert len(files) == 1, warnings
    assert all("cython:type" in line for line in missing + files)
    for word in ("double", "char", "path"):
        assert not any(word in line for line in warnings), (word, warnings)


def test_nitpick_ignore_silences_a_signature_type(make_sphinx_project) -> None:
    conf = (
        "nitpicky = True\n"
        'nitpick_ignore = [("cython:type", "FILE"), ("cython:type", "Missing")]\n'
    )
    project = _project(make_sphinx_project, OPEN_FILE_PAGE, conf)
    assert_sphinx_success(build_sphinx(project))


def test_short_type_names_resolve_in_the_current_module(make_sphinx_project) -> None:
    links = _links(
        make_sphinx_project,
        ".. cython:type:: geo.Point\n\n"
        ".. cython:currentmodule:: geo\n\n"
        ".. cython:function:: cpdef double distance(Point a)\n",
    )
    assert links["cpdef double distance(Point a)"] == [("Point", "geo.Point")]


def test_an_ambiguous_type_name_stays_plain_without_a_warning(make_sphinx_project) -> None:
    links = _links(
        make_sphinx_project, TWO_POINTS + ".. cython:function:: cpdef double c.f(Point p)\n"
    )
    assert links["cpdef double c.f(Point p)"] == []


def test_signature_types_prefer_the_enclosing_scope(make_sphinx_project) -> None:
    links = _links(
        make_sphinx_project, TWO_POINTS + ".. cython:function:: cpdef double b.f(Point p)\n"
    )
    assert links["cpdef double b.f(Point p)"] == [("Point", "b.Point")]


def test_a_python_class_in_an_annotation_links(make_sphinx_project) -> None:
    links = _links(
        make_sphinx_project,
        ".. cython:class:: geo.Shape\n\n.. cython:function:: def geo.g(s: Shape) -> Shape\n",
    )
    assert links["def geo.g(s: Shape) -> Shape"] == [
        ("Shape", "geo.Shape"),
        ("Shape", "geo.Shape"),
    ]


def test_display_name_keeps_type_links(make_sphinx_project) -> None:
    links = _links(
        make_sphinx_project,
        ".. cython:type:: geo.Point\n\n"
        ".. cython:function:: cpdef double geo.distance(Point a)\n"
        "   :display-name: distance\n",
    )
    assert links["cpdef double distance(Point a)"] == [("Point", "geo.Point")]


def test_type_imports_option_resolves_an_imported_name(make_sphinx_project) -> None:
    links = _links(
        make_sphinx_project,
        ".. cython:type:: geometry.Point\n\n"
        ".. cython:type:: geo.Point\n\n"
        ".. cython:function:: cpdef double geo.f(Point p)\n"
        '   :type-imports: {"Point": "geometry.Point"}\n',
    )
    assert links["cpdef double geo.f(Point p)"] == [("Point", "geometry.Point")]


def test_type_scope_option_sets_the_lookup_scope(make_sphinx_project) -> None:
    links = _links(
        make_sphinx_project,
        TWO_POINTS + ".. cython:function:: cpdef double c.f(Point p)\n   :type-scope: a.Base\n",
    )
    assert links["cpdef double c.f(Point p)"] == [("Point", "a.Point")]


def test_signature_links_work_in_a_parallel_build(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, GEO_PAGE)
    assert_sphinx_success(build_sphinx(project))
    assert_sphinx_success(build_sphinx(project, workers=2, output_name="parallel"))
    serial = cython_signature_links(_html(project))
    parallel = cython_signature_links(_html(project, "parallel"))
    _assert_geo_links(parallel)
    assert parallel == serial
