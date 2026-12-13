"""Short py roles in Cython docstrings resolve as inside py:module and py:class."""

from __future__ import annotations

import html
from pathlib import Path

from support import _INTERNAL_LINK, assert_sphinx_success, build_sphinx

SHAPES_PYX = (
    '"""Shapes: see :func:`make` and :class:`Shape`."""\n'
    "class ShapeError(Exception):\n"
    '    """Raised by :meth:`Shape.area`."""\n'
    "cdef class Shape:\n"
    '    """Use :meth:`area`; it may raise :exc:`ShapeError`. See :attr:`sides`."""\n'
    "    cdef public int sides\n"
    "    def area(self):\n"
    '        """See :meth:`perimeter`, :func:`make` and :mod:`shapes`."""\n'
    "    def perimeter(self):\n"
    '        """Perimeter."""\n'
    "def make():\n"
    '    """Return a :class:`Shape`."""\n'
)
PAGE = ".. autocython:: shapes\n   :members:\n   :undoc-members:\n"
NITPICKY = "nitpicky = True\n"


def _project(make_sphinx_project, page: str) -> Path:
    return make_sphinx_project(
        cython_files={"shapes.pyx": SHAPES_PYX},
        pages={"index.rst": "Shapes\n======\n\n" + page},
        conf_extra=NITPICKY,
    )


def _link_titles(project: Path) -> set[str]:
    body = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    return {html.unescape(title) for title, _ in _INTERNAL_LINK.findall(body)}


def test_short_py_roles_resolve_in_docstrings(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, PAGE)
    assert_sphinx_success(build_sphinx(project))
    titles = _link_titles(project)
    expected = {
        "shapes.make",
        "shapes.Shape",
        "shapes.Shape.area",
        "shapes.ShapeError",
        "shapes.Shape.sides",
        "shapes.Shape.perimeter",
    }
    assert expected <= titles, sorted(titles)
    # ``:mod:`` links are titled with the module name (and its synopsis, if any).
    assert any(title.split(":")[0] == "shapes" for title in titles), sorted(titles)


def test_class_context_ends_with_the_class(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, PAGE + "\nAfter: :meth:`area`.\n")
    result = build_sphinx(project, warning_is_error=False)
    assert "py:meth reference target not found: area" in result.stdout + result.stderr


def test_module_context_lasts_to_the_end_of_the_page(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, PAGE + "\nAfter: :func:`make`.\n")
    assert_sphinx_success(build_sphinx(project))


def test_module_without_python_type_keeps_the_py_module(make_sphinx_project) -> None:
    page = (
        ".. py:module:: base\n\n"
        ".. py:function:: run()\n\n"
        ".. cython:module:: other\n\n"
        "Then :func:`run`.\n"
    )
    project = make_sphinx_project(
        pages={"index.rst": "Base\n====\n\n" + page}, conf_extra=NITPICKY
    )
    assert_sphinx_success(build_sphinx(project))
