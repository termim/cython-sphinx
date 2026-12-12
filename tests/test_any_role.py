"""The any role and default_role "any" resolve Cython objects."""

from __future__ import annotations

from support import assert_sphinx_success, build_sphinx, cython_reference_types

ANY_PYX = (
    '"""Any."""\n'
    "\n"
    "cdef class Point:\n"
    '    """A point."""\n'
    "    cdef public double x  #: X.\n"
    "\n"
    "def distance(Point a, Point b):\n"
    '    """Distance."""\n'
    "    return 0.0\n"
)

OTHER_PYX = 'def distance(a, b):\n    """Other distance."""\n'

MODULE_PAGE = "API\n===\n\n.. autocython:: anymod\n   :members:\n\n"


def _build(make_sphinx_project, body: str, *, warning_is_error: bool = True, conf_extra=""):
    project = make_sphinx_project(
        cython_files={"anymod.pyx": ANY_PYX, "other.pyx": OTHER_PYX},
        pages={"index.rst": MODULE_PAGE + body},
        conf_extra=conf_extra,
    )
    result = build_sphinx(project, warning_is_error=warning_is_error)
    if warning_is_error:
        assert_sphinx_success(result)
    page_html = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    return page_html, result.stdout + result.stderr


def test_any_role_links_a_function(make_sphinx_project) -> None:
    page_html, output = _build(make_sphinx_project, "See :any:`anymod.distance`.\n")

    assert "function" in cython_reference_types(page_html)
    assert "WARNING" not in output


def test_any_role_finds_each_object_type(make_sphinx_project) -> None:
    page_html, _ = _build(
        make_sphinx_project,
        "See :any:`anymod.Point`, :any:`anymod.Point.x` and :any:`anymod`.\n",
    )

    assert {"type", "field", "module"} <= cython_reference_types(page_html)


def test_default_role_any_resolves_cython_objects(make_sphinx_project) -> None:
    page_html, _ = _build(
        make_sphinx_project, "See `anymod.Point`.\n", conf_extra='default_role = "any"\n'
    )

    assert "type" in cython_reference_types(page_html)


def test_any_role_with_a_short_name(make_sphinx_project) -> None:
    page_html, _ = _build(make_sphinx_project, "See :any:`Point`.\n")

    assert "type" in cython_reference_types(page_html)


def test_any_role_ambiguous_name_warns(make_sphinx_project) -> None:
    _, output = _build(
        make_sphinx_project,
        ".. autocython:: other\n   :members:\n\nSee :any:`distance`.\n",
        warning_is_error=False,
    )

    assert "more than one target found for 'any' cross-reference" in output


def test_any_role_unknown_target_warns_once(make_sphinx_project) -> None:
    _, output = _build(
        make_sphinx_project, "See :any:`nothing.here`.\n", warning_is_error=False
    )

    assert "Unresolved Cython" not in output
