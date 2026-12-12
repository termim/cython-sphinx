"""Parser tests: signatures spelled from the source text of function headers."""

from __future__ import annotations

import logging

from cython_sphinx_plugin.cython_core.function_headers import FunctionHeaders
from cython_sphinx_plugin.cython_core.model import Declaration
from cython_sphinx_plugin.services.cython_documentation_service import (
    ALL,
    MemberOptions,
)
from cython_sphinx_plugin.sphinx.rendering import _qualified_signature

OPTIONS = MemberOptions(
    members=ALL,
    undoc_members=True,
    private_members=ALL,
    special_members=ALL,
    extern_members=True,
    member_order="bysource",
)


def _declarations(document_module, files) -> dict[str, Declaration]:
    """Document module ``mod`` and index its declarations by qualified name."""
    result = document_module(files, module_name="mod", options=OPTIONS)
    return {item.qualified_name: item for item in result.declarations}


def _document(document_module, files):
    return document_module(files, module_name="mod", options=OPTIONS)


def test_def_defaults_as_written(document_module) -> None:
    f = _declarations(
        document_module,
        {"mod.pyx": "def f(a=None, b=1 << 3, c=(1, 2), h=dict()):\n    pass\n"},
    )["mod.f"]

    assert f.signature == "def f(a=None, b=1 << 3, c=(1, 2), h=dict())"
    assert f.parameters is not None
    assert f.parameters[0].default == "None"


def test_def_annotation_as_written(document_module) -> None:
    f = _declarations(
        document_module,
        {
            "mod.pyx": (
                "from typing import Dict, Optional\n"
                'def f(x: Dict[str, int] = {}, *, y: "A | B" = None) -> Optional[int]:\n'
                "    pass\n"
            )
        },
    )["mod.f"]

    assert f.signature == 'def f(x: Dict[str, int]={}, *, y: "A | B"=None) -> Optional[int]'
    assert f.return_type == "Optional[int]"


def test_c_typed_def_parameter(document_module) -> None:
    f = _declarations(
        document_module,
        {
            "mod.pyx": (
                "cdef class Point:\n    pass\n"
                "def f(str s, int x=1, Point p not None):\n    pass\n"
            )
        },
    )["mod.f"]

    assert f.signature == "def f(str s, int x=1, Point p)"
    assert f.parameters is not None
    assert f.parameters[0].type_spelling == "str"
    assert f.parameters[0].annotated is False


def test_cpdef_defaults_and_untyped(document_module) -> None:
    f = _declarations(
        document_module, {"mod.pyx": "cpdef f(a, b=None, int c=8):\n    pass\n"}
    )["mod.f"]

    assert f.signature == "cpdef f(a, b=None, int c=8)"
    assert f.untyped_signature == "cpdef f(a, b=None, c=8)"
    assert f.return_type is None
    assert "Python object" not in f.signature


def test_no_implied_except(document_module) -> None:
    declarations = _declarations(
        document_module,
        {
            "mod.pyx": (
                "cpdef int g(int x):\n    return x\n"
                "cdef double h(double x) except? -1.0 nogil:\n    return x\n"
            )
        },
    )

    assert declarations["mod.g"].signature == "cpdef int g(int x)"
    assert declarations["mod.h"].signature == "cdef double h(double x) except? -1.0 nogil"


def test_except_star_and_plus_as_written(document_module) -> None:
    declarations = _declarations(
        document_module,
        {
            "mod.pxd": (
                "cdef int a(int x) except *\n"
                'cdef extern from "x.h":\n'
                "    int b(const char *s, ...) except +\n"
            )
        },
    )

    assert declarations["mod.a"].signature == "cdef int a(int x) except *"
    assert declarations["mod.b"].signature == "cdef int b(const char *s, ...) except +"


def test_noexcept_as_written(document_module) -> None:
    n = _declarations(
        document_module, {"mod.pyx": "cdef int n(int x) noexcept:\n    return x\n"}
    )["mod.n"]

    assert n.signature == "cdef int n(int x) noexcept"


def test_pointer_return_and_parameter(document_module) -> None:
    p = _declarations(
        document_module,
        {"mod.pyx": "cdef char *p(char *s, int *n):\n    return s\n"},
    )["mod.p"]

    assert p.signature == "cdef char * p(char *s, int *n)"
    assert p.return_type == "char *"
    assert _qualified_signature(p).startswith("cdef char * mod.p(")


def test_unnamed_extern_parameters(document_module) -> None:
    u = _declarations(
        document_module,
        {"mod.pxd": 'cdef extern from "x.h":\n    void u(int, char *)\n'},
    )["mod.u"]

    assert u.signature == "cdef void u(int, char *)"
    assert u.untyped_signature == "cdef u(int, char *)"


def test_multiline_header(document_module) -> None:
    g = _declarations(
        document_module,
        {
            "mod.pyx": (
                "cpdef int g(int a,  # the first\n"
                "            # a comment line\n"
                "            double b=1.5,\n"
                "            object c=None,\n"
                "            ):\n"
                "    return a\n"
            )
        },
    )["mod.g"]

    assert g.signature == "cpdef int g(int a, double b=1.5, object c=None)"


def test_pxd_default_filled_from_pyx(document_module) -> None:
    g = _declarations(
        document_module,
        {
            "mod.pxd": "cpdef int g(int x, int y=*)\n",
            "mod.pyx": "cpdef int g(int x, int y=3):\n    return x\n",
        },
    )["mod.g"]

    assert g.signature == "cpdef int g(int x, int y=3)"
    assert g.untyped_signature == "cpdef g(x, y=3)"


def test_pxd_default_without_implementation(document_module) -> None:
    k = _declarations(
        document_module,
        {"mod.pxd": 'cdef extern from "x.h":\n    int k(int x, int y=*)\n'},
    )["mod.k"]

    assert k.signature == "cdef int k(int x, int y=...)"


def test_pxd_spelling_wins_over_pyx(document_module) -> None:
    m = _declarations(
        document_module,
        {
            "mod.pxd": "cdef class K:\n    cpdef int m(self, const char *s, int n=*)\n",
            "mod.pyx": (
                "cdef class K:\n"
                "    cpdef int m(self, const char* s, int n=4):\n"
                "        return n\n"
            ),
        },
    )["mod.K.m"]

    assert m.signature == "cpdef int m(const char *s, int n=4)"


def test_external_cimported_type_as_written(document_module) -> None:
    result = _document(
        document_module,
        {"mod.pyx": "from other cimport Thing\ncpdef f(Thing t):\n    pass\n"},
    )
    declarations = {item.qualified_name: item for item in result.declarations}

    f = declarations["mod.f"]
    assert "<error>" not in f.signature
    assert f.signature == "cpdef f(Thing t)"


def test_header_fallback_keeps_compiler_spelling(
    document_module, monkeypatch, caplog
) -> None:
    monkeypatch.setattr(
        "cython_sphinx_plugin.cython_core.parser.read_function_headers",
        lambda path: FunctionHeaders(),
    )
    caplog.set_level(logging.DEBUG, logger="cython_sphinx_plugin.cython_core.parser")

    f = _declarations(document_module, {"mod.pyx": "cpdef f(a, b=None):\n    pass\n"})[
        "mod.f"
    ]

    assert f.untyped_signature == "cpdef f(a, b)"
    assert "object" in f.signature
    assert "falls back to compiler spelling" in caplog.text


def test_overload_stub_spelling(document_module) -> None:
    get = _declarations(
        document_module,
        {
            "mod.pyx": (
                "from typing import overload\n"
                "@overload\n"
                "def get(key: int = None) -> int: ...\n"
                "@overload\n"
                "def get(key: str) -> str: ...\n"
                "def get(key=None):\n"
                "    return key\n"
            )
        },
    )["mod.get"]

    assert get.overloads[0].signature == "def get(key: int=None) -> int"
    assert get.signature == "def get(key=None)"


def test_signature_key_unchanged(document_module) -> None:
    result = _document(
        document_module,
        {
            "mod.pxd": "cdef class K:\n    cpdef double m(self, double x=*)\n",
            "mod.pyx": (
                "cdef class K:\n"
                "    cpdef double m(self, double x=1.0):\n"
                "        return x\n"
            ),
        },
    )

    methods = [item for item in result.declarations if item.qualified_name == "mod.K.m"]
    assert len(methods) == 1
    assert not [
        issue for issue in result.issues if issue.code == "implementation-signature-mismatch"
    ]


def test_pxd_question_mark_default_is_unknown(document_module) -> None:
    declarations = _declarations(
        document_module,
        {
            "mod.pxd": (
                "cdef class K:\n"
                "    cpdef run(self, query, params=?)\n"
                'cdef extern from "x.h":\n'
                "    int k(int x, int y=?)\n"
            ),
            "mod.pyx": (
                "cdef class K:\n"
                "    cpdef run(self, query, params=None):\n"
                "        return query\n"
            ),
        },
    )

    # Cython reads ``=?`` in a .pxd as ``=*``: the .pyx default, else ``...``.
    assert declarations["mod.K.run"].signature == "cpdef run(query, params=None)"
    assert declarations["mod.k"].signature == "cdef int k(int x, int y=...)"


def test_annotated_c_parameters_keep_their_annotation(document_module) -> None:
    declarations = _declarations(
        document_module,
        {
            "mod.pyx": (
                "cdef int f(x: list, int n=3) except -1:\n"
                "    return 0\n"
                "cpdef g(x: int = 2, y=None):\n"
                "    pass\n"
            ),
        },
    )

    f = declarations["mod.f"]
    assert f.signature == "cdef int f(x: list, int n=3) except -1"
    assert f.untyped_signature == "cdef f(x, n=3) except -1"
    assert (f.parameters[0].type_spelling, f.parameters[0].annotated) == ("list", True)
    assert declarations["mod.g"].signature == "cpdef g(x: int=2, y=None)"
