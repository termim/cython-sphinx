"""Sphinx builds for properties, C types, module variables, and exceptions."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from support import (
    assert_sphinx_success,
    build_sphinx,
    cython_reference_types,
    cython_signatures,
    read_inventory,
)
from test_class_structure import _CythonTree, _Object

KINDS_PXD = (
    "#: Count.\n"  # 1
    "cdef int counter\n"  # 2
    "\n"  # 3
    "#: A point.\n"  # 4
    "cdef struct Point:\n"  # 5
    "    double x  #: The x.\n"  # 6
    "    double y  #: The y.\n"  # 7
    "\n"  # 8
    "cdef union Value:\n"  # 9
    "    long whole  #: Whole.\n"  # 10
    "    double real  #: Real.\n"  # 11
    "\n"  # 12
    "cpdef enum Color:\n"  # 13
    '    """Colors."""\n'  # 14
    "    RED = 1  #: Red.\n"  # 15
    "    GREEN = 2\n"  # 16
    "\n"  # 17
    "#: Size.\n"  # 18
    "ctypedef unsigned long Size\n"  # 19
    "\n"  # 20
    "cdef enum:\n"  # 21
    "    LIMIT = 8  #: Limit.\n"  # 22
    "\n"  # 23
    "cdef class Box:\n"  # 24
    "    cdef public double width\n"  # 25
    '    """Width."""\n'  # 26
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
    "class BoxError(ValueError):\n"
    '    """Bad box."""\n'
)
KINDS = {"kinds.pxd": KINDS_PXD, "kinds.pyx": KINDS_PYX}

ROLES = (
    "See :cython:data:`kinds.counter`, :cython:struct:`Point`, :cython:union:`Value`,\n"
    ":cython:enum:`Color`, :cython:enumerator:`RED`, :cython:ctypedef:`Size`,\n"
    ":cython:type:`Point`, :cython:prop:`Box.area`, :cython:attr:`Box.area`,\n"
    ":cython:attr:`Box.width`, :cython:exc:`BoxError`, :cython:class:`BoxError`\n"
    "and :cython:field:`Point.x`.\n"
)
PAGE = (
    "API\n===\n\n"
    ".. autocython:: kinds\n"
    "   :members:\n"
    "   :undoc-members:\n"
    "   :member-order: bysource\n"
    "\n" + ROLES
)

RECORDER = """
import json
import pathlib

EVENT_LOG = pathlib.Path(__file__).parent / "events.jsonl"


def record(event, **data):
    with EVENT_LOG.open("a", encoding="utf-8") as log:
        log.write(json.dumps({"event": event, **data}) + "\\n")


def cython_docstring(app, what, name, obj, options, lines):
    record("cython-process-docstring", what=what, name=name)


def cython_skip(app, what, name, obj, skip, options):
    record("cython-skip-member", what=what, name=name)
    return None


def setup(app):
    app.connect("cython-process-docstring", cython_docstring)
    app.connect("cython-skip-member", cython_skip)
"""


def _build(
    make_sphinx_project,
    *,
    files: dict[str, str] | None = None,
    page: str = PAGE,
    warning_is_error: bool = True,
    **kwargs,
):
    project = make_sphinx_project(
        cython_files=files or KINDS, pages={"index.rst": page}, **kwargs
    )
    return project, build_sphinx(project, warning_is_error=warning_is_error)


def _html(project: Path) -> str:
    return (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")


def _output(result) -> str:
    return result.stdout + result.stderr


def _tree(project: Path) -> dict[str, _Object]:
    """Rendered objects by qualified name, whatever their signature shape.

    ``_CythonTree`` names an object by the last word of its signature, which is right
    for the owners of members (classes and C types) but not for ``RED = 1``.
    """
    parser = _CythonTree()
    parser.feed(_html(project))
    objects: dict[str, _Object] = {}
    for item in parser.objects:
        match = re.search(r"\bkinds(?:\.\w+)+", item.signatures[0])
        if match:
            item.name = match.group()
            objects[item.name] = item
    return objects


def _events(project: Path, event: str) -> list[dict[str, object]]:
    log = project / "events.jsonl"
    if not log.exists():
        return []
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    return [record for record in records if record["event"] == event]


@pytest.fixture
def kinds_build(make_sphinx_project):
    project, result = _build(make_sphinx_project)
    return project, result


def test_new_kinds_build_without_warnings(kinds_build) -> None:
    _, result = kinds_build

    assert_sphinx_success(result)


def test_new_kinds_register_their_object_types(kinds_build) -> None:
    project, result = kinds_build
    assert_sphinx_success(result)

    inventory = read_inventory(project / "_build" / "html-1" / "objects.inv")

    expected = {
        "kinds.counter": "cython:data",
        "kinds.Point": "cython:struct",
        "kinds.Point.x": "cython:field",
        "kinds.Value": "cython:union",
        "kinds.Color": "cython:enum",
        "kinds.Color.RED": "cython:enumerator",
        "kinds.Size": "cython:ctypedef",
        "kinds.Box.area": "cython:property",
        "kinds.Box.width": "cython:field",
        "kinds.BoxError": "cython:exception",
    }
    found = {name: inventory.get(name) for name in expected}
    assert found == expected


def test_new_kinds_render_their_signatures(kinds_build) -> None:
    project, result = kinds_build
    assert_sphinx_success(result)

    signatures = cython_signatures(_html(project))

    expected = [
        "cdef int kinds.counter",
        "cdef struct kinds.Point",
        "double kinds.Point.x",
        "cdef union kinds.Value",
        "cpdef enum kinds.Color",
        "kinds.Color.RED = 1",
        "ctypedef unsigned long kinds.Size",
        "property kinds.Box.area: float",
    ]
    positions = [signatures.index(signature) for signature in expected]
    assert positions == sorted(positions), signatures
    assert any(signature.startswith("class kinds.BoxError") for signature in signatures)


def test_c_type_members_are_nested_in_their_type(kinds_build) -> None:
    project, result = kinds_build
    assert_sphinx_success(result)

    tree = _tree(project)

    assert tree["kinds.Point.x"].parent == "kinds.Point"
    assert tree["kinds.Value.whole"].parent == "kinds.Value"
    assert tree["kinds.Color.RED"].parent == "kinds.Color"
    assert tree["kinds.Point"].parent is None


def test_doc_comments_render_as_docstrings(kinds_build) -> None:
    project, result = kinds_build
    assert_sphinx_success(result)

    tree = _tree(project)

    for name, text in (
        ("kinds.counter", "Count."),
        ("kinds.Point", "A point."),
        ("kinds.Point.x", "The x."),
        ("kinds.Color.RED", "Red."),
        ("kinds.Size", "Size."),
        ("kinds.LIMIT", "Limit."),
    ):
        assert text in tree[name].body, (name, tree[name].body)
    assert "A point." not in tree["kinds.counter"].body


def test_doc_comment_markup_warning_points_at_the_comment(make_sphinx_project) -> None:
    files = {
        "kinds.pxd": (
            "cdef int fine\n"  # 1
            "\n"  # 2
            "#: Starts *unclosed\n"  # 3
            "#: and goes on.\n"  # 4
            "cdef int broken\n"  # 5
        )
    }
    page = "API\n===\n\n.. autocython:: kinds\n   :members:\n   :undoc-members:\n"
    project, result = _build(
        make_sphinx_project, files=files, page=page, warning_is_error=False
    )

    warnings = [
        line
        for line in _output(result).splitlines()
        if "WARNING" in line and "start-string without end-string" in line
    ]
    assert warnings, _output(result)
    expected = f"{(project / 'cython' / 'kinds.pxd').resolve()}:3"
    assert all(expected in line for line in warnings), warnings


def test_new_roles_resolve(kinds_build) -> None:
    project, result = kinds_build
    assert_sphinx_success(result)

    assert "Unresolved Cython" not in _output(result)
    assert {
        "data",
        "struct",
        "union",
        "enum",
        "enumerator",
        "ctypedef",
        "property",
        "field",
        "exception",
    } <= cython_reference_types(_html(project))


def test_short_signature_style_shows_owner_and_name(make_sphinx_project) -> None:
    project, result = _build(make_sphinx_project, cython_signature_style="short")
    assert_sphinx_success(result)

    signatures = cython_signatures(_html(project))

    for expected in ("double Point.x", "property Box.area: float", "Color.RED = 1"):
        assert expected in signatures, signatures


def test_events_receive_autodoc_what_for_new_kinds(make_sphinx_project) -> None:
    project, result = _build(make_sphinx_project, conf_extra=RECORDER)
    assert_sphinx_success(result)

    docstrings = {
        record["name"]: record["what"]
        for record in _events(project, "cython-process-docstring")
    }
    expected = {
        "kinds.counter": "data",
        "kinds.Point": "class",
        "kinds.Value": "class",
        "kinds.Color": "class",
        "kinds.Point.x": "attribute",
        "kinds.Color.RED": "attribute",
        "kinds.LIMIT": "data",
        "kinds.Size": "type",
        "kinds.Box.area": "property",
        "kinds.BoxError": "exception",
    }
    assert {name: docstrings.get(name) for name in expected} == expected
    skips = [
        record["what"]
        for record in _events(project, "cython-skip-member")
        if record["name"] == "x"
    ]
    assert skips == ["class"]


SIGNATURE_PXD = (
    "#: counter() -> int\n"
    "#:\n"
    "#: A counter.\n"
    "cdef int counter\n"
    "\n"
    "cdef class Box:\n"
    "    cdef public double width\n"
    '    """width() -> int\n'
    "\n"
    '    The width."""\n'
)
SIGNATURE_PYX = (
    "cdef class Box:\n"
    "    @property\n"
    "    def perimeter(self):\n"
    '        """perimeter(self) -> float\n'
    "\n"
    '        The perimeter."""\n'
    "        return 0.0\n"
    "\n"
    "    @property\n"
    "    def depth(self) -> int:\n"
    '        """depth(self) -> float\n'
    "\n"
    '        The depth."""\n'
    "        return 0\n"
)


def test_property_docstring_signature_is_stripped_like_autodoc(
    make_sphinx_project,
) -> None:
    project, result = _build(
        make_sphinx_project,
        files={"kinds.pxd": SIGNATURE_PXD, "kinds.pyx": SIGNATURE_PYX},
        page="API\n===\n\n.. autocython:: kinds\n   :members:\n   :undoc-members:\n",
    )
    assert_sphinx_success(result)

    signatures = cython_signatures(_html(project))
    tree = _tree(project)

    assert "property kinds.Box.perimeter: float" in signatures, signatures
    assert "perimeter(self)" not in tree["kinds.Box.perimeter"].body
    assert "The perimeter." in tree["kinds.Box.perimeter"].body
    assert "property kinds.Box.depth: int" in signatures, signatures
    assert "depth(self)" not in tree["kinds.Box.depth"].body
    assert "double kinds.Box.width" in signatures, signatures
    assert "width()" not in tree["kinds.Box.width"].body
    assert "counter() -> int" in tree["kinds.counter"].body


@pytest.mark.parametrize(
    ("signature", "objtype", "expected"),
    [
        ("property kinds.Box.area: float", "property", "kinds.Box.area"),
        ("property kinds.Box.area", "property", "kinds.Box.area"),
        ("kinds.Color.RED = 1", "enumerator", "kinds.Color.RED"),
        ("double kinds.Point.x", "field", "kinds.Point.x"),
        ("cdef int kinds.counter", "data", "kinds.counter"),
        ("cdef struct kinds.Point", "struct", "kinds.Point"),
        ("ctypedef unsigned long kinds.Size", "ctypedef", "kinds.Size"),
        ("class kinds.BoxError(code)", "exception", "kinds.BoxError"),
    ],
)
def test_qualified_name_extraction_per_object_type(
    signature: str, objtype: str, expected: str
) -> None:
    from cython_sphinx_plugin.sphinx.domains import _qualified_name

    assert _qualified_name(signature, objtype) == expected


# --- Declarations defined only in the .pyx of a paired module -----------------

EXTRA_FILES = {
    "extra.pxd": "cdef struct Pair:\n    int a\n",
    "extra.pyx": (
        '"""Extra."""\n'
        "\n"
        "cdef class Extra:\n"
        '    """Only in the pyx."""\n'
        "\n"
        "    cpdef double area(self):\n"
        '        """Area."""\n'
        "        return 0.0\n"
    ),
}


def test_pyx_only_cdef_class_renders_and_resolves(make_sphinx_project) -> None:
    page = (
        "Extra\n=====\n\n"
        ".. autocython:: extra\n   :members:\n\n"
        "See :cython:type:`extra.Extra` and :cython:func:`extra.Extra.area`.\n"
    )
    project, result = _build(make_sphinx_project, files=EXTRA_FILES, page=page)
    assert_sphinx_success(result)

    signatures = cython_signatures(_html(project))
    assert any("extra.Extra" in text and "area" not in text for text in signatures)
    assert any("extra.Extra.area" in text for text in signatures)
    assert "Unresolved Cython" not in _output(result)
    assert {"type", "function"} <= cython_reference_types(_html(project))


def test_pyx_only_cdef_class_renders_as_a_single_object(make_sphinx_project) -> None:
    page = "Extra\n=====\n\n.. cython:autoclass:: extra.Extra\n   :members:\n"
    project, result = _build(make_sphinx_project, files=EXTRA_FILES, page=page)
    assert_sphinx_success(result)

    signatures = cython_signatures(_html(project))
    assert any("extra.Extra.area" in text for text in signatures)
