"""autodoc-style member selection, skipping, and ordering in the documentation service."""

from __future__ import annotations

import pytest

from cython_sphinx_plugin.services.cython_documentation_service import (
    ALL,
    DocumentationEntry,
    MemberOptions,
    rendered_entries,
)

FILTER_PYX = (
    "def public_doc():\n"
    '    """Documented."""\n'
    "\n"
    "def public_undoc():\n"
    "    pass\n"
    "\n"
    "def _private_doc():\n"
    '    """Documented private."""\n'
    "\n"
    "def _private_undoc():\n"
    "    pass\n"
    "\n"
    "def __getattr__(name):\n"
    '    """Documented special."""\n'
    "\n"
    "def _meta_public():\n"
    '    """Shown as public.\n'
    "\n"
    '    :meta public:\n'
    '    """\n'
    "\n"
    "def meta_private():\n"
    '    """Hidden as private.\n'
    "\n"
    '    :meta private:\n'
    '    """\n'
    "\n"
    "def only_meta():\n"
    '    """:meta public:"""\n'
    "\n"
    "class Shape:\n"
    '    """A shape."""\n'
    "    def __init__(self):\n"
    '        """Create a shape."""\n'
    "    def __repr__(self):\n"
    "        return 'Shape'\n"
    "    def area(self):\n"
    '        """Return the area."""\n'
    "    def _helper(self):\n"
    '        """Private helper."""\n'
    "\n"
    "class _Hidden:\n"
    '    """A private class."""\n'
    "    def run(self):\n"
    '        """Run."""\n'
)

FILTER = {"sample.pyx": FILTER_PYX}

EXTERN = {
    "sample.pxd": 'cdef extern from "math.h":\n    double cos(double x)\n',
    "sample.pyx": "def tau():\n    \"\"\"Two pi.\"\"\"\n",
}


def _shown(result) -> set[str]:
    return {item.qualified_name.removeprefix("sample.") for item in result.declarations}


def _reasons(result) -> dict[str, str | None]:
    return {
        entry.declaration.qualified_name.removeprefix("sample."): entry.skip_reason
        for entry in result.entries
    }


def test_module_without_members_has_no_member_candidates(document_module) -> None:
    result = document_module(FILTER, options=MemberOptions())

    assert result.entries == ()
    assert result.declarations == ()
    assert result.unmatched_members == ()


def test_all_members_keep_only_documented_public_names_by_default(
    document_module,
) -> None:
    result = document_module(FILTER, options=MemberOptions(members=ALL))

    assert _shown(result) == {"public_doc", "_meta_public", "Shape", "Shape.area"}
    assert _reasons(result) == {
        "public_doc": None,
        "public_undoc": "undocumented",
        "_private_doc": "private",
        "_private_undoc": "private",
        "__getattr__": "special",
        "_meta_public": None,
        "meta_private": "private",
        "only_meta": "undocumented",
        "Shape": None,
        "Shape.__init__": "special",
        "Shape.__repr__": "special",
        "Shape.area": None,
        "Shape._helper": "private",
        "_Hidden": "private",
        "_Hidden.run": None,
    }


def test_members_of_a_skipped_class_are_not_rendered(document_module) -> None:
    result = document_module(FILTER, options=MemberOptions(members=ALL))

    assert "_Hidden.run" not in _shown(result)


def test_parent_kind_distinguishes_module_and_class_members(document_module) -> None:
    result = document_module(FILTER, options=MemberOptions(members=ALL))

    kinds = {
        entry.declaration.qualified_name.removeprefix("sample."): entry.parent_kind
        for entry in result.entries
    }
    assert kinds["public_doc"] == "module"
    assert kinds["Shape"] == "module"
    assert kinds["Shape.area"] == "class"
    assert not any(entry.is_target for entry in result.entries)


def test_undoc_members_adds_undocumented_public_names(document_module) -> None:
    result = document_module(
        FILTER, options=MemberOptions(members=ALL, undoc_members=True)
    )

    assert {"public_undoc", "only_meta"} <= _shown(result)
    assert not {"_private_undoc", "Shape.__repr__"} & _shown(result)


PUBLIC = {"public_doc", "_meta_public", "Shape", "Shape.area"}
PRIVATE_DOC = {"_private_doc", "meta_private", "Shape._helper", "_Hidden", "_Hidden.run"}


@pytest.mark.parametrize(
    ("private", "undoc", "expected"),
    [
        (ALL, False, PUBLIC | PRIVATE_DOC),
        (("_private_doc",), False, PUBLIC | {"_private_doc"}),
        (
            ALL,
            True,
            PUBLIC | PRIVATE_DOC | {"_private_undoc", "public_undoc", "only_meta"},
        ),
    ],
)
def test_private_members_need_selection_and_documentation(
    document_module, private, undoc: bool, expected: set[str]
) -> None:
    result = document_module(
        FILTER,
        options=MemberOptions(members=ALL, private_members=private, undoc_members=undoc),
    )

    assert _shown(result) == expected


@pytest.mark.parametrize(
    ("special", "expected"),
    [
        (ALL, {"__getattr__", "Shape.__init__"}),
        (("__init__",), {"Shape.__init__"}),
    ],
)
def test_special_members_need_selection_and_documentation(
    document_module, special, expected: set[str]
) -> None:
    result = document_module(
        FILTER, options=MemberOptions(members=ALL, special_members=special)
    )

    assert {name for name in _shown(result) if "__" in name} == expected
    assert _reasons(result)["Shape.__repr__"] in {"special", "undocumented"}


def test_exclude_members_wins_over_every_other_rule(document_module) -> None:
    result = document_module(
        FILTER,
        options=MemberOptions(
            members=("public_doc", "area"),
            exclude_members=frozenset({"public_doc", "area"}),
        ),
    )

    assert _shown(result) == set()
    assert _reasons(result) == {"public_doc": "excluded", "Shape.area": "excluded"}


def test_listed_members_keep_only_documented_names(document_module) -> None:
    result = document_module(
        FILTER, options=MemberOptions(members=("public_undoc", "_private_doc"))
    )

    assert _shown(result) == {"_private_doc"}
    assert _reasons(result) == {"public_undoc": "undocumented", "_private_doc": None}


def test_listed_undocumented_members_are_kept_with_undoc_members(
    document_module,
) -> None:
    result = document_module(
        FILTER,
        options=MemberOptions(members=("public_undoc",), undoc_members=True),
    )

    assert _shown(result) == {"public_undoc"}


def test_listed_class_brings_its_members_under_the_all_members_rules(
    document_module,
) -> None:
    result = document_module(FILTER, options=MemberOptions(members=("Shape",)))

    assert _shown(result) == {"Shape", "Shape.area"}
    assert _reasons(result)["Shape._helper"] == "private"


def test_unmatched_members_name_only_missing_declarations(document_module) -> None:
    result = document_module(
        FILTER, options=MemberOptions(members=("missing", "_private_undoc"))
    )

    assert result.unmatched_members == ("missing",)
    assert _reasons(result) == {"_private_undoc": "undocumented"}


@pytest.mark.parametrize(
    ("extern", "shown"),
    [(False, {"tau"}), (True, {"tau", "cos"})],
)
def test_extern_declarations_need_extern_members(
    document_module, extern: bool, shown: set[str]
) -> None:
    result = document_module(
        EXTERN,
        options=MemberOptions(members=ALL, undoc_members=True, extern_members=extern),
    )

    assert _shown(result) == shown
    if not extern:
        assert _reasons(result)["cos"] == "extern"


@pytest.mark.parametrize(
    ("target", "kind"),
    [("sample._private_undoc", "function"), ("sample._Hidden", "class")],
)
def test_explicit_targets_are_never_skipped(document_object, target: str, kind: str) -> None:
    result = document_object(FILTER, target, object_kind=kind, options=MemberOptions())

    assert [entry.declaration.qualified_name for entry in result.entries] == [target]
    entry = result.entries[0]
    assert (entry.is_target, entry.default_skip, entry.parent_kind) == (True, False, None)
    assert _shown(result) == {target.removeprefix("sample.")}


def test_class_target_members_follow_the_member_rules(document_object) -> None:
    result = document_object(
        FILTER, "sample.Shape", object_kind="class", options=MemberOptions(members=ALL)
    )

    assert _shown(result) == {"Shape", "Shape.area"}
    assert _reasons(result) == {
        "Shape": None,
        "Shape.__init__": "special",
        "Shape.__repr__": "special",
        "Shape.area": None,
        "Shape._helper": "private",
    }
    assert {entry.parent_kind for entry in result.entries[1:]} == {"class"}


def test_rendered_entries_consults_the_predicate_only_for_reachable_entries(
    document_module,
) -> None:
    result = document_module(FILTER, options=MemberOptions(members=ALL))
    consulted: list[str] = []

    def skip(entry: DocumentationEntry) -> bool:
        consulted.append(entry.declaration.qualified_name)
        return entry.declaration.qualified_name == "sample.Shape"

    kept = rendered_entries(result.entries, skip)

    names = [entry.declaration.qualified_name for entry in kept]
    assert "sample.Shape" not in names
    assert not any(name.startswith("sample.Shape.") for name in names)
    assert not any(name.startswith("sample.Shape.") for name in consulted)
    assert "sample._Hidden.run" in names


# --- Member order --------------------------------------------------------------------

ORDER_PYX = (
    "def zeta():\n"
    '    """Z."""\n'
    "\n"
    "class Beta:\n"
    '    """B."""\n'
    "    def omega(self):\n"
    '        """O."""\n'
    "    def alpha(self):\n"
    '        """A."""\n'
    "    class Inner:\n"
    '        """I."""\n'
    "        def zz(self):\n"
    '            """Z."""\n'
    "        def aa(self):\n"
    '            """A."""\n'
    "\n"
    "def Aaa():\n"
    '    """Upper-case function name."""\n'
    "\n"
    "cdef class Gamma:\n"
    '    """G."""\n'
    "    cdef public int size\n"
    "    cpdef int zoom(self):\n"
    '        """Zoom."""\n'
    "        return 0\n"
    "\n"
    "class Alpha:\n"
    '    """A."""\n'
)

ORDER = {"sample.pyx": ORDER_PYX}


def _order(result) -> list[str]:
    return [
        entry.declaration.qualified_name.removeprefix("sample.")
        for entry in result.entries
    ]


@pytest.mark.parametrize(
    ("order", "expected"),
    [
        (
            "alphabetical",
            [
                "Aaa",
                "Alpha",
                "Beta",
                "Beta.Inner",
                "Beta.Inner.aa",
                "Beta.Inner.zz",
                "Beta.alpha",
                "Beta.omega",
                "Gamma",
                "Gamma.size",
                "Gamma.zoom",
                "zeta",
            ],
        ),
        (
            "groupwise",
            [
                "Alpha",
                "Beta",
                "Beta.Inner",
                "Beta.Inner.aa",
                "Beta.Inner.zz",
                "Beta.alpha",
                "Beta.omega",
                "Gamma",
                "Gamma.zoom",
                "Gamma.size",
                "Aaa",
                "zeta",
            ],
        ),
    ],
)
def test_member_order_sorts_each_level_and_keeps_members_with_their_class(
    document_module, order: str, expected: list[str]
) -> None:
    result = document_module(
        ORDER,
        options=MemberOptions(members=ALL, undoc_members=True, member_order=order),
    )

    shown = [item.qualified_name.removeprefix("sample.") for item in result.declarations]
    assert shown == expected


def test_bysource_order_follows_source_lines_per_level(document_module) -> None:
    result = document_module(
        ORDER,
        options=MemberOptions(members=ALL, undoc_members=True, member_order="bysource"),
    )

    top_level = [
        entry.declaration for entry in result.entries if entry.parent_kind == "module"
    ]
    assert [item.qualified_name.removeprefix("sample.") for item in top_level] == [
        "zeta",
        "Beta",
        "Aaa",
        "Gamma",
        "Alpha",
    ]
    beta = [
        entry.declaration.qualified_name.removeprefix("sample.")
        for entry in result.entries
        if entry.declaration.member_parent == "sample.Beta"
    ]
    assert beta == ["Beta.omega", "Beta.alpha", "Beta.Inner"]
    names = _order(result)
    assert names.index("Beta.Inner.zz") == names.index("Beta.Inner") + 1


def test_class_target_stays_first_and_its_members_are_ordered(document_object) -> None:
    result = document_object(
        ORDER,
        "sample.Beta",
        object_kind="class",
        options=MemberOptions(members=ALL, member_order="alphabetical"),
    )

    assert _order(result) == ["Beta", "Beta.Inner", "Beta.alpha", "Beta.omega"]


# --- New declaration kinds -----------------------------------------------------

KINDS_PYX = (
    "class E(Exception):\n"
    '    """E."""\n'
    "\n"
    "class K:\n"
    '    """K."""\n'
    "\n"
    "#: S.\n"
    "cdef struct S:\n"
    "    int x\n"
    "\n"
    "cdef enum En:\n"
    '    """En."""\n'
    "    ONE\n"
    "\n"
    "#: T.\n"
    "ctypedef int T\n"
    "\n"
    "def f():\n"
    '    """f."""\n'
    "\n"
    "#: v.\n"
    "cdef int v\n"
    "\n"
    "cdef class C:\n"
    '    """C."""\n'
    "    #: a.\n"
    "    cdef public int a\n"
    "\n"
    "    @property\n"
    "    def p(self):\n"
    '        """p."""\n'
    "        return 1\n"
    "\n"
    "    def m(self):\n"
    '        """m."""\n'
)

C_TYPES_PYX = (
    "#: A point.\n"
    "cdef struct Point:\n"
    "    double x\n"
    "    double y\n"
    "\n"
    "cdef enum Color:\n"
    '    """Colors."""\n'
    "    RED\n"
    "    GREEN\n"
)


def _level(result, parent: str | None) -> list[str]:
    return [
        entry.declaration.qualified_name.removeprefix("sample.")
        for entry in result.entries
        if entry.declaration.member_parent == parent
    ]


def test_groupwise_order_uses_autodoc_ranks_for_new_kinds(document_module) -> None:
    result = document_module(
        {"sample.pyx": KINDS_PYX},
        options=MemberOptions(members=ALL, member_order="groupwise"),
    )

    assert _level(result, None) == ["E", "C", "En", "K", "S", "T", "f", "v"]
    assert _level(result, "sample.C") == ["C.m", "C.a", "C.p"]


def test_members_of_a_c_type_are_kept_without_docstrings(document_module) -> None:
    result = document_module(
        {"sample.pyx": C_TYPES_PYX},
        options=MemberOptions(members=ALL, undoc_members=False),
    )

    members = ("Point.x", "Point.y", "Color.RED", "Color.GREEN")
    entries = {
        entry.declaration.qualified_name.removeprefix("sample."): entry
        for entry in result.entries
    }
    for name in members:
        assert entries[name].default_skip is False, name
        assert entries[name].parent_kind == "class", name
    assert set(members) <= _shown(result)


def test_c_type_members_respect_exclude_members(document_module) -> None:
    result = document_module(
        {"sample.pyx": C_TYPES_PYX},
        options=MemberOptions(members=ALL, exclude_members=frozenset({"y"})),
    )

    assert _reasons(result)["Point.y"] == "excluded"
    assert "Point.y" not in _shown(result)
    assert "Point.x" in _shown(result)


def test_undocumented_c_type_is_skipped_with_its_members(document_module) -> None:
    result = document_module(
        {"sample.pyx": "cdef struct Bare:\n    int a\n    int b\n"},
        options=MemberOptions(members=ALL, undoc_members=False),
    )

    assert _reasons(result)["Bare"] == "undocumented"
    assert _shown(result) == set()


def test_listing_a_struct_selects_its_fields(document_module) -> None:
    result = document_module(
        {"sample.pyx": C_TYPES_PYX},
        options=MemberOptions(members=("Point",)),
    )

    assert _shown(result) == {"Point", "Point.x", "Point.y"}


def test_anonymous_enum_values_are_module_members(document_module) -> None:
    result = document_module(
        {
            "sample.pyx": (
                "#: v.\n"
                "cdef int v\n"
                "\n"
                "cdef enum:\n"
                "    A  #: A.\n"
                "    B\n"
                "\n"
                "def f():\n"
                '    """f."""\n'
            )
        },
        options=MemberOptions(members=ALL, member_order="groupwise"),
    )

    assert _reasons(result)["B"] == "undocumented"
    assert _reasons(result)["A"] is None
    shown = [item.qualified_name.removeprefix("sample.") for item in result.declarations]
    assert shown == ["f", "A", "v"]


def test_c_type_members_keep_source_order_in_alphabetical_order(document_module) -> None:
    # A C type documents its fields and values as part of its definition.
    source = (
        "#: S.\n"
        "cdef struct S:\n"
        "    int zeta\n"
        "    int alpha\n"
        "\n"
        "cpdef enum Color:\n"
        '    """Colors."""\n'
        "    RED = 1\n"
        "    GREEN\n"
        "\n"
        "cdef class K:\n"
        '    """K."""\n'
        "    def zz(self):\n"
        '        """zz."""\n'
        "    def aa(self):\n"
        '        """aa."""\n'
    )
    result = document_module(
        {"sample.pyx": source},
        options=MemberOptions(members=ALL, undoc_members=True, member_order="alphabetical"),
    )

    assert _level(result, "sample.S") == ["S.zeta", "S.alpha"]
    assert _level(result, "sample.Color") == ["Color.RED", "Color.GREEN"]
    assert _level(result, "sample.K") == ["K.aa", "K.zz"]
