"""Parser tests: structured parameters, untyped signatures, and values."""

from __future__ import annotations

from cython_sphinx_plugin.cython_core.model import Declaration, Parameter, SignatureParts
from cython_sphinx_plugin.cython_core.signatures import format_parameter, format_signature
from cython_sphinx_plugin.services.cython_documentation_service import (
    ALL,
    MemberOptions,
)

OPTIONS = MemberOptions(
    members=ALL,
    undoc_members=True,
    private_members=ALL,
    special_members=ALL,
    member_order="bysource",
)

PYTHON_FUNCTION = 'def f(int a, b: str = "x", *args, c: float = 1.0, **kw) -> int:\n    pass\n'


def _declarations(document_module, files) -> dict[str, Declaration]:
    """Document module ``mod`` and index its declarations by qualified name."""
    result = document_module(files, module_name="mod", options=OPTIONS)
    return {item.qualified_name: item for item in result.declarations}


def _suffix(declaration: Declaration) -> str:
    """Return the exception and ``nogil`` clauses after the typed parameter list."""
    return declaration.signature.rpartition(")")[2]


def test_python_parameters_are_recorded(document_module) -> None:
    f = _declarations(document_module, {"mod.pyx": PYTHON_FUNCTION})["mod.f"]

    assert f.parameters == (
        Parameter("a", "positional_or_keyword", "int", None, annotated=False),
        Parameter("b", "positional_or_keyword", "str", '"x"'),
        Parameter("args", "var_positional", None, None),
        Parameter("c", "keyword_only", "float", "1.0"),
        Parameter("kw", "var_keyword", None, None),
    )
    assert f.return_type == "int"


def test_def_signature_keeps_c_types_order_and_quotes(document_module) -> None:
    f = _declarations(document_module, {"mod.pyx": PYTHON_FUNCTION})["mod.f"]

    # The default keeps the quotes it is written with.
    assert f.signature == 'def f(int a, b: str="x", *args, c: float=1.0, **kw) -> int'


def test_keyword_only_marker_without_star_args(document_module) -> None:
    g = _declarations(document_module, {"mod.pyx": "def g(a, *, b=2):\n    pass\n"})[
        "mod.g"
    ]

    assert g.signature == "def g(a, *, b=2)"
    assert g.parameters[1].name == "b"
    assert g.parameters[1].kind == "keyword_only"


def test_positional_only_parameters(document_module) -> None:
    h = _declarations(document_module, {"mod.pyx": "def h(a, /, b):\n    pass\n"})[
        "mod.h"
    ]

    assert h.signature == "def h(a, /, b)"
    assert h.parameters[0].name == "a"
    assert h.parameters[0].kind == "positional_only"


def test_untyped_python_signature(document_module) -> None:
    f = _declarations(document_module, {"mod.pyx": PYTHON_FUNCTION})["mod.f"]

    assert f.untyped_signature == 'def f(a, b="x", *args, c=1.0, **kw)'


def test_c_function_parameters_and_untyped_signature(document_module) -> None:
    g = _declarations(
        document_module,
        {
            "mod.pxd": "cpdef double g(double x, int y=*) except? -1\n",
            "mod.pyx": "cpdef double g(double x, int y=2) except? -1:\n    return x\n",
        },
    )["mod.g"]

    assert g.parameters == (
        Parameter("x", "c", "double", None, annotated=False),
        Parameter("y", "c", "int", "2", annotated=False),
    )
    assert g.return_type == "double"
    # The .pxd's ``=*`` default is the one written in the .pyx.
    assert g.signature == "cpdef double g(double x, int y=2) except? -1"
    assert g.untyped_signature == "cpdef g(x, y=2) except? -1"


def test_unnamed_and_variadic_c_parameters(document_module) -> None:
    u = _declarations(document_module, {"mod.pxd": "cdef int u(int, double d, ...)\n"})[
        "mod.u"
    ]

    assert u.parameters == (
        Parameter("", "c", "int", None, annotated=False),
        Parameter("d", "c", "double", None, annotated=False),
    )
    # The exception clause Cython reports (``except *`` by default) is kept.
    assert u.untyped_signature == "cdef u(int, d, ...)" + _suffix(u)


def test_void_return_is_no_return_type(document_module) -> None:
    v = _declarations(document_module, {"mod.pxd": "cdef void v(int a)\n"})["mod.v"]

    assert v.return_type is None
    assert v.untyped_signature == "cdef v(a)" + _suffix(v)


def test_method_receiver_is_not_a_parameter(document_module) -> None:
    m = _declarations(
        document_module, {"mod.pxd": "cdef class K:\n    cpdef int m(self, int a)\n"}
    )["mod.K.m"]

    assert [parameter.name for parameter in m.parameters] == ["a"]
    assert m.return_type == "int"


def test_untyped_variable_field_and_property(document_module) -> None:
    declarations = _declarations(
        document_module,
        {
            "mod.pxd": "cdef public double ratio\ncdef struct P:\n    double x\n",
            "mod.pyx": (
                "class C:\n"
                "    @property\n"
                "    def p(self) -> int:\n"
                "        return 1\n"
            ),
        },
    )

    ratio = declarations["mod.ratio"]
    x = declarations["mod.P.x"]
    p = declarations["mod.C.p"]
    assert ratio.untyped_signature == "cdef public ratio"
    assert x.untyped_signature == "x"
    assert p.untyped_signature == "property p"
    for declaration in (ratio, x, p):
        assert declaration.parameters is None
        assert declaration.return_type is None


def test_enumerator_value_is_recorded(document_module) -> None:
    red = _declarations(document_module, {"mod.pxd": "cpdef enum Colour:\n    RED = 1\n"})[
        "mod.Colour.RED"
    ]

    assert red.value == "1"
    assert red.signature == "RED = 1"


def test_kinds_without_parameters(document_module) -> None:
    declarations = _declarations(
        document_module,
        {
            "mod.pxd": (
                "ctypedef int Size\n"
                "cdef struct P:\n"
                "    double x\n"
                "cdef enum E:\n"
                "    A\n"
            ),
            "mod.pyx": "class C:\n    pass\n",
        },
    )

    for name in ("mod.Size", "mod.P", "mod.E", "mod.C"):
        declaration = declarations[name]
        assert declaration.parameters is None, name
        assert declaration.return_type is None, name
        assert declaration.untyped_signature is None, name
        assert declaration.value is None, name


def test_def_extension_and_builtin_types_are_kept(document_module) -> None:
    declarations = _declarations(
        document_module,
        {
            "mod.pyx": (
                "cdef class P:\n"
                "    def m(self, P other, list xs, y):\n"
                "        pass\n"
            )
        },
    )

    m = declarations["mod.P.m"]
    assert m.signature == "def m(P other, list xs, y)"
    assert m.parameters[0] == Parameter(
        "other", "positional_or_keyword", "P", None, annotated=False
    )
    assert m.parameters[1].type_spelling == "list"


ASYNC_SOURCE = (
    "async def coro(int a) -> int:\n"
    "    return a\n"
    "\n"
    "async def agen():\n"
    "    yield 1\n"
    "\n"
    "def gen():\n"
    "    yield 1\n"
    "\n"
    "def plain():\n"
    "    pass\n"
    "\n"
    "class K:\n"
    "    async def m(self):\n"
    "        pass\n"
    "\n"
    "cdef class E:\n"
    "    async def m(self):\n"
    "        pass\n"
)


def test_async_def_keeps_the_async_keyword(document_module) -> None:
    declarations = _declarations(document_module, {"mod.pyx": ASYNC_SOURCE})

    assert declarations["mod.coro"].signature == "async def coro(int a) -> int"
    assert declarations["mod.coro"].untyped_signature == "async def coro(a)"
    assert declarations["mod.agen"].signature == "async def agen()"
    assert declarations["mod.K.m"].signature == "async def m()"
    assert declarations["mod.E.m"].signature == "async def m()"
    assert declarations["mod.gen"].signature == "def gen()"
    assert declarations["mod.plain"].signature == "def plain()"


def test_format_c_parameter_default() -> None:
    parameter = Parameter("y", "c", "int", "3", annotated=False)

    assert format_parameter(parameter, typed=True) == "int y=3"
    assert format_parameter(parameter, typed=False) == "y=3"


def test_format_parameter_spelling() -> None:
    c_parameter = Parameter("p", "c", "int *", None, annotated=False, spelling="int *p")
    def_parameter = Parameter(
        "s", "positional_or_keyword", "char *", "NULL", annotated=False, spelling="char *s"
    )

    assert format_parameter(c_parameter, typed=True) == "int *p"
    assert format_parameter(def_parameter, typed=True) == "char *s=NULL"
    assert format_parameter(def_parameter, typed=False) == "s=NULL"


def test_format_signature_python_and_c() -> None:
    python = SignatureParts(head="def f", untyped_head="def f", python=True)
    c = SignatureParts(
        head="cdef int g", untyped_head="cdef g", tail=" except? -1 nogil", varargs=True
    )
    parameter = Parameter("a", "positional_or_keyword", "int", "1")
    c_parameter = Parameter("x", "c", "int", None, annotated=False)

    assert format_signature(python, (parameter,), "str", typed=True) == "def f(a: int=1) -> str"
    assert format_signature(python, (parameter,), "str", typed=False) == "def f(a=1)"
    assert format_signature(c, (c_parameter,), "int", typed=True) == (
        "cdef int g(int x, ...) except? -1 nogil"
    )
    assert format_signature(c, (c_parameter,), "int", typed=False) == (
        "cdef g(x, ...) except? -1 nogil"
    )
