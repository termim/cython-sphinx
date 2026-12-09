"""Unit coverage for documenting one Cython class, method, or function."""

from __future__ import annotations

from pathlib import Path

import pytest

from cython_sphinx_plugin.cython_core import DECLARATION_KINDS
from cython_sphinx_plugin.services import cython_documentation_service
from cython_sphinx_plugin.services.cython_documentation_service import (
    ALL,
    MemberOptions,
    document_cython_object,
)
from cython_sphinx_plugin.services.source_resolver import resolve_search_paths
from support import PROJECT_ROOT

FUNCTION_SOURCES = [
    ("pkg/mod.pxd", "cpdef int f(int value)\n"),
    ("pkg/mod.pyx", "cpdef int f(int value):\n    return value\n"),
]


def _codes(result) -> list[str]:
    return [issue.code for issue in result.issues]


def _names(result) -> list[str]:
    return [declaration.qualified_name for declaration in result.declarations]


def _count_resolver_calls(monkeypatch) -> list[str]:
    calls: list[str] = []
    resolve = cython_documentation_service.resolve_module_source

    def counting(module_name, search_paths):
        calls.append(module_name)
        return resolve(module_name, search_paths)

    monkeypatch.setattr(cython_documentation_service, "resolve_module_source", counting)
    return calls


# --- Module resolution ---------------------------------------------------------------


@pytest.mark.parametrize(("filename", "source"), FUNCTION_SOURCES)
def test_longest_resolving_module_prefix_wins(
    document_object, filename: str, source: str
) -> None:
    result = document_object(
        {"pkg.pxd": "cpdef int other(int value)\n", filename: source},
        "pkg.mod.f",
        object_kind="function",
    )

    assert result.module_name == "pkg.mod"
    assert result.sources is not None
    assert _names(result) == ["pkg.mod.f"]
    assert _codes(result) == []


@pytest.mark.parametrize("target", ["f", "pkg.mod.f"])
def test_explicit_module_accepts_relative_and_qualified_targets(
    document_object, target: str
) -> None:
    result = document_object(
        {"pkg/mod.pxd": "cpdef int f(int value)\n"},
        target,
        object_kind="function",
        module_name="pkg.mod",
    )

    assert result.module_name == "pkg.mod"
    assert _names(result) == ["pkg.mod.f"]


def test_unresolved_module_reports_one_error_naming_the_tried_modules(
    document_object,
) -> None:
    result = document_object(
        {"other.pxd": "cpdef int g()\n"}, "pkg.mod.f", object_kind="function"
    )

    assert result.sources is None
    assert result.declarations == ()
    assert _codes(result) == ["module-not-found"]
    issue = result.issues[0]
    assert issue.severity == "error"
    assert "pkg.mod" in issue.message
    assert "'pkg'" in issue.message
    assert result.module_name == "pkg.mod.f"


def test_ambiguous_module_from_the_resolver_is_propagated(tmp_path: Path) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    for root in (first, second):
        root.mkdir()
        (root / "sample.pxd").write_text("cpdef int f(int value)\n", encoding="utf-8")
    search_paths = resolve_search_paths(
        [str(first), str(second)],
        [],
        project_root=tmp_path,
        default_source_dir=first,
    )

    result = document_cython_object(
        "sample.f", search_paths, object_kind="function"
    )

    assert result.sources is None
    assert _codes(result) == ["ambiguous-module"]


def test_method_lookup_keeps_two_components_after_the_module(
    document_object, monkeypatch
) -> None:
    calls = _count_resolver_calls(monkeypatch)
    files = {"mod.pxd": "cdef class Box:\n    cpdef int size(self)\n"}

    result = document_object(files, "mod.Box.size", object_kind="method")

    assert calls == ["mod"]
    assert _names(result) == ["mod.Box.size"]


@pytest.mark.parametrize(
    ("target", "module_name"),
    [("pkg..f", None), ("f", "pkg..mod"), ("pkg.mod.f-g", None), ("", None)],
)
def test_malformed_names_are_rejected_before_resolution(
    document_object, monkeypatch, target: str, module_name: str | None
) -> None:
    calls = _count_resolver_calls(monkeypatch)

    result = document_object(
        {"pkg/mod.pxd": "cpdef int f(int value)\n"},
        target,
        object_kind="function",
        module_name=module_name,
    )

    assert calls == []
    assert result.sources is None
    assert _codes(result) == ["invalid-object-name"]
    assert result.issues[0].severity == "error"


def test_search_path_issue_stops_after_the_first_attempt(
    tmp_path: Path, monkeypatch
) -> None:
    calls = _count_resolver_calls(monkeypatch)
    search_paths = resolve_search_paths(
        [str(tmp_path / "missing")],
        [],
        project_root=tmp_path,
        default_source_dir=tmp_path,
    )
    assert search_paths.issues

    result = document_cython_object(
        "pkg.mod.f", search_paths, object_kind="function"
    )

    assert calls == ["pkg.mod"]
    assert result.sources is None
    assert result.issues == search_paths.issues


# --- Object selection ----------------------------------------------------------------

SAMPLE_PXD = (
    "cdef class Box:\n"
    "    cdef public int size\n"
    "    cdef int _secret\n"
    "    cpdef int grow(self, int amount)\n"
    "    cdef int _shrink(self)\n"
    "\n"
    "cpdef int area(int width, int height)\n"
    "cdef int _helper(int value)\n"
    "\n"
    'cdef extern from "math.h":\n'
    "    double cos(double x)\n"
)

SAMPLE_PYX = (
    "cdef class Box:\n"
    '    """A box."""\n'
    "    cpdef int grow(self, int amount):\n"
    '        """Grow the box."""\n'
    "        return amount\n"
    "    cdef int _shrink(self):\n"
    "        return 0\n"
    "    def describe(self):\n"
    '        """Describe the box."""\n'
    "        return 'box'\n"
    "\n"
    "cpdef int area(int width, int height):\n"
    '    """Return the area."""\n'
    "    return width * height\n"
    "\n"
    "cdef int _helper(int value):\n"
    "    return value\n"
    "\n"
    "def greet(name):\n"
    '    """Greet someone."""\n'
    "    return name\n"
    "\n"
    "class Outer:\n"
    '    """An outer Python class."""\n'
    "    def run(self):\n"
    '        """Run it."""\n'
    "    def _hidden(self):\n"
    '        """Hidden."""\n'
    "    class Inner:\n"
    '        """A nested Python class."""\n'
    "        def m(self):\n"
    '            """A nested method."""\n'
)

SAMPLE = {"sample.pxd": SAMPLE_PXD, "sample.pyx": SAMPLE_PYX}


@pytest.mark.parametrize("target", ["sample.area", "sample.greet", "sample._helper"])
def test_function_targets_select_exactly_one_module_function(
    document_object, target: str
) -> None:
    result = document_object(SAMPLE, target, object_kind="function")

    assert _names(result) == [target]
    assert result.declarations[0].kind == "function"
    assert result.declarations[0].member_parent is None
    assert _codes(result) == []
    assert dict(result.emitted_counts)["function"] == 1


def test_explicit_extern_function_target_is_returned(document_object) -> None:
    result = document_object(SAMPLE, "sample.cos", object_kind="function")

    assert _names(result) == ["sample.cos"]
    assert result.declarations[0].visibility == "extern"


@pytest.mark.parametrize(
    ("files", "target"),
    [
        (SAMPLE, "sample.Box.grow"),
        (SAMPLE, "sample.Box.describe"),
        (SAMPLE, "sample.Box._shrink"),
        (SAMPLE, "sample.Outer.run"),
        (SAMPLE, "sample.Outer.Inner.m"),
        ({"sample.pxd": SAMPLE_PXD}, "sample.Box.grow"),
        ({"sample.pyx": SAMPLE_PYX}, "sample.Box.grow"),
    ],
)
def test_method_targets_select_exactly_one_member_function(
    document_object, files: dict[str, str], target: str
) -> None:
    result = document_object(files, target, object_kind="method")

    assert _names(result) == [target]
    assert result.declarations[0].member_parent == target.rsplit(".", 1)[0]
    assert _codes(result) == []


@pytest.mark.parametrize(
    ("target", "kind"),
    [("sample.Box", "extension_type"), ("sample.Outer", "python_class")],
)
def test_class_without_members_selects_only_the_class(
    document_object, target: str, kind: str
) -> None:
    result = document_object(SAMPLE, target, object_kind="class")

    assert _names(result) == [target]
    assert result.declarations[0].kind == kind
    assert result.unmatched_members == ()


@pytest.mark.parametrize("members", [(), ("*",)])
def test_class_with_all_members_adds_eligible_direct_members(
    document_object, members: tuple[str, ...]
) -> None:
    result = document_object(SAMPLE, "sample.Box", object_kind="class", members=members)

    assert _names(result) == [
        "sample.Box",
        "sample.Box.size",
        "sample.Box.grow",
        "sample.Box.describe",
    ]


def test_class_private_members_are_added_only_with_the_flag(document_object) -> None:
    result = document_object(
        SAMPLE, "sample.Box", object_kind="class", members=(), include_private=True
    )

    assert set(_names(result)) == {
        "sample.Box",
        "sample.Box.size",
        "sample.Box._secret",
        "sample.Box.grow",
        "sample.Box._shrink",
        "sample.Box.describe",
    }


def test_class_named_members_report_unmatched_names(document_object) -> None:
    result = document_object(
        SAMPLE, "sample.Box", object_kind="class", members=("grow", "missing")
    )

    assert _names(result) == ["sample.Box", "sample.Box.grow"]
    assert result.unmatched_members == ("missing",)


def test_nested_python_class_members_stay_with_their_own_class(document_object) -> None:
    outer = document_object(SAMPLE, "sample.Outer", object_kind="class", members=())
    inner = document_object(
        SAMPLE, "sample.Outer.Inner", object_kind="class", members=()
    )

    assert _names(outer) == ["sample.Outer", "sample.Outer.run", "sample.Outer.Inner"]
    assert _names(inner) == ["sample.Outer.Inner", "sample.Outer.Inner.m"]


@pytest.mark.parametrize(
    ("target", "object_kind", "module_name"),
    [
        ("sample.Box.grow", "function", None),
        ("sample.Box", "function", None),
        ("area", "method", "sample"),
        ("sample.area", "class", None),
        ("sample.Box.size", "method", None),
    ],
)
def test_wrong_object_kind_is_a_warning(
    document_object, target: str, object_kind: str, module_name: str | None
) -> None:
    result = document_object(
        SAMPLE, target, object_kind=object_kind, module_name=module_name
    )

    assert result.declarations == ()
    assert _codes(result) == ["object-kind-mismatch"]
    assert result.issues[0].severity == "warning"
    assert result.sources is not None
    assert result.source_files


@pytest.mark.parametrize(
    ("target", "object_kind"),
    [
        ("sample.missing", "function"),
        ("sample.Box.missing", "method"),
        ("sample.Missing", "class"),
    ],
)
def test_missing_target_is_a_warning(
    document_object, target: str, object_kind: str
) -> None:
    result = document_object(SAMPLE, target, object_kind=object_kind)

    assert result.declarations == ()
    assert _codes(result) == ["object-not-found"]
    assert result.issues[0].severity == "warning"
    assert target in result.issues[0].message


def test_method_target_without_class_reports_missing_module_prefix(
    document_object,
) -> None:
    result = document_object(SAMPLE, "sample.area", object_kind="method")

    assert _codes(result) == ["module-not-found"]
    assert "sample.area" in result.issues[0].message


def test_selection_reports_sources_and_counts(document_object, tmp_path: Path) -> None:
    result = document_object(SAMPLE, "sample.Box", object_kind="class", members=())

    assert set(result.source_files) >= {
        (tmp_path / "cython/sample.pxd").resolve(),
        (tmp_path / "cython/sample.pyx").resolve(),
    }
    counts = dict(result.emitted_counts)
    assert counts["extension_type"] == 1
    assert counts["field"] == 1
    assert counts["function"] == 2


def test_live_example_geometry_module_objects(tmp_path: Path) -> None:
    example = PROJECT_ROOT / "docs" / "example"
    search_paths = resolve_search_paths(
        [str(example)], [str(example)], project_root=tmp_path, default_source_dir=example
    )

    point = document_cython_object("geometry.Point", search_paths, object_kind="class")
    norm = document_cython_object(
        "Point.norm", search_paths, object_kind="method", module_name="geometry"
    )
    distance = document_cython_object(
        "geometry.distance", search_paths, object_kind="function"
    )

    assert _names(point) == ["geometry.Point"]
    assert point.declarations[0].docstring == "A point in the plane."
    assert _names(norm) == ["geometry.Point.norm"]
    assert norm.declarations[0].docstring == "Return the distance from the origin."
    assert norm.declarations[0].source_path == (example / "geometry.pyx").resolve()
    assert _names(distance) == ["geometry.distance"]
    for result in (point, norm, distance):
        assert [issue for issue in result.issues if issue.severity == "error"] == []


# --- New object kinds ----------------------------------------------------------

KINDS = {
    "mod.pyx": (
        "cdef int counter\n"
        "\n"
        "cdef enum:\n"
        "    A\n"
        "\n"
        "cdef enum Color:\n"
        "    RED\n"
        "    GREEN\n"
        "\n"
        "cdef struct S:\n"
        "    double x\n"
        "    double y\n"
        "\n"
        "ctypedef unsigned long Size\n"
        "\n"
        "cpdef int f(int value):\n"
        "    return value\n"
        "\n"
        "cdef class Ext:\n"
        "    cdef public double pub\n"
        "\n"
        "    @property\n"
        "    def dp(self):\n"
        "        return 1\n"
        "\n"
        "class Plain:\n"
        "    @property\n"
        "    def p(self):\n"
        "        return 1\n"
        "\n"
        "class MyError(ValueError):\n"
        "    def __init__(self, code):\n"
        "        pass\n"
        "\n"
        "    def describe(self):\n"
        "        pass\n"
    )
}


@pytest.mark.parametrize(
    ("target", "object_kind"),
    [
        ("mod.counter", "data"),
        ("mod.A", "data"),
        ("mod.Ext.pub", "attribute"),
        ("mod.S.x", "attribute"),
        ("mod.Color.RED", "attribute"),
        ("mod.Ext.dp", "property"),
        ("mod.Plain.p", "property"),
        ("mod.MyError", "exception"),
        ("mod.MyError", "class"),
        ("mod.Size", "type"),
    ],
)
def test_new_object_kinds_select_their_target(
    document_object, target: str, object_kind: str
) -> None:
    result = document_object(KINDS, target, object_kind=object_kind)

    assert _codes(result) == []
    assert _names(result) == [target]
    assert result.entries[0].is_target


@pytest.mark.parametrize(
    ("target", "object_kind", "found"),
    [
        ("mod.Color.RED", "data", "enumerator"),
        ("mod.f", "data", "function"),
        ("mod.Ext.dp", "attribute", "property"),
        ("mod.Plain", "exception", "Python class"),
        ("mod.Ext", "type", "extension type"),
    ],
)
def test_new_object_kinds_report_a_mismatch(
    document_object, target: str, object_kind: str, found: str
) -> None:
    result = document_object(KINDS, target, object_kind=object_kind)

    assert _codes(result) == ["object-kind-mismatch"]
    assert f"(found: {found})" in result.issues[0].message


@pytest.mark.parametrize(
    ("target", "object_kind", "phrase"),
    [
        ("mod.Plain", "exception", "is not an exception"),
        ("mod.Ext.dp", "attribute", "is not an attribute"),
        ("mod.f", "data", "is not a data"),
        ("mod.f", "class", "is not a class"),
    ],
)
def test_mismatch_message_uses_the_right_article(
    document_object, target: str, object_kind: str, phrase: str
) -> None:
    result = document_object(KINDS, target, object_kind=object_kind)

    assert phrase in result.issues[0].message


def test_exception_target_adds_its_members(document_object) -> None:
    result = document_object(
        KINDS,
        "mod.MyError",
        object_kind="exception",
        options=MemberOptions(members=ALL, undoc_members=True, member_order="bysource"),
    )

    assert _names(result) == ["mod.MyError", "mod.MyError.describe"]


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("mod.S", ["mod.S", "mod.S.x", "mod.S.y"]),
        ("mod.Color", ["mod.Color", "mod.Color.RED", "mod.Color.GREEN"]),
        ("mod.Size", ["mod.Size"]),
    ],
)
def test_type_target_always_adds_every_member(
    document_object, target: str, expected: list[str]
) -> None:
    result = document_object(KINDS, target, object_kind="type")

    assert _codes(result) == []
    assert _names(result) == expected


@pytest.mark.parametrize(
    ("target", "object_kind", "calls"),
    [
        ("pkg.mod.S.x", "attribute", ["pkg.mod"]),
        ("pkg.mod.Ext.dp", "property", ["pkg.mod"]),
        ("pkg.mod.counter", "data", ["pkg.mod"]),
        ("pkg.mod.MyError", "exception", ["pkg.mod"]),
        ("pkg.mod.S", "type", ["pkg.mod"]),
    ],
)
def test_new_object_kinds_drop_their_name_components(
    document_object, monkeypatch, target: str, object_kind: str, calls: list[str]
) -> None:
    resolved = _count_resolver_calls(monkeypatch)

    result = document_object(
        {"pkg/mod.pyx": KINDS["mod.pyx"]}, target, object_kind=object_kind
    )

    assert resolved == calls
    assert result.module_name == "pkg.mod"
    assert _names(result)[0] == target


def test_counts_list_every_declaration_kind(document_object) -> None:
    result = document_object(KINDS, "mod.S", object_kind="type")

    assert [kind for kind, _ in result.emitted_counts] == list(DECLARATION_KINDS)
    counts = dict(result.emitted_counts)
    assert counts["struct"] == 1
    assert counts["field"] == 2
