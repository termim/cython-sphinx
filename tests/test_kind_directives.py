"""Sphinx builds for ``cython:autodata``, ``autoattribute``, ``autoproperty``,
``autoexception``, and ``autotype``."""

from __future__ import annotations

import re
from pathlib import Path

from support import (
    assert_sphinx_success,
    build_sphinx,
    cython_reference_types,
    cython_signatures,
    read_inventory,
)
from test_class_structure import _CythonTree, _Object

KINDS_PXD = (
    "#: Count.\n"
    "cdef int counter\n"
    "\n"
    "#: A point.\n"
    "cdef struct Point:\n"
    "    double x  #: The x.\n"
    "    double y  #: The y.\n"
    "\n"
    "cpdef enum Color:\n"
    '    """Colors."""\n'
    "    RED = 1  #: Red.\n"
    "    GREEN = 2\n"
    "\n"
    "#: Size.\n"
    "ctypedef unsigned long Size\n"
    "\n"
    "cdef enum:\n"
    "    LIMIT = 8  #: Limit.\n"
    "\n"
    "cdef class Box:\n"
    "    cdef public double width\n"
    '    """Width."""\n'
)
KINDS_PYX = (
    '"""Kinds module."""\n'
    "\n"
    "cdef int counter = 1\n"
    "\n"
    "cdef class Box:\n"
    '    """A box."""\n'
    "\n"
    "    @property\n"
    "    def area(self) -> float:\n"
    '        """The area."""\n'
    "        return 0.0\n"
    "\n"
    "class Plain:\n"
    '    """Plain."""\n'
    "\n"
    "    @property\n"
    "    def p(self):\n"
    '        """The p value."""\n'
    "        return 1\n"
    "\n"
    "class BoxError(ValueError):\n"
    '    """Bad box."""\n'
    "\n"
    "    def code(self):\n"
    '        """The code."""\n'
    "        return 1\n"
    "\n"
    "def f():\n"
    '    """F."""\n'
)
KINDS = {"kinds.pxd": KINDS_PXD, "kinds.pyx": KINDS_PYX}


def _build(make_sphinx_project, body: str, *, warning_is_error: bool = True):
    project = make_sphinx_project(
        cython_files=KINDS, pages={"index.rst": f"API\n===\n\n{body}"}
    )
    return project, build_sphinx(project, warning_is_error=warning_is_error)


def _html(project: Path) -> str:
    return (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")


def _inventory(project: Path) -> dict[str, str]:
    return read_inventory(project / "_build" / "html-1" / "objects.inv")


def _warnings(result) -> list[str]:
    return [
        line for line in (result.stdout + result.stderr).splitlines() if "WARNING" in line
    ]


def _tree(project: Path) -> dict[str, _Object]:
    """Rendered objects by qualified name, whatever their signature shape."""
    parser = _CythonTree()
    parser.feed(_html(project))
    objects: dict[str, _Object] = {}
    for item in parser.objects:
        match = re.search(r"\bkinds(?:\.\w+)+", item.signatures[0])
        if match:
            item.name = match.group()
            objects[item.name] = item
    return objects


def test_autodata_documents_a_module_variable(make_sphinx_project) -> None:
    project, result = _build(make_sphinx_project, ".. cython:autodata:: kinds.counter\n")
    assert_sphinx_success(result)

    assert cython_signatures(_html(project)) == ["cdef int kinds.counter"]
    assert _inventory(project)["kinds.counter"] == "cython:data"


def test_autoattribute_documents_a_class_field_and_a_struct_field(
    make_sphinx_project,
) -> None:
    project, result = _build(
        make_sphinx_project,
        ".. cython:autoattribute:: kinds.Box.width\n\n"
        ".. cython:autoattribute:: Point.x\n   :module: kinds\n",
    )
    assert_sphinx_success(result)

    assert cython_signatures(_html(project)) == [
        "double kinds.Box.width",
        "double kinds.Point.x",
    ]


def test_autoattribute_and_autodata_document_enum_values(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        ".. cython:autoattribute:: kinds.Color.RED\n\n.. cython:autodata:: kinds.LIMIT\n",
    )
    assert_sphinx_success(result)

    assert cython_signatures(_html(project)) == ["kinds.Color.RED = 1", "kinds.LIMIT = 8"]
    assert _inventory(project)["kinds.Color.RED"] == "cython:enumerator"


def test_autoproperty_documents_cdef_and_python_class_properties(
    make_sphinx_project,
) -> None:
    project, result = _build(
        make_sphinx_project,
        ".. cython:autoproperty:: kinds.Box.area\n\n"
        ".. cython:autoproperty:: kinds.Plain.p\n",
    )
    assert_sphinx_success(result)

    assert cython_signatures(_html(project)) == [
        "property kinds.Box.area: float",
        "property kinds.Plain.p",
    ]
    tree = _tree(project)
    assert "The area." in tree["kinds.Box.area"].body
    assert "The p value." in tree["kinds.Plain.p"].body


def test_autoexception_documents_an_exception_with_members(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        ".. cython:autoexception:: kinds.BoxError\n   :members:\n   :show-inheritance:\n",
    )
    assert_sphinx_success(result)

    assert _inventory(project)["kinds.BoxError"] == "cython:exception"
    tree = _tree(project)
    assert tree["kinds.BoxError.code"].parent == "kinds.BoxError"
    assert "Bases: ValueError" in " ".join(tree["kinds.BoxError"].body.split())


def test_autotype_documents_a_struct_with_all_fields(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        ".. cython:autotype:: kinds.Point\n\n"
        ".. cython:autotype:: kinds.Color\n\n"
        ".. cython:autotype:: kinds.Size\n",
    )
    assert_sphinx_success(result)

    tree = _tree(project)
    assert tree["kinds.Point.x"].parent == "kinds.Point"
    assert tree["kinds.Point.y"].parent == "kinds.Point"
    assert tree["kinds.Color.RED"].parent == "kinds.Color"
    assert tree["kinds.Color.GREEN"].parent == "kinds.Color"
    assert tree["kinds.Size"].signatures == ["ctypedef unsigned long kinds.Size"]


def test_autotype_rejects_an_extension_type(make_sphinx_project) -> None:
    _, result = _build(
        make_sphinx_project, ".. cython:autotype:: kinds.Box\n", warning_is_error=False
    )

    warnings = _warnings(result)
    assert any("is not a type (found: extension type)" in line for line in warnings)
    assert not any("No eligible Cython declarations" in line for line in warnings)


def test_autodata_rejects_a_function(make_sphinx_project) -> None:
    _, result = _build(
        make_sphinx_project, ".. cython:autodata:: kinds.f\n", warning_is_error=False
    )

    assert any("is not a data (found: function)" in line for line in _warnings(result))


def test_autoexception_on_a_plain_class_warns(make_sphinx_project) -> None:
    _, result = _build(
        make_sphinx_project,
        ".. cython:autoexception:: kinds.Plain\n",
        warning_is_error=False,
    )

    assert any("found: Python class" in line for line in _warnings(result))


def test_autoclass_accepts_an_exception(make_sphinx_project) -> None:
    project, result = _build(make_sphinx_project, ".. cython:autoclass:: kinds.BoxError\n")
    assert_sphinx_success(result)

    assert _inventory(project)["kinds.BoxError"] == "cython:exception"


def test_new_directives_accept_index_options(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project, ".. cython:autodata:: kinds.counter\n   :no-index:\n"
    )
    assert_sphinx_success(result)

    assert "kinds.counter" not in _inventory(project)


def test_new_directive_content_is_rendered(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project, ".. cython:autotype:: kinds.Point\n\n   Extra *note*.\n"
    )
    assert_sphinx_success(result)

    assert "note" in _tree(project)["kinds.Point"].body
    assert "<em>note</em>" in _html(project)


def test_short_signature_style_option(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        ".. cython:autoattribute:: kinds.Point.x\n   :signature-style: short\n",
    )
    assert_sphinx_success(result)

    assert cython_signatures(_html(project)) == ["double Point.x"]


def test_autoexception_documents_a_cdef_class_exception(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"errs.pyx": 'cdef class CError(Exception):\n    """C error."""\n'},
        pages={"index.rst": "API\n===\n\n.. cython:autoexception:: errs.CError\n"},
    )
    result = build_sphinx(project)
    assert_sphinx_success(result)

    assert _inventory(project)["errs.CError"] == "cython:exception"
    assert cython_signatures(_html(project)) == ["cdef class errs.CError"]


def test_cdef_class_exception_references_resolve_like_autodoc(make_sphinx_project) -> None:
    # As with py:exc and py:class, an exception answers exc, class, and base, not type.
    page = (
        "API\n===\n\n.. cython:autoexception:: errs.CError\n\n"
        "See :cython:exc:`errs.CError`, :cython:class:`errs.CError`, and "
        ":cython:type:`errs.CError`.\n"
    )
    project = make_sphinx_project(
        cython_files={"errs.pyx": 'cdef class CError(Exception):\n    """C error."""\n'},
        pages={"index.rst": page},
    )
    result = build_sphinx(project, warning_is_error=False)

    assert cython_reference_types(_html(project)) == {"exception"}
    unresolved = [line for line in _warnings(result) if "cross-reference" in line]
    assert len(unresolved) == 1, unresolved
    assert "Unresolved Cython type cross-reference to 'errs.CError'" in unresolved[0]


def test_short_type_reference_prefers_an_extension_type(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={
            "a.pyx": 'cdef class Point:\n    """A point."""\n',
            "b.pxd": "#: A point.\ncdef struct Point:\n    int x\n",
        },
        pages={
            "index.rst": (
                "API\n===\n\n"
                ".. autocython:: a\n   :members:\n\n"
                ".. autocython:: b\n   :members:\n\n"
                "See :cython:type:`Point`.\n"
            )
        },
    )
    result = build_sphinx(project)
    assert_sphinx_success(result)

    assert cython_reference_types(_html(project)) == {"type"}


def test_data_role_links_to_an_anonymous_enum_value(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"c.pxd": "cdef enum:\n    LIMIT = 8  #: Limit.\n"},
        pages={
            "index.rst": (
                "API\n===\n\n.. autocython:: c\n   :members:\n\n"
                "See :cython:data:`c.LIMIT`.\n"
            )
        },
    )
    result = build_sphinx(project)
    assert_sphinx_success(result)

    assert "enumerator" in cython_reference_types(_html(project))


ASYNC_PYX = (
    "async def fetch(int a) -> int:\n"
    '    """Fetch."""\n'
    "    return a\n"
    "\n"
    "class Client:\n"
    '    """Client."""\n'
    "\n"
    "    async def close(self):\n"
    '        """Close."""\n'
)


def test_async_def_renders_with_the_async_keyword(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"aio.pyx": ASYNC_PYX},
        pages={
            "index.rst": "API\n===\n\n"
            ".. cython:autofunction:: aio.fetch\n\n"
            ".. cython:automethod:: aio.Client.close\n\n"
            "See :cython:func:`aio.fetch` and :cython:func:`aio.Client.close`.\n"
        },
    )
    assert_sphinx_success(build_sphinx(project))

    page = _html(project)
    assert cython_signatures(page) == [
        "async def aio.fetch(int a) -> int",
        "async def aio.Client.close(self)",
    ]
    assert cython_reference_types(page) == {"function"}
    assert _inventory(project)["aio.Client.close"] == "cython:function"
