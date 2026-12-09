"""Service tests: ``__all__``, ``ignore-module-all`` and imported members."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from cython_sphinx_plugin.cython_core.model import Declaration
from cython_sphinx_plugin.services.cython_documentation_service import (
    ALL,
    MemberOptions,
    hides_value,
    rendered_entries,
)

OPTIONS = MemberOptions(members=ALL, member_order="bysource")

GEO_PXD = "cdef class Shape:\n    cpdef double area(self)\n\ncdef int helper(int x)\n"
GEO_PYX = (
    "cdef class Shape:\n"
    '    """A shape."""\n'
    "\n"
    "    cpdef double area(self):\n"
    '        """The area."""\n'
    "        return 0.0\n"
    "\n"
    "cdef int helper(int x):\n"
    '    """Help."""\n'
    "    return x\n"
)
BASE_PYX = 'from geo import Shape\n\ndef tool():\n    """A tool."""\n'

USER_MEMBERS = (
    "def a():\n"
    '    """A."""\n'
    "\n"
    "def b():\n"
    '    """B."""\n'
    "\n"
    "class C:\n"
    '    """C."""\n'
    "\n"
    "cpdef int d():\n"
    '    """D."""\n'
    "    return 0\n"
    "\n"
    "cdef int e(int x):\n"
    '    """E."""\n'
    "    return x\n"
    "\n"
    "#: Mode.\n"
    "cpdef enum Mode:\n"
    "    FAST\n"
    "\n"
    "#: A point.\n"
    "cdef struct Pt:\n"
    "    double x\n"
)
USER_IMPORTS = (
    "from geo cimport Shape, helper as h\n"
    "from base import tool\n"
    "from libc.math cimport sqrt\n"
    "import geo as g\n"
    "\n"
    "def own():\n"
    '    """Own."""\n'
)


def _document(document_module, user_pyx: str, *, module_name: str = "user", **options):
    """Document ``user`` (or ``module_name``) next to the ``geo`` and ``base`` modules."""
    files = {
        "geo.pxd": GEO_PXD,
        "geo.pyx": GEO_PYX,
        "base.pyx": BASE_PYX,
        f"{module_name}.pyx": user_pyx,
    }
    return document_module(
        files, module_name=module_name, options=replace(OPTIONS, **options)
    )


def _rendered(documentation) -> list[str]:
    kept = rendered_entries(documentation.entries, lambda entry: entry.default_skip)
    return [entry.declaration.qualified_name for entry in kept]


def _top_level(documentation) -> list[str]:
    kept = rendered_entries(documentation.entries, lambda entry: entry.default_skip)
    return [
        entry.declaration.qualified_name
        for entry in kept
        if entry.declaration.member_parent is None
    ]


def _entry(documentation, name: str):
    return next(
        entry
        for entry in documentation.entries
        if entry.declaration.qualified_name == name
    )


# --- __all__ ------------------------------------------------------------------


def test_all_limits_python_visible_members(document_module) -> None:
    documentation = _document(
        document_module, '__all__ = ["b", "C"]\n\n' + USER_MEMBERS
    )

    assert _top_level(documentation) == ["user.b", "user.C", "user.e", "user.Pt"]


def test_all_skips_with_a_reason(document_module) -> None:
    documentation = _document(
        document_module, '__all__ = ["b", "C"]\n\n' + USER_MEMBERS
    )

    entry = _entry(documentation, "user.a")
    assert entry.default_skip is True
    assert entry.skip_reason == "not-in-all"


def test_cpdef_enum_follows_all(document_module) -> None:
    documentation = _document(document_module, '__all__ = ["Mode"]\n\n' + USER_MEMBERS)

    rendered = _rendered(documentation)
    assert "user.Mode" in rendered
    assert "user.Mode.FAST" in rendered
    assert "user.a" not in rendered


def test_ignore_module_all_documents_everything(document_module) -> None:
    documentation = _document(
        document_module,
        '__all__ = ["b", "C"]\n\n' + USER_MEMBERS,
        ignore_module_all=True,
    )

    assert _top_level(documentation) == [
        "user.a",
        "user.b",
        "user.C",
        "user.d",
        "user.e",
        "user.Mode",
        "user.Pt",
    ]


def test_all_orders_bysource(document_module) -> None:
    documentation = _document(
        document_module, '__all__ = ["C", "b"]\n\n' + USER_MEMBERS
    )

    assert _top_level(documentation) == ["user.C", "user.b", "user.e", "user.Pt"]


def test_all_order_applies_to_explicit_members(document_module) -> None:
    documentation = _document(
        document_module, '__all__ = ["C", "b"]\n\n' + USER_MEMBERS, members=("b", "C")
    )

    assert _top_level(documentation) == ["user.C", "user.b"]


def test_explicit_members_ignore_all_for_selection(document_module) -> None:
    documentation = _document(
        document_module, '__all__ = ["b"]\n\n' + USER_MEMBERS, members=("a",)
    )

    assert _top_level(documentation) == ["user.a"]


def test_alphabetical_order_ignores_all(document_module) -> None:
    documentation = _document(
        document_module,
        '__all__ = ["C", "b"]\n\n' + USER_MEMBERS,
        member_order="alphabetical",
    )

    assert _top_level(documentation) == ["user.C", "user.Pt", "user.b", "user.e"]


def test_private_name_in_all_needs_private_members(document_module) -> None:
    source = '__all__ = ["_p"]\n\ndef _p():\n    """P."""\n'

    assert "user._p" not in _rendered(_document(document_module, source))
    assert "user._p" in _rendered(
        _document(document_module, source, private_members=ALL)
    )


def test_unknown_name_in_all_is_dropped(document_module) -> None:
    documentation = _document(
        document_module, '__all__ = ["b", "missing"]\n\n' + USER_MEMBERS
    )

    assert "user.b" in _top_level(documentation)
    assert documentation.unmatched_members == ()
    assert not [
        issue
        for issue in documentation.issues
        if getattr(issue, "code", "") == "unsupported-module-all"
    ]


def test_unsupported_all_documents_everything(document_module) -> None:
    documentation = _document(
        document_module, '__all__ = ["b"]\n__all__ += ["a"]\n\n' + USER_MEMBERS
    )

    assert _top_level(documentation) == [
        "user.a",
        "user.b",
        "user.C",
        "user.d",
        "user.e",
        "user.Mode",
        "user.Pt",
    ]
    assert [
        issue.code
        for issue in documentation.issues
        if issue.code == "unsupported-module-all"
    ] == ["unsupported-module-all"]


# --- Imported members ---------------------------------------------------------


def test_imports_are_not_members_by_default(document_module) -> None:
    rendered = _rendered(_document(document_module, USER_IMPORTS))

    for name in ("user.Shape", "user.h", "user.tool"):
        assert name not in rendered


def test_imported_members_documents_project_imports(document_module) -> None:
    documentation = _document(document_module, USER_IMPORTS, imported_members=True)

    assert _rendered(documentation) == [
        "user.own",
        "user.Shape",
        "user.Shape.area",
        "user.h",
        "user.tool",
    ]
    declarations = {item.qualified_name: item for item in documentation.declarations}
    area = declarations["user.Shape.area"]
    assert area.member_parent == "user.Shape"
    assert area.source_path.stem == "geo"
    assert declarations["user.Shape"].member_parent is None
    assert "helper" in (declarations["user.h"].signature or "")


def test_imported_name_in_all_is_documented(document_module) -> None:
    documentation = _document(document_module, '__all__ = ["tool"]\n' + USER_IMPORTS)

    assert "user.tool" in _rendered(documentation)
    assert "user.h" not in _rendered(documentation)


def test_explicit_member_can_name_an_import(document_module) -> None:
    documentation = _document(document_module, USER_IMPORTS, members=("h",))

    assert _rendered(documentation) == ["user.h"]
    assert documentation.unmatched_members == ()


def test_reexport_chain_is_followed(document_module) -> None:
    documentation = _document(
        document_module, "from base import Shape\n", imported_members=True
    )

    declarations = {item.qualified_name: item for item in documentation.declarations}
    assert "user.Shape" in declarations
    assert declarations["user.Shape"].source_path.stem == "geo"


def test_import_cycle_stops(document_module) -> None:
    files = {"x.pyx": "from y import n\n", "y.pyx": "from x import n\n"}
    documentation = document_module(
        files, module_name="x", options=replace(OPTIONS, imported_members=True)
    )

    assert "x.n" not in _rendered(documentation)


def test_own_declaration_wins_over_import(document_module) -> None:
    documentation = _document(
        document_module,
        'from base import tool\n\ndef tool():\n    """Own tool."""\n',
        imported_members=True,
    )

    tools = [item for item in documentation.declarations if item.qualified_name == "user.tool"]
    assert len(tools) == 1
    assert tools[0].source_path.name == "user.pyx"


def test_imported_sources_are_dependencies(document_module) -> None:
    documentation = _document(document_module, USER_IMPORTS, imported_members=True)

    names = {path.name for path in documentation.source_files}
    assert {"geo.pxd", "base.pyx"} <= names


def test_hides_value() -> None:
    declaration = Declaration(
        qualified_name="m.x",
        kind="variable",
        signature="cdef int x",
        type_spelling="int",
        docstring="The value.\n\n:meta hide-value:",
        visibility="private",
        source_path=Path("m.pyx"),
        line=1,
    )

    assert hides_value(declaration) is True
    assert hides_value(replace(declaration, docstring="The value.")) is False
    assert hides_value(replace(declaration, docstring=None)) is False
