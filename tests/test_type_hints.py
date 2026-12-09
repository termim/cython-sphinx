"""Service tests: type hints of declarations."""

from __future__ import annotations

from cython_sphinx_plugin.cython_core.model import Declaration
from cython_sphinx_plugin.services.class_content import constructor_parameters
from cython_sphinx_plugin.services.cython_documentation_service import (
    ALL,
    MemberOptions,
)
from cython_sphinx_plugin.services.type_hints import (
    HintedParameter,
    TypeHints,
    declaration_type_hints,
)

OPTIONS = MemberOptions(
    members=ALL,
    undoc_members=True,
    private_members=ALL,
    special_members=ALL,
    member_order="bysource",
)


def _declarations(document_module, files) -> dict[str, Declaration]:
    """Document module ``mod`` and index its declarations by qualified name."""
    result = document_module(files, module_name="mod", options=OPTIONS)
    return {item.qualified_name: item for item in result.declarations}


def _hints(declarations: dict[str, Declaration], name: str) -> TypeHints | None:
    """Return the hints of ``name``, with its members when it is a class."""
    declaration = declarations[name]
    members = tuple(
        item for item in declarations.values() if item.member_parent == name
    )
    return declaration_type_hints(declaration, members)


def test_c_function_hints(document_module) -> None:
    declarations = _declarations(
        document_module,
        {"mod.pxd": "cpdef double scale(double value, double factor)\n"},
    )

    assert _hints(declarations, "mod.scale") == TypeHints(
        (HintedParameter("value", "", "double"), HintedParameter("factor", "", "double")),
        "double",
    )


def test_python_function_hints(document_module) -> None:
    declarations = _declarations(
        document_module,
        {
            "mod.pyx": (
                'def f(int a, b: str = "x", *args: int, c=1, **kw: str) -> bool:\n'
                "    pass\n"
            )
        },
    )

    assert _hints(declarations, "mod.f") == TypeHints(
        (
            HintedParameter("a", "", "int"),
            HintedParameter("b", "", "str"),
            HintedParameter("args", "*", "int"),
            HintedParameter("kw", "**", "str"),
        ),
        "bool",
    )


def test_method_receiver_is_not_a_hint(document_module) -> None:
    declarations = _declarations(
        document_module,
        {
            "mod.pxd": "cdef class K:\n    cpdef int m(self, int a)\n",
            "mod.pyx": (
                "cdef class K:\n"
                "    cpdef int m(self, int a):\n"
                "        return a\n"
                "\n"
                "class P:\n"
                "    def n(self, x: int) -> None:\n"
                "        pass\n"
            ),
        },
    )

    assert _hints(declarations, "mod.K.m") == TypeHints(
        (HintedParameter("a", "", "int"),), "int"
    )
    assert _hints(declarations, "mod.P.n") == TypeHints(
        (HintedParameter("x", "", "int"),), "None"
    )


def test_void_has_no_return_hint(document_module) -> None:
    declarations = _declarations(document_module, {"mod.pxd": "cdef void v(int a)\n"})

    assert _hints(declarations, "mod.v") == TypeHints(
        (HintedParameter("a", "", "int"),), None
    )


def test_unnamed_c_parameters_are_not_hints(document_module) -> None:
    declarations = _declarations(
        document_module, {"mod.pxd": "cdef int u(int, double d)\n"}
    )

    assert _hints(declarations, "mod.u") == TypeHints(
        (HintedParameter("d", "", "double"),), "int"
    )


def test_no_hints_is_none(document_module) -> None:
    declarations = _declarations(
        document_module, {"mod.pyx": "def g(a, b=1):\n    pass\n"}
    )

    assert _hints(declarations, "mod.g") is None


def test_class_hints_come_from_the_constructor(document_module) -> None:
    declarations = _declarations(
        document_module,
        {
            "mod.pyx": (
                "cdef class Circle:\n"
                "    def __init__(self, double radius=1.0):\n"
                "        pass\n"
                "\n"
                "class Point:\n"
                "    def __init__(self, x: int):\n"
                "        pass\n"
                "\n"
                "class Empty:\n"
                "    pass\n"
            )
        },
    )

    assert _hints(declarations, "mod.Circle") == TypeHints(
        (HintedParameter("radius", "", "double"),), None
    )
    assert _hints(declarations, "mod.Point") == TypeHints(
        (HintedParameter("x", "", "int"),), None
    )
    assert _hints(declarations, "mod.Empty") is None


def test_other_kinds_have_no_hints(document_module) -> None:
    declarations = _declarations(
        document_module,
        {
            "mod.pxd": (
                "cdef public double ratio\n"
                "cdef struct P:\n"
                "    double x\n"
                "cdef enum E:\n"
                "    A = 1\n"
            ),
            "mod.pyx": (
                "class C:\n"
                "    @property\n"
                "    def p(self) -> int:\n"
                "        return 1\n"
            ),
        },
    )

    for name in ("mod.ratio", "mod.P.x", "mod.C.p", "mod.E.A"):
        assert _hints(declarations, name) is None, name


def test_untyped_constructor_parameters(document_module) -> None:
    declarations = _declarations(
        document_module,
        {
            "mod.pyx": (
                "cdef class Circle:\n"
                "    def __init__(self, double radius=1.0):\n"
                "        pass\n"
            )
        },
    )
    circle = declarations["mod.Circle"]
    members = [item for item in declarations.values() if item.member_parent == "mod.Circle"]

    assert constructor_parameters(circle, members, typed=False) == "radius=1.0"
    assert constructor_parameters(circle, members, typed=True) == "double radius=1.0"
