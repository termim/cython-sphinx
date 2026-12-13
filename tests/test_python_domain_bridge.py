"""Python-visible Cython objects are also py domain objects."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from support import (
    assert_sphinx_success,
    build_sphinx,
    read_inventory_entries,
)

GEO_PYX = (
    '"""Geometry."""\n'
    "VERSION = (1, 0)\n"
    "cdef int counter\n"
    "class GeoError(Exception):\n"
    '    """Failure."""\n'
    "cdef struct Point:\n"
    "    int x\n"
    "cdef class Shape:\n"
    '    """A shape."""\n'
    "    cdef public int sides\n"
    "    cdef int secret\n"
    "    def area(self):\n"
    '        """Area."""\n'
    "    cpdef int corners(self):\n"
    '        """Corners."""\n'
    "        return 0\n"
    "    cdef int raw(self):\n"
    "        return 0\n"
    "    @staticmethod\n"
    "    def unit():\n"
    '        """Unit."""\n'
    "    @classmethod\n"
    "    def default(cls):\n"
    '        """Default."""\n'
    "    @property\n"
    "    def name(self):\n"
    '        """Name."""\n'
    '        return ""\n'
    "def make(kind):\n"
    '    """Make."""\n'
    "cdef int helper():\n"
    "    return 0\n"
)
GEO_AUTOCYTHON = (
    ".. autocython:: geo\n   :members:\n   :undoc-members:\n   :private-members:\n"
)
REFS_RST = (
    "Refs\n====\n\n"
    "- :func:`geo.make`\n- :class:`geo.Shape`\n- :meth:`geo.Shape.area`\n"
    "- :meth:`geo.Shape.corners`\n- :meth:`geo.Shape.unit`\n"
    "- :meth:`geo.Shape.default`\n- :attr:`geo.Shape.sides`\n"
    "- :attr:`geo.Shape.name`\n- :data:`geo.VERSION`\n- :exc:`geo.GeoError`\n"
    "- :mod:`geo`\n"
)
PY_TYPES = {
    "geo": "py:module",
    "geo.make": "py:function",
    "geo.Shape": "py:class",
    "geo.Shape.area": "py:method",
    "geo.Shape.corners": "py:method",
    "geo.Shape.unit": "py:staticmethod",
    "geo.Shape.default": "py:classmethod",
    "geo.Shape.sides": "py:attribute",
    "geo.Shape.name": "py:property",
    "geo.VERSION": "py:data",
    "geo.GeoError": "py:exception",
}
C_ONLY = (
    "geo.counter",
    "geo.Point",
    "geo.Point.x",
    "geo.Shape.secret",
    "geo.Shape.raw",
    "geo.helper",
)
IMPL_PYX = (
    "cdef class Base:\n"
    "    def run(self): pass\n"
    "cdef class Connection(Base):\n"
    '    """A connection."""\n'
    "    def close(self): pass\n"
    "def connect(dsn):\n"
    "    return Connection()\n"
)
NITPICKY = "nitpicky = True\n"
_LINK = re.compile(r'<a class="reference internal" href="([^"]*)"[^>]*>(.*?)</a>', re.DOTALL)


def _index(body: str, *pages: str) -> str:
    toctree = "".join(f"   {page}\n" for page in pages)
    return f"Index\n=====\n\n.. toctree::\n\n{toctree}\n{body}"


def _geo_project(make_sphinx_project, refs: str = REFS_RST, **pages: str) -> Path:
    names = ["refs", *(Path(name).stem for name in pages)]
    return make_sphinx_project(
        cython_files={"geo.pyx": GEO_PYX},
        pages={"index.rst": _index(GEO_AUTOCYTHON, *names), "refs.rst": refs, **pages},
        conf_extra=NITPICKY,
    )


def _inventory(project: Path, output_name: str = "html-1") -> dict[tuple[str, str], str]:
    return read_inventory_entries(project / "_build" / output_name / "objects.inv")


def _links(project: Path, page: str, output_name: str = "html-1") -> list[str]:
    body = (project / "_build" / output_name / page).read_text(encoding="utf-8")
    return [href for href, _ in _LINK.findall(body.split('role="main"', 1)[-1])]


def _cython_uri(inventory: dict[tuple[str, str], str], name: str) -> str:
    uris = [
        uri
        for (other, role), uri in inventory.items()
        if other == name and role.startswith("cython:")
    ]
    assert uris, f"{name} has no cython entry"
    return uris[0]


def test_py_roles_resolve_to_the_documented_objects(make_sphinx_project) -> None:
    project = _geo_project(make_sphinx_project)
    assert_sphinx_success(build_sphinx(project))
    links = [href for href in _links(project, "refs.html") if "#cython-" in href]
    assert len(links) == len(PY_TYPES), links
    assert all(href.startswith("index.html#cython-") for href in links), links


def test_inventory_lists_python_visible_objects_under_py(make_sphinx_project) -> None:
    project = _geo_project(make_sphinx_project)
    assert_sphinx_success(build_sphinx(project))
    inventory = _inventory(project)
    for name, role in PY_TYPES.items():
        assert (name, role) in inventory, (name, role, sorted(k for k in inventory if k[0] == name))
        assert inventory[(name, role)] == _cython_uri(inventory, name)
    for name in C_ONLY:
        assert _cython_uri(inventory, name)
        assert not [key for key in inventory if key[0] == name and key[1].startswith("py:")]


def test_c_only_objects_do_not_resolve_with_py_roles(make_sphinx_project) -> None:
    refs = "Refs\n====\n\n:func:`geo.helper` :attr:`geo.Shape.secret` :class:`geo.Point`\n"
    project = _geo_project(make_sphinx_project, refs)
    result = build_sphinx(project, warning_is_error=False)
    diagnostics = result.stdout + result.stderr
    assert "py:func reference target not found: geo.helper" in diagnostics
    assert "py:attr reference target not found: geo.Shape.secret" in diagnostics
    assert "py:class reference target not found: geo.Point" in diagnostics


@pytest.mark.parametrize("hand_page", ["a_hand.rst", "z_hand.rst"])
def test_existing_py_objects_are_kept(make_sphinx_project, hand_page: str) -> None:
    hand = "Hand\n====\n\n.. py:function:: geo.make(kind)\n\n   Hand written.\n"
    project = _geo_project(make_sphinx_project, **{hand_page: hand})
    assert_sphinx_success(build_sphinx(project))
    hand_html = hand_page.replace(".rst", ".html")
    make_links = [href for href in _links(project, "refs.html") if "geo.make" in href]
    assert make_links and all(href.startswith(hand_html) for href in make_links), make_links
    inventory = _inventory(project)
    assert inventory[("geo.make", "py:function")].startswith(hand_html)
    for name, role in PY_TYPES.items():
        if name != "geo.make":
            assert inventory[(name, role)].startswith("index.html")


def test_module_aliases_bridge_both_names(make_sphinx_project) -> None:
    refs = (
        "Refs\n====\n\n"
        "- :func:`pkg.connect`\n- :func:`pkg._impl.connect`\n"
        "- :class:`pkg.Connection`\n- :class:`pkg._impl.Connection`\n- :mod:`pkg`\n"
    )
    project = make_sphinx_project(
        cython_files={"pkg/_impl.pyx": IMPL_PYX},
        pages={
            "index.rst": _index(
                ".. autocython:: pkg._impl\n   :members:\n   :undoc-members:\n", "refs"
            ),
            "refs.rst": refs,
        },
        conf_extra=NITPICKY + 'cython_module_aliases = {"pkg._impl": "pkg"}\n',
    )
    assert_sphinx_success(build_sphinx(project))
    connect_links = [href for href in _links(project, "refs.html") if "function" in href]
    assert len(connect_links) == 2 and len(set(connect_links)) == 1, connect_links
    inventory = _inventory(project)
    assert ("pkg.connect", "py:function") in inventory
    assert ("pkg._impl.connect", "py:function") in inventory
    assert ("pkg", "py:module") in inventory
    assert ("pkg._impl", "py:module") not in inventory


def test_any_role_finds_a_bridged_object_once(make_sphinx_project) -> None:
    project = _geo_project(make_sphinx_project, "Refs\n====\n\n:any:`geo.make`\n")
    assert_sphinx_success(build_sphinx(project))
    links = _links(project, "refs.html")
    assert any(href.startswith("index.html#cython-function-") for href in links), links


def test_parallel_build_matches_serial_build(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"geo.pyx": GEO_PYX, "geo2.pyx": "def other():\n    pass\n"},
        pages={
            "index.rst": _index(GEO_AUTOCYTHON, "refs", "other"),
            "other.rst": "Other\n=====\n\n.. autocython:: geo2\n   :members:\n   :undoc-members:\n",
            "refs.rst": REFS_RST + "- :func:`geo2.other`\n",
        },
        conf_extra=NITPICKY,
    )
    assert_sphinx_success(build_sphinx(project, workers=1))
    assert_sphinx_success(build_sphinx(project, workers=2))
    serial = _inventory(project, "html-1")
    assert ("geo2.other", "py:function") in serial
    assert serial == _inventory(project, "html-2")


def test_incremental_build_drops_removed_objects(make_sphinx_project) -> None:
    project = _geo_project(make_sphinx_project)
    assert_sphinx_success(build_sphinx(project))
    assert ("geo.make", "py:function") in _inventory(project)
    source = project / "cython" / "geo.pyx"
    without_make = GEO_PYX.replace('def make(kind):\n    """Make."""\n', "")
    source.write_text(without_make, encoding="utf-8")
    refs = project / "docs" / "refs.rst"
    refs.write_text(REFS_RST.replace("- :func:`geo.make`\n", ""), encoding="utf-8")
    assert_sphinx_success(build_sphinx(project))
    inventory = _inventory(project)
    assert ("geo.make", "py:function") not in inventory
    assert ("geo.make", "cython:function") not in inventory
    assert ("geo.Shape", "py:class") in inventory


def _manual_project(make_sphinx_project, body: str, refs: str = "Refs\n====\n") -> Path:
    return make_sphinx_project(
        pages={"index.rst": _index(body, "refs"), "refs.rst": refs},
        conf_extra=NITPICKY,
    )


def test_hand_written_directives_opt_in_with_python_type(make_sphinx_project) -> None:
    body = (
        ".. cython:function:: def manual.run()\n   :python-type: function\n\n"
        ".. cython:function:: def manual.skip()\n\n"
    )
    project = _manual_project(make_sphinx_project, body, "Refs\n====\n\n:func:`manual.run`\n")
    assert_sphinx_success(build_sphinx(project))
    inventory = _inventory(project)
    assert ("manual.run", "py:function") in inventory
    assert ("manual.skip", "py:function") not in inventory


def test_invalid_python_type_warns(make_sphinx_project) -> None:
    body = (
        ".. cython:function:: def manual.bad()\n   :python-type: banana\n\n"
        ".. cython:module:: manual2\n   :python-type: function\n\n"
    )
    project = _manual_project(make_sphinx_project, body)
    result = build_sphinx(project, warning_is_error=False)
    diagnostics = result.stdout + result.stderr
    assert "Invalid Python object type 'banana'" in diagnostics
    assert "Invalid Python object type 'function' for a Cython module" in diagnostics
    inventory = _inventory(project)
    assert not [
        key
        for key in inventory
        if key[0] in {"manual.bad", "manual2"} and key[1].startswith("py:")
    ]


def test_declaration_only_module_is_not_a_py_module(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"decl.pxd": "cdef struct Pair:\n    int a\n"},
        pages={
            "index.rst": "Decl\n====\n\n.. autocython:: decl\n   :members:\n   :undoc-members:\n"
        },
        conf_extra=NITPICKY,
    )
    assert_sphinx_success(build_sphinx(project))
    inventory = _inventory(project)
    assert ("decl", "cython:module") in inventory
    assert ("decl", "py:module") not in inventory


def test_single_object_directive_is_bridged(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"geo.pyx": GEO_PYX},
        pages={
            "index.rst": _index(".. cython:autofunction:: geo.make\n", "refs"),
            "refs.rst": "Refs\n====\n\n:func:`geo.make`\n",
        },
        conf_extra=NITPICKY,
    )
    assert_sphinx_success(build_sphinx(project))
    assert ("geo.make", "py:function") in _inventory(project)
