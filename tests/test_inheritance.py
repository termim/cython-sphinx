"""Base resolution, inherited members, and docstring inheritance in the services."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from cython_sphinx_plugin.cython_core.model import ClassBase, Declaration
from cython_sphinx_plugin.services.cython_documentation_service import (
    ALL,
    MemberOptions,
    document_cython_module,
    document_cython_object,
)
from cython_sphinx_plugin.services.source_resolver import resolve_search_paths

SAME_MODULE_PYX = (
    "cdef class A:\n"
    '    """Base class."""\n'
    "    def f(self):\n"
    '        """Base f."""\n'
    "    def g(self):\n"
    '        """Base g."""\n'
    "\n"
    "cdef class B(A):\n"
    "    def g(self):\n"
    "        pass\n"
    "    def h(self):\n"
    '        """Own h."""\n'
)

TWO_BASES_PYX = (
    "class X:\n"
    "    def m(self):\n"
    '        """X.m."""\n'
    "\n"
    "class Y:\n"
    "    def m(self):\n"
    '        """Y.m."""\n'
    "    def n(self):\n"
    '        """Y.n."""\n'
    "\n"
    "class Z(X, Y):\n"
    "    def own(self):\n"
    '        """Own."""\n'
)

GEOMETRY_PXD = "cdef class Shape:\n    cpdef double area(self)\n"
GEOMETRY_PYX = (
    "cdef class Shape:\n"
    '    """A shape."""\n'
    "    cpdef double area(self):\n"
    '        """Return the area."""\n'
    "        return 0.0\n"
)
CIRCLE_PYX = (
    "from geometry cimport Shape\n"
    "\n"
    "cdef class Circle(Shape):\n"
    "    pass\n"
)


def _options(**overrides) -> MemberOptions:
    values = {
        "members": ALL,
        "undoc_members": True,
        "member_order": "bysource",
        "inherited_members": frozenset({"object"}),
    }
    values.update(overrides)
    return MemberOptions(**values)


def _members(result, class_name: str) -> list[str]:
    return [
        entry.declaration.qualified_name
        for entry in result.entries
        if entry.declaration.member_parent == class_name
    ]


def _entry(result, qualified_name: str):
    return next(
        entry for entry in result.entries
        if entry.declaration.qualified_name == qualified_name
    )


def _unresolved_base_issues(result) -> list:
    return [issue for issue in result.issues if issue.code == "unresolved-base"]


def test_same_module_base_members_are_inherited_and_overridden_by_short_name(
    document_module,
) -> None:
    result = document_module({"sample.pyx": SAME_MODULE_PYX}, options=_options())

    assert _members(result, "sample.B") == ["sample.B.g", "sample.B.h", "sample.B.f"]
    inherited = _entry(result, "sample.B.f")
    assert inherited.inherited_from == "sample.A"
    assert inherited.declaration.member_parent == "sample.B"
    assert inherited.declaration.docstring == "Base f."
    own = _entry(result, "sample.B.g")
    assert own.inherited_from is None


def test_without_inherited_members_only_own_members_are_candidates(document_module) -> None:
    result = document_module(
        {"sample.pyx": SAME_MODULE_PYX}, options=_options(inherited_members=None)
    )

    assert _members(result, "sample.B") == ["sample.B.g", "sample.B.h"]
    assert not _unresolved_base_issues(result)


def test_inherited_entries_keep_the_base_source_location(
    document_module, tmp_path: Path
) -> None:
    result = document_module({"sample.pyx": SAME_MODULE_PYX}, options=_options())

    base_f = _entry(result, "sample.A.f").declaration
    inherited_f = _entry(result, "sample.B.f").declaration
    assert inherited_f.source_path == base_f.source_path
    assert inherited_f.line == base_f.line


def test_members_of_a_base_from_another_module_are_inherited_from_its_pyx(
    document_module, tmp_path: Path
) -> None:
    result = document_module(
        {"sample.pyx": CIRCLE_PYX},
        include_files={"geometry.pxd": GEOMETRY_PXD, "geometry.pyx": GEOMETRY_PYX},
        options=_options(),
    )

    assert _members(result, "sample.Circle") == ["sample.Circle.area"]
    inherited = _entry(result, "sample.Circle.area")
    assert inherited.inherited_from == "geometry.Shape"
    assert inherited.declaration.docstring == "Return the area."
    assert inherited.declaration.source_path == (tmp_path / "include/geometry.pyx").resolve()
    assert (tmp_path / "include/geometry.pyx").resolve() in result.source_files
    assert not _unresolved_base_issues(result)
    bases = dict(result.class_bases)["sample.Circle"]
    assert [base.name for base in bases] == ["geometry.Shape"]
    assert bases[0].declaration is not None


def test_parse_diagnostics_of_a_base_module_are_not_reported(
    document_module, caplog: pytest.LogCaptureFixture
) -> None:
    broken_pyx = GEOMETRY_PYX + "\ndef broken(:\n    pass\n"
    with caplog.at_level(logging.DEBUG, logger="cython_sphinx_plugin"):
        result = document_module(
            {"sample.pyx": CIRCLE_PYX},
            include_files={"geometry.pxd": GEOMETRY_PXD, "geometry.pyx": broken_pyx},
            options=_options(),
        )

    assert not [issue for issue in result.issues if issue.severity == "error"]


def test_base_module_ambiguous_across_source_roots_is_an_unresolved_base(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first"
    second = tmp_path / "second"
    for root in (first, second):
        root.mkdir()
        (root / "geometry.pxd").write_text(GEOMETRY_PXD, encoding="utf-8")
    (first / "sample.pyx").write_text(CIRCLE_PYX, encoding="utf-8")
    search_paths = resolve_search_paths(
        [str(first), str(second)], [], project_root=tmp_path, default_source_dir=first
    )

    with_inherited = document_cython_module("sample", search_paths, options=_options())
    without = document_cython_module(
        "sample", search_paths, options=_options(inherited_members=None)
    )

    assert not [i for i in with_inherited.issues if i.severity == "error"]
    assert len(_unresolved_base_issues(with_inherited)) == 1
    assert not without.issues


def test_two_bases_are_linearized_in_base_order(document_module) -> None:
    result = document_module({"sample.pyx": TWO_BASES_PYX}, options=_options())

    assert _members(result, "sample.Z") == ["sample.Z.own", "sample.Z.m", "sample.Z.n"]
    assert _entry(result, "sample.Z.m").inherited_from == "sample.X"
    assert _entry(result, "sample.Z.m").declaration.docstring == "X.m."
    assert _entry(result, "sample.Z.n").inherited_from == "sample.Y"


@pytest.mark.parametrize(
    ("excluded", "expected"),
    [
        (frozenset({"object"}), ["sample.Z.own", "sample.Z.m", "sample.Z.n"]),
        (frozenset(), ["sample.Z.own", "sample.Z.m", "sample.Z.n"]),
        (frozenset({"Y"}), ["sample.Z.own", "sample.Z.m"]),
        (frozenset({"X"}), ["sample.Z.own"]),
        (frozenset({"sample.Y"}), ["sample.Z.own", "sample.Z.m"]),
    ],
)
def test_inherited_members_value_excludes_members_of_listed_classes(
    document_module, excluded: frozenset[str], expected: list[str]
) -> None:
    result = document_module(
        {"sample.pyx": TWO_BASES_PYX}, options=_options(inherited_members=excluded)
    )

    assert _members(result, "sample.Z") == expected


def test_alphabetical_order_mixes_own_and_inherited_members(document_module) -> None:
    result = document_module(
        {"sample.pyx": SAME_MODULE_PYX}, options=_options(member_order="alphabetical")
    )

    assert _members(result, "sample.B") == ["sample.B.f", "sample.B.g", "sample.B.h"]


def test_unresolved_base_warns_once_per_class_only_with_inherited_members(
    document_module, caplog: pytest.LogCaptureFixture
) -> None:
    source = (
        "import collections\n"
        "\n"
        "class Q(collections.OrderedDict, Exception):\n"
        '    """Q."""\n'
        "\n"
        "class R(object):\n"
        '    """R."""\n'
    )
    with_inherited = document_module({"sample.pyx": source}, options=_options())
    with caplog.at_level(logging.DEBUG, logger="cython_sphinx_plugin"):
        without = document_module(
            {"sample.pyx": source}, options=_options(inherited_members=None)
        )

    issues = _unresolved_base_issues(with_inherited)
    assert len(issues) == 1
    assert issues[0].severity == "warning"
    assert "sample.Q" in issues[0].message
    assert "collections.OrderedDict" in issues[0].message
    assert not _unresolved_base_issues(without)
    assert any(
        "unresolved" in record.getMessage().lower() and record.levelno == logging.DEBUG
        for record in caplog.records
    )


def test_unresolved_base_excluded_by_the_option_value_does_not_warn(
    document_module,
) -> None:
    source = 'class E(Exception):\n    """E."""\n'

    result = document_module(
        {"sample.pyx": source},
        options=_options(inherited_members=frozenset({"Exception"})),
    )

    assert not _unresolved_base_issues(result)


def test_blank_member_and_class_docstrings_are_inherited(document_module) -> None:
    source = (
        "class A:\n"
        '    """Base class."""\n'
        "    def g(self):\n"
        '        """Base g."""\n'
        "\n"
        "class B(A):\n"
        "    def g(self):\n"
        "        pass\n"
    )

    result = document_module({"sample.pyx": source}, options=_options())

    base_g = _entry(result, "sample.A.g")
    own_g = _entry(result, "sample.B.g")
    assert own_g.declaration.docstring == "Base g."
    assert own_g.docstring_path == base_g.declaration.source_path
    assert own_g.docstring_line == base_g.declaration.line
    assert _entry(result, "sample.B").declaration.docstring == "Base class."


def test_docstring_inheritance_can_be_disabled(document_module, tmp_path: Path) -> None:
    source = (
        "class A:\n"
        '    """Base class."""\n'
        "    def g(self):\n"
        '        """Base g."""\n'
        "\n"
        "class B(A):\n"
        "    def g(self):\n"
        "        pass\n"
    )
    files = tmp_path / "cython"
    files.mkdir()
    (files / "sample.pyx").write_text(source, encoding="utf-8")
    search_paths = resolve_search_paths(
        [str(files)], [], project_root=tmp_path, default_source_dir=files
    )

    result = document_cython_module(
        "sample", search_paths, options=_options(), inherit_docstrings=False
    )

    assert _entry(result, "sample.B.g").declaration.docstring is None
    assert _entry(result, "sample.B").declaration.docstring is None


def test_autoclass_with_inherited_members_lists_inherited_members(tmp_path: Path) -> None:
    files = tmp_path / "cython"
    files.mkdir()
    (files / "sample.pyx").write_text(SAME_MODULE_PYX, encoding="utf-8")
    search_paths = resolve_search_paths(
        [str(files)], [], project_root=tmp_path, default_source_dir=files
    )

    result = document_cython_object(
        "sample.B", search_paths, object_kind="class", options=_options()
    )

    assert _members(result, "sample.B") == ["sample.B.g", "sample.B.h", "sample.B.f"]


def test_linearize_terminates_on_a_base_cycle(tmp_path: Path) -> None:
    from cython_sphinx_plugin.services.inheritance import BaseResolver, linearize

    def make(name: str, base: str) -> Declaration:
        return Declaration(
            qualified_name=f"sample.{name}",
            kind="python_class",
            signature=f"class {name}",
            type_spelling=None,
            docstring=None,
            visibility="public",
            source_path=tmp_path / "sample.pyx",
            line=1,
            bases=(ClassBase(base, f"sample.{base}", "sample"),),
        )

    declarations = (make("A", "B"), make("B", "A"))
    search_paths = resolve_search_paths(
        [str(tmp_path)], [], project_root=tmp_path, default_source_dir=tmp_path
    )
    resolver = BaseResolver("sample", declarations, search_paths)

    order = linearize(declarations[0], resolver)

    assert [base.name for base in order] == ["sample.B"]
