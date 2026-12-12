"""Parser coverage for properties, C types, module variables, and exceptions."""

from __future__ import annotations

from pathlib import Path

import pytest

from cython_sphinx_plugin.cython_core import DECLARATION_KINDS, Declaration


def _by_name(result) -> dict[str, Declaration]:
    """Index declarations by qualified name, failing on duplicate names."""
    names = [item.qualified_name for item in result.declarations]
    assert len(names) == len(set(names)), f"duplicate declarations: {names}"
    return {item.qualified_name: item for item in result.declarations}


def _document(document_module, files, **options):
    """Document module ``mod`` with private, special, and undocumented members."""
    options.setdefault("include_private", True)
    return document_module(files, module_name="mod", **options)


SOURCE_SUFFIXES = pytest.mark.parametrize("suffix", ["pxd", "pyx"])


# --- Module variables ---------------------------------------------------------


@SOURCE_SUFFIXES
def test_module_cdef_variable_is_a_variable(document_module, suffix: str) -> None:
    result = _document(
        document_module,
        {f"mod.{suffix}": "cdef int counter\ncdef public double ratio\n"},
    )

    declarations = _by_name(result)
    counter = declarations["mod.counter"]
    assert counter.kind == "variable"
    assert counter.signature == "cdef int counter"
    assert counter.type_spelling == "int"
    assert counter.signature_key == ("int",)
    assert counter.member_parent is None
    assert counter.line == 1
    ratio = declarations["mod.ratio"]
    assert ratio.signature == "cdef public double ratio"
    assert ratio.visibility == "public"
    assert ratio.line == 2


@SOURCE_SUFFIXES
def test_object_typed_variables_are_spelled_as_written(
    document_module, suffix: str
) -> None:
    result = _document(
        document_module,
        {
            f"mod.{suffix}": (
                "cdef object anything\n"
                "cdef tuple names\n"
                "cdef dict table\n"
                "cdef bytes raw\n"
                "cdef bint flag\n"
                "cdef int[:] view\n"
            )
        },
    )

    declarations = _by_name(result)
    anything = declarations["mod.anything"]
    assert anything.signature == "cdef object anything"
    assert anything.type_spelling == "object"
    names = declarations["mod.names"]
    assert names.signature == "cdef tuple names"
    assert names.type_spelling == "tuple"
    assert names.signature_key == ("tuple",)
    assert names.untyped_signature == "cdef names"
    assert declarations["mod.table"].signature == "cdef dict table"
    assert declarations["mod.raw"].signature == "cdef bytes raw"
    # C types keep their spelling: ``bint`` is not shown as ``bool``.
    assert declarations["mod.flag"].signature == "cdef bint flag"
    assert declarations["mod.view"].signature == "cdef int[:] view"


def test_python_global_is_a_python_variable(document_module) -> None:
    result = _document(document_module, {"mod.pyx": "x = 5\ncdef int counter\n"})

    declarations = _by_name(result)
    x = declarations["mod.x"]
    assert (x.kind, x.signature, x.signature_key) == ("variable", "x = 5", ("python",))
    assert declarations["mod.counter"].signature.startswith("cdef int")


def test_extern_variable_has_extern_visibility(document_module) -> None:
    result = _document(
        document_module,
        {"mod.pxd": 'cdef extern from "h.h":\n    int errno_value\n'},
        include_extern=True,
    )

    variable = _by_name(result)["mod.errno_value"]
    assert variable.kind == "variable"
    assert variable.visibility == "extern"
    assert variable.signature.startswith("cdef extern ")


# --- Structs and unions -------------------------------------------------------


@SOURCE_SUFFIXES
def test_struct_and_its_fields(document_module, suffix: str) -> None:
    result = _document(
        document_module,
        {f"mod.{suffix}": "cdef struct Point:\n    double x\n    double y\n"},
    )

    declarations = _by_name(result)
    point = declarations["mod.Point"]
    assert point.kind == "struct"
    assert point.signature == "cdef struct Point"
    assert point.docstring is None
    assert point.line == 1
    for name, line in (("x", 2), ("y", 3)):
        field = declarations[f"mod.Point.{name}"]
        assert field.kind == "field"
        assert field.member_parent == "mod.Point"
        assert field.signature == f"double {name}"
        assert field.line == line


@SOURCE_SUFFIXES
def test_extension_type_attributes_are_spelled_as_written(
    document_module, suffix: str
) -> None:
    result = _document(
        document_module,
        {
            f"mod.{suffix}": (
                "ctypedef unsigned char BYTE\n"
                "\n"
                "cdef struct node:\n"
                "    node *next\n"
                "    BYTE *value\n"
                "    const char *name\n"
                "\n"
                "cdef class C:\n"
                "    cdef public tuple names\n"
                "    cdef readonly object obj\n"
                "    cdef C other\n"
                "    cdef list items\n"
                "    cdef node *head\n"
                "    cdef bint ok\n"
                "    cdef readonly untyped\n"
                "    cdef public int[:] mv\n"
            )
        },
    )

    declarations = _by_name(result)
    signatures = {
        name: declarations[f"mod.{name}"].signature
        for name in (
            "C.names",
            "C.obj",
            "C.other",
            "C.items",
            "C.head",
            "C.ok",
            "C.untyped",
            "C.mv",
            "node.next",
            "node.value",
            "node.name",
        )
    }
    assert signatures == {
        "C.names": "tuple names",
        "C.obj": "object obj",
        "C.other": "C other",
        "C.items": "list items",
        "C.head": "node * head",
        "C.ok": "bint ok",
        # An untyped attribute is a Python object.
        "C.untyped": "object untyped",
        "C.mv": "int[:] mv",
        "node.next": "node * next",
        "node.value": "BYTE * value",
        "node.name": "const char * name",
    }
    names = declarations["mod.C.names"]
    assert names.type_spelling == "tuple"
    assert names.signature_key == ("tuple",)


def test_ctypedef_and_packed_structs(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pxd": (
                "ctypedef struct TS:\n"
                "    int a\n"
                "cdef packed struct P:\n"
                "    char c\n"
            )
        },
    )

    declarations = _by_name(result)
    assert declarations["mod.TS"].kind == "struct"
    assert declarations["mod.TS"].signature == "ctypedef struct TS"
    assert declarations["mod.P"].signature == "cdef packed struct P"


def test_union_is_a_union(document_module) -> None:
    result = _document(
        document_module, {"mod.pxd": "cdef union U:\n    int i\n    double d\n"}
    )

    declarations = _by_name(result)
    assert declarations["mod.U"].kind == "union"
    assert declarations["mod.U"].signature == "cdef union U"
    assert declarations["mod.U.i"].member_parent == "mod.U"


# --- Enums --------------------------------------------------------------------


@SOURCE_SUFFIXES
def test_enum_and_its_values(document_module, suffix: str) -> None:
    result = _document(
        document_module,
        {
            f"mod.{suffix}": (
                "cdef enum Color:\n"
                '    """Colors."""\n'
                "    RED = 1\n"
                "    GREEN\n"
            )
        },
    )

    declarations = _by_name(result)
    color = declarations["mod.Color"]
    assert color.kind == "enum"
    assert color.signature == "cdef enum Color"
    assert color.docstring == "Colors."
    red = declarations["mod.Color.RED"]
    assert red.kind == "enumerator"
    assert red.member_parent == "mod.Color"
    assert red.signature == "RED = 1"
    assert red.line == 3
    green = declarations["mod.Color.GREEN"]
    assert green.signature in ("GREEN = 2", "GREEN")
    assert green.line == 4


@SOURCE_SUFFIXES
def test_cpdef_enum_keeps_its_keyword(document_module, suffix: str) -> None:
    result = _document(
        document_module, {f"mod.{suffix}": "cpdef enum Mode:\n    FAST\n    SLOW\n"}
    )

    declarations = _by_name(result)
    assert declarations["mod.Mode"].kind == "enum"
    assert declarations["mod.Mode"].signature == "cpdef enum Mode"
    assert declarations["mod.Mode.FAST"].kind == "enumerator"


def test_ctypedef_enum(document_module) -> None:
    result = _document(document_module, {"mod.pxd": "ctypedef enum Flag:\n    ON\n"})

    assert _by_name(result)["mod.Flag"].signature == "ctypedef enum Flag"


def test_anonymous_enum_values_belong_to_the_module(document_module) -> None:
    result = _document(document_module, {"mod.pxd": "cdef enum:\n    A\n    B\n"})

    declarations = _by_name(result)
    assert not [item for item in declarations.values() if item.kind == "enum"]
    for name in ("mod.A", "mod.B"):
        assert declarations[name].kind == "enumerator"
        assert declarations[name].member_parent is None


# --- ctypedefs ----------------------------------------------------------------


def test_ctypedef_alias(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pxd": (
                "ctypedef unsigned long Size\n"
                "cdef struct Point:\n"
                "    double x\n"
                "ctypedef Point Pt2\n"
            )
        },
    )

    declarations = _by_name(result)
    size = declarations["mod.Size"]
    assert size.kind == "ctypedef"
    assert size.signature == "ctypedef unsigned long Size"
    alias = declarations["mod.Pt2"]
    assert alias.kind == "ctypedef"
    assert alias.signature.startswith("ctypedef ")
    assert alias.signature.endswith(" Pt2")


def test_fused_type_is_a_ctypedef_declaration(document_module) -> None:
    result = _document(
        document_module,
        {"mod.pxd": "ctypedef fused number:\n    int\n    double\n"},
    )

    number = _by_name(result)["mod.number"]
    assert (number.kind, number.signature, number.value) == (
        "ctypedef",
        "ctypedef fused number",
        "int, double",
    )


def test_c_tuple_helpers_are_not_declarations(document_module) -> None:
    result = _document(
        document_module,
        {"mod.pyx": "cdef (int, int) pair = (1, 2)\n"},
    )

    names = list(_by_name(result))
    assert not [name for name in names if "__pyx_" in name], names
    assert "mod.pair" in names


# --- Doc comments -------------------------------------------------------------


def test_doc_comments_document_c_declarations(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pxd": (
                "#: Count.\n"
                "cdef int counter\n"
                "cdef struct Point:\n"
                "    double x  #: The x.\n"
                "cdef enum Color:\n"
                "    RED = 1  #: Red.\n"
                "#: Size type.\n"
                "ctypedef unsigned long Size\n"
            )
        },
    )

    declarations = _by_name(result)
    assert declarations["mod.counter"].docstring == "Count."
    assert declarations["mod.Point.x"].docstring == "The x."
    assert declarations["mod.Color.RED"].docstring == "Red."
    assert declarations["mod.Size"].docstring == "Size type."


def test_cdef_class_attribute_docstring_wins_over_a_doc_comment(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pyx": (
                "cdef class Ext:\n"
                "    #: From comment.\n"
                "    cdef public int documented\n"
                '    """From docstring."""\n'
                "    #: Only comment.\n"
                "    cdef public int commented\n"
            )
        },
    )

    declarations = _by_name(result)
    assert declarations["mod.Ext.documented"].docstring == "From docstring."
    assert declarations["mod.Ext.commented"].docstring == "Only comment."


def test_enum_docstring_wins_over_a_doc_comment(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pxd": (
                "#: From comment.\n"
                "cdef enum Color:\n"
                '    """From docstring."""\n'
                "    RED\n"
            )
        },
    )

    assert _by_name(result)["mod.Color"].docstring == "From docstring."


def test_doc_comment_records_where_its_text_starts(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pxd": (
                "#: First.\n"
                "#: Second.\n"
                "cdef int counter\n"
                "cdef int beside  #: Beside.\n"
                "cdef enum Color:\n"
                '    """Colors."""\n'
                "    RED\n"
            )
        },
    )

    declarations = _by_name(result)
    assert declarations["mod.counter"].docstring == "First.\nSecond."
    assert declarations["mod.counter"].docstring_line == 1
    assert declarations["mod.beside"].docstring_line == 4
    assert declarations["mod.Color"].docstring_line is None


# --- Pairing ------------------------------------------------------------------


def test_paired_variable_is_documented_once_from_the_pxd(
    document_module, tmp_path: Path
) -> None:
    result = _document(
        document_module,
        {"mod.pxd": "cdef int counter\n", "mod.pyx": "cdef int counter = 3\n"},
    )

    variables = [item for item in result.declarations if item.kind == "variable"]
    assert [item.qualified_name for item in variables] == ["mod.counter"]
    assert variables[0].source_path == (tmp_path / "cython/mod.pxd").resolve()


def test_pyx_only_c_declarations_are_private_when_a_pxd_exists(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pxd": "cdef int counter\n",
            "mod.pyx": (
                "cdef int counter = 3\n"
                "cdef struct Local:\n"
                "    int a\n"
                "cdef int hidden\n"
            ),
        },
    )

    names = list(_by_name(result))
    assert "mod.Local" not in names
    assert "mod.Local.a" not in names
    assert "mod.hidden" not in names


def test_pxd_types_are_documented_once_when_paired(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pxd": (
                "cdef struct Point:\n"
                "    double x\n"
                "cdef enum Color:\n"
                "    RED\n"
                "ctypedef unsigned long Size\n"
            ),
            "mod.pyx": "cdef Point origin\n",
        },
    )

    declarations = _by_name(result)
    for name in ("mod.Point", "mod.Point.x", "mod.Color", "mod.Color.RED", "mod.Size"):
        assert name in declarations, name


# --- Counts -------------------------------------------------------------------


def test_parser_counts_every_declaration_kind(tmp_path: Path) -> None:
    from cython_sphinx_plugin.cython_core import parse_module_sources
    from cython_sphinx_plugin.services.source_resolver import ModuleSources

    pxd = tmp_path / "mod.pxd"
    pxd.write_text(
        "cdef int counter\n"
        "cdef struct Point:\n"
        "    double x\n"
        "cdef enum Color:\n"
        "    RED\n"
        "ctypedef unsigned long Size\n",
        encoding="utf-8",
    )

    result = parse_module_sources(ModuleSources("mod", tmp_path, pxd, None))

    counts = dict(result.declaration_counts)
    assert set(counts) == set(DECLARATION_KINDS)
    assert {kind: count for kind, count in counts.items() if count} == {
        "variable": 1,
        "struct": 1,
        "field": 1,
        "enum": 1,
        "enumerator": 1,
        "ctypedef": 1,
    }


# --- Properties ---------------------------------------------------------------


def _no_accessor_functions(declarations: dict[str, Declaration]) -> None:
    accessors = [
        name
        for name in declarations
        if name.endswith((".__get__", ".__set__", ".__del__"))
    ]
    assert not accessors, accessors


def test_cdef_class_properties(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pyx": (
                "cdef class Ext:\n"
                "    cdef public double pub\n"
                "    cdef readonly int ro\n"
                "\n"
                "    @property\n"
                "    def dp(self) -> int:\n"
                '        """dp doc"""\n'
                "        return 1\n"
                "\n"
                "    @dp.setter\n"
                "    def dp(self, value):\n"
                '        """setter doc"""\n'
                "\n"
                "    @dp.deleter\n"
                "    def dp(self):\n"
                "        pass\n"
                "\n"
                "    property legacy:\n"
                '        """legacy doc"""\n'
                "        def __get__(self):\n"
                "            return 2\n"
            )
        },
    )

    declarations = _by_name(result)
    dp = declarations["mod.Ext.dp"]
    assert dp.kind == "property"
    assert dp.member_parent == "mod.Ext"
    assert dp.signature == "property dp: int"
    assert dp.docstring == "dp doc"
    # A decorated method is located at its ``def``, where its docstring follows.
    assert dp.line == 6
    legacy = declarations["mod.Ext.legacy"]
    assert legacy.kind == "property"
    assert legacy.signature == "property legacy"
    assert legacy.docstring == "legacy doc"
    assert declarations["mod.Ext.pub"].kind == "field"
    assert declarations["mod.Ext.ro"].kind == "field"
    _no_accessor_functions(declarations)


def test_pyx_property_of_a_pxd_class_is_kept(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pxd": "cdef class Ext:\n    cdef public double pub\n",
            "mod.pyx": (
                "cdef class Ext:\n"
                "    @property\n"
                "    def area(self):\n"
                '        """The area."""\n'
                "        return self.pub\n"
            ),
        },
    )

    declarations = _by_name(result)
    assert declarations["mod.Ext.area"].kind == "property"
    assert declarations["mod.Ext.area"].docstring == "The area."
    _no_accessor_functions(declarations)


def test_python_class_properties(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pyx": (
                "import functools\n"
                "\n"
                "class Plain:\n"
                "    @property\n"
                "    def p(self) -> str:\n"
                '        """p doc"""\n'
                "        return ''\n"
                "\n"
                "    @p.setter\n"
                "    def p(self, value):\n"
                "        pass\n"
                "\n"
                "    @functools.cached_property\n"
                "    def c(self):\n"
                "        return 1\n"
                "\n"
                "    @staticmethod\n"
                "    def s():\n"
                "        pass\n"
            )
        },
    )

    declarations = [item for item in result.declarations if item.member_parent == "mod.Plain"]
    kinds = [(item.qualified_name, item.kind) for item in declarations]
    assert kinds.count(("mod.Plain.p", "property")) == 1, kinds
    assert ("mod.Plain.c", "property") in kinds
    assert ("mod.Plain.s", "function") in kinds
    assert not [name for name, kind in kinds if kind == "function" and name != "mod.Plain.s"]
    p = next(item for item in declarations if item.qualified_name == "mod.Plain.p")
    assert p.signature == "property p: str"
    assert p.docstring == "p doc"


# --- Exceptions ---------------------------------------------------------------


def test_python_exception_classes(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pyx": (
                "import builtins\n"
                "\n"
                "class MyError(ValueError):\n"
                '    """Mine."""\n'
                "\n"
                "class SubError(MyError):\n"
                "    pass\n"
                "\n"
                "class Plain(object):\n"
                "    pass\n"
                "\n"
                "class Wrapped(builtins.KeyError):\n"
                "    pass\n"
                "\n"
                "class Outer:\n"
                "    class Inner(RuntimeError):\n"
                "        pass\n"
            )
        },
    )

    declarations = _by_name(result)
    my_error = declarations["mod.MyError"]
    assert my_error.kind == "exception"
    assert my_error.signature == "class MyError"
    assert my_error.bases[0].spelling == "ValueError"
    assert declarations["mod.SubError"].kind == "exception"
    assert declarations["mod.Plain"].kind == "python_class"
    assert declarations["mod.Wrapped"].kind == "exception"
    assert declarations["mod.Outer"].kind == "python_class"
    assert declarations["mod.Outer.Inner"].kind == "exception"


def test_python_class_derived_from_a_cimported_exception_type(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pyx": (
                "from errors cimport CError\n"
                "\n"
                "class PyError(CError):\n"
                "    pass\n"
            )
        },
        include_files={"errors.pxd": "cdef class CError(Exception):\n    pass\n"},
    )

    assert _by_name(result)["mod.PyError"].kind == "exception"


def test_cdef_class_derived_from_exception_is_an_exception(document_module) -> None:
    # autodoc documents every BaseException subclass as an exception, compiled or not.
    result = _document(
        document_module,
        {
            "mod.pyx": (
                "cdef class CError(Exception):\n"
                "    pass\n"
                "\n"
                "cdef class SubError(CError):\n"
                "    pass\n"
                "\n"
                "cdef class Plain:\n"
                "    pass\n"
            )
        },
    )

    declarations = _by_name(result)
    assert declarations["mod.CError"].kind == "exception"
    assert declarations["mod.CError"].signature == "cdef class CError"
    assert declarations["mod.SubError"].kind == "exception"
    assert declarations["mod.Plain"].kind == "extension_type"


def test_exception_bases_are_resolved_through_module_names(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pyx": (
                "import builtins as b\n"
                "\n"
                "class Outer:\n"
                "    class Err(Exception):\n"
                "        pass\n"
                "\n"
                "class Nested(Outer.Err):\n"
                "    pass\n"
                "\n"
                "Alias = KeyError\n"
                "\n"
                "class Aliased(Alias):\n"
                "    pass\n"
                "\n"
                "class FromModule(b.KeyError):\n"
                "    pass\n"
                "\n"
                "class Warning:\n"
                "    pass\n"
                "\n"
                "class Shadowed(Warning):\n"
                "    pass\n"
            )
        },
    )

    declarations = _by_name(result)
    assert declarations["mod.Nested"].kind == "exception"
    assert declarations["mod.Aliased"].kind == "exception"
    assert declarations["mod.FromModule"].kind == "exception"
    # A module class named like a builtin exception is not that exception.
    assert declarations["mod.Warning"].kind == "python_class"
    assert declarations["mod.Shadowed"].kind == "python_class"


# --- Review fixes -------------------------------------------------------------


def test_declarations_on_one_line_keep_their_source_order(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pxd": (
                "cdef enum E:\n"
                "    ZED, ALPHA, MID\n"
                "\n"
                "cdef struct S:\n"
                "    int zz, aa\n"
                "\n"
                "cdef int b, a\n"
            )
        },
    )

    names = [item.qualified_name for item in result.declarations]
    assert names == [
        "mod.E",
        "mod.E.ZED",
        "mod.E.ALPHA",
        "mod.E.MID",
        "mod.S",
        "mod.S.zz",
        "mod.S.aa",
        "mod.b",
        "mod.a",
    ]
    values = {item.qualified_name: item.signature for item in result.declarations}
    assert values["mod.E.ZED"] == "ZED = 0"
    assert values["mod.E.MID"] == "MID = 2"


def test_unusual_property_accessors(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pyx": (
                "from functools import cached_property as cp\n"
                "\n"
                "class P:\n"
                "    @property\n"
                "    def a(self):\n"
                '        """A."""\n'
                "        return 1\n"
                "\n"
                "    @a.getter\n"
                "    def a(self):\n"
                "        return 2\n"
                "\n"
                "    @a.setter\n"
                "    def b(self, value):\n"
                "        pass\n"
                "\n"
                "    @cp\n"
                "    def c(self):\n"
                '        """C."""\n'
                "        return 3\n"
            )
        },
    )

    kinds = [
        (item.qualified_name, item.kind)
        for item in result.declarations
        if item.member_parent == "mod.P"
    ]
    assert kinds == [
        ("mod.P.a", "property"),
        ("mod.P.b", "property"),
        ("mod.P.c", "property"),
    ]


def test_decorated_def_is_located_at_its_def_line(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pyx": (
                "class P:\n"
                "    @property\n"
                "    def a(self):\n"
                '        """A."""\n'
                "        return 1\n"
                "\n"
                "    @staticmethod\n"
                "    @other(\n"
                "        1)\n"
                "    def s():\n"
                '        """S."""\n'
                "\n"
                "cdef class C:\n"
                "    @property\n"
                "    def x(self):\n"
                '        """X."""\n'
                "        return 1\n"
            )
        },
    )

    declarations = _by_name(result)
    assert declarations["mod.P.a"].line == 3
    assert declarations["mod.P.s"].line == 10
    assert declarations["mod.C.x"].line == 15


def test_pyx_only_cdef_class_is_documented_when_a_pxd_exists(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pxd": "cdef class Kept:\n    pass\n",
            "mod.pyx": (
                "cdef class Kept:\n"
                "    @property\n"
                "    def kept(self):\n"
                '        """Kept."""\n'
                "        return 1\n"
                "\n"
                "cdef class Hidden:\n"
                "    @property\n"
                "    def prop(self):\n"
                '        """Prop."""\n'
                "        return 1\n"
                "\n"
                "    def meth(self):\n"
                '        """Meth."""\n'
            ),
        },
    )

    names = set(_by_name(result))
    assert "mod.Kept.kept" in names
    assert {"mod.Hidden", "mod.Hidden.prop", "mod.Hidden.meth"} <= names


PYX_ONLY_PXD = "cdef struct Pair:\n    int a\n"
PYX_ONLY_BOX = (
    "cdef class Box:\n"
    '    """Box."""\n'
    "    cdef public int size\n"
    "    cdef readonly int ro\n"
    "    cdef int hidden\n"
    "    x = 1\n"
    "\n"
    "    def __init__(self):\n"
    "        pass\n"
    "\n"
    "    cpdef double area(self):\n"
    '        """Area."""\n'
    "        return 0.0\n"
    "\n"
    "    cdef double c_area(self):\n"
    "        return 0.0\n"
    "\n"
    "    @property\n"
    "    def label(self):\n"
    '        """Label."""\n'
    "        return ''\n"
)


def test_pyx_only_cdef_class_keeps_python_visible_members(document_module) -> None:
    result = _document(
        document_module, {"mod.pxd": PYX_ONLY_PXD, "mod.pyx": PYX_ONLY_BOX}
    )

    declarations = _by_name(result)
    kept = {
        "mod.Box",
        "mod.Box.size",
        "mod.Box.ro",
        "mod.Box.x",
        "mod.Box.__init__",
        "mod.Box.area",
        "mod.Box.label",
    }
    assert kept <= set(declarations)
    assert not {"mod.Box.hidden", "mod.Box.c_area"} & set(declarations)
    assert declarations["mod.Box"].source_path.suffix == ".pyx"


def test_pyx_only_subclass_members_are_kept_regardless_of_order(parse_module) -> None:
    result = parse_module(
        {
            "sample.pxd": "cdef class Base:\n    pass\n",
            "sample.pyx": (
                "cdef class Base:\n"
                "    def own(self):\n"
                '        """Own."""\n'
                "\n"
                "cdef class Child(Base):\n"
                "    def extra(self):\n"
                '        """Extra."""\n'
                "\n"
                + PYX_ONLY_BOX
                + "\n"
                "cdef class Sub(Box):\n"
                '    """Sub."""\n'
            ),
        }
    )

    names = {item.qualified_name for item in result.declarations}
    # The parser lists Sub's inherited entries before Sub itself.
    assert {"sample.Sub", "sample.Sub.area"} <= names
    assert "sample.Sub.c_area" not in names
    assert {"sample.Base.own", "sample.Child", "sample.Child.extra"} <= names


def test_pyx_only_cpdef_function_and_enum_are_documented(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pxd": PYX_ONLY_PXD,
            "mod.pyx": (
                "cpdef int cp(int x):\n"
                '    """Cp."""\n'
                "    return x\n"
                "\n"
                "cdef int c_only(int x):\n"
                "    return x\n"
                "\n"
                "cdef public int exported():\n"
                "    return 1\n"
                "\n"
                "cpdef enum Color:\n"
                "    RED\n"
                "\n"
                "cdef enum Local:\n"
                "    NEAR\n"
                "\n"
                "cdef enum:\n"
                "    ANON_C = 1\n"
                "\n"
                "cpdef enum:\n"
                "    ANON_CP = 2\n"
            ),
        },
    )

    names = set(_by_name(result))
    assert {"mod.cp", "mod.Color", "mod.Color.RED"} <= names
    dropped = {
        "mod.c_only",
        "mod.exported",
        "mod.Local",
        "mod.Local.NEAR",
        "mod.ANON_C",
        "mod.ANON_CP",
    }
    assert not dropped & names


def test_pyx_only_declarations_follow_the_pxd_api_in_source_order(parse_module) -> None:
    result = parse_module(
        {
            "sample.pxd": "cpdef int first(int x)\n",
            "sample.pyx": (
                "def early():\n"
                '    """Early."""\n'
                "\n"
                "cpdef int first(int x):\n"
                "    return x\n"
                "\n"
                "cpdef int late(int x):\n"
                "    return x\n"
                "\n"
                "cdef class Later:\n"
                '    """Later."""\n'
            ),
        }
    )

    names = [item.qualified_name for item in result.declarations]
    assert names == ["sample.first", "sample.early", "sample.late", "sample.Later"]


def test_pxd_doc_comment_keeps_its_location_after_the_pyx_merge(tmp_path: Path) -> None:
    # No C kind with a doc comment has a .pyx implementation yet; guard the merge rule.
    from dataclasses import replace

    from cython_sphinx_plugin.cython_core.parser import _merge_implementation_declarations

    pxd, pyx = tmp_path / "mod.pxd", tmp_path / "mod.pyx"
    api = Declaration(
        qualified_name="mod.counter",
        kind="variable",
        signature="cdef int counter",
        type_spelling="int",
        docstring="The counter.",
        visibility="private",
        source_path=pxd,
        line=5,
        signature_key=("int",),
        docstring_line=4,
    )
    implementation = replace(api, docstring=None, source_path=pyx, line=9, docstring_line=None)

    merged, _ = _merge_implementation_declarations((api,), (implementation,), pyx)
    assert merged == [api]

    documented = replace(implementation, docstring="Pyx doc.")
    merged, _ = _merge_implementation_declarations((api,), (documented,), pyx)
    assert (merged[0].docstring, merged[0].source_path, merged[0].line) == ("Pyx doc.", pyx, 9)
    assert merged[0].docstring_line is None


def test_declaration_kinds_match_the_kind_type() -> None:
    from typing import get_args

    from cython_sphinx_plugin.cython_core.model import DeclarationKind

    assert DECLARATION_KINDS == get_args(DeclarationKind)
