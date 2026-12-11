"""Parser coverage for method kinds (static, class, abstract, final) and final classes."""

from __future__ import annotations

import logging

import pytest


def _markers(parse_module, files: dict[str, str]) -> dict[str, tuple[str, ...]]:
    """Map each declaration of module ``mod`` to its markers."""
    result = parse_module(files, module_name="mod")
    return {item.qualified_name: item.markers for item in result.declarations}


PYTHON_KINDS_PYX = (
    "import abc\n"
    "import typing\n"
    "from abc import abstractmethod as am\n"
    "\n"
    "def deco(func):\n"
    "    return func\n"
    "\n"
    "class P(abc.ABC):\n"
    "    @staticmethod\n"
    "    def s(x):\n"
    '        """S."""\n'
    "    @classmethod\n"
    "    def c(cls, y):\n"
    '        """C."""\n'
    "    @abc.abstractmethod\n"
    "    def a(self):\n"
    '        """A."""\n'
    "    @am\n"
    "    def a2(self):\n"
    '        """A2."""\n'
    "    @typing.final\n"
    "    def f(self):\n"
    '        """F."""\n'
    "    @classmethod\n"
    "    @abc.abstractmethod\n"
    "    def ca(cls):\n"
    '        """CA."""\n'
    "    @deco\n"
    "    def d(self):\n"
    '        """D."""\n'
    "    async def co(self):\n"
    '        """CO."""\n'
)


def test_python_method_kinds(parse_module) -> None:
    markers = _markers(parse_module, {"mod.pyx": PYTHON_KINDS_PYX})

    assert markers["mod.P.s"] == ("staticmethod",)
    assert markers["mod.P.c"] == ("classmethod",)
    assert markers["mod.P.a"] == ("abstractmethod",)
    assert markers["mod.P.a2"] == ("abstractmethod",)
    assert markers["mod.P.f"] == ("final",)
    assert markers["mod.P.ca"] == ("abstractmethod", "classmethod")
    for name in ("mod.P.d", "mod.P.co", "mod.deco", "mod.P"):
        assert markers[name] == (), name
    result = parse_module({"mod.pyx": PYTHON_KINDS_PYX}, module_name="mod")
    coroutine = next(item for item in result.declarations if item.qualified_name == "mod.P.co")
    assert coroutine.signature.startswith("async def")


def test_typing_extensions_and_imported_final(parse_module) -> None:
    markers = _markers(
        parse_module,
        {
            "mod.pyx": (
                "from typing import final\n"
                "import typing_extensions\n"
                "\n"
                "class Q:\n"
                "    @final\n"
                "    def g(self):\n"
                '        """G."""\n'
                "    @typing_extensions.final\n"
                "    def h(self):\n"
                '        """H."""\n'
            )
        },
    )

    assert markers["mod.Q.g"] == ("final",)
    assert markers["mod.Q.h"] == ("final",)


def test_cdef_class_method_kinds(parse_module) -> None:
    markers = _markers(
        parse_module,
        {
            "mod.pyx": (
                "import abc\n"
                "cimport cython\n"
                "\n"
                "cdef class E:\n"
                "    @staticmethod\n"
                "    def s(int x):\n"
                '        """S."""\n'
                "    @classmethod\n"
                "    def c(cls):\n"
                '        """C."""\n'
                "    @abc.abstractmethod\n"
                "    def a(self):\n"
                '        """A."""\n'
                "    @staticmethod\n"
                "    cdef int cs(int x):\n"
                "        return x\n"
                "    @cython.final\n"
                "    cdef int cfin(self):\n"
                "        return 1\n"
                "    cpdef int plain(self):\n"
                "        return 1\n"
            )
        },
    )

    assert markers["mod.E.s"] == ("staticmethod",)
    assert markers["mod.E.c"] == ("classmethod",)
    assert markers["mod.E.a"] == ("abstractmethod",)
    assert markers["mod.E.cs"] == ("staticmethod",)
    assert markers["mod.E.cfin"] == ("final",)
    assert markers["mod.E.plain"] == ()
    assert markers["mod.E"] == ()


def test_final_classes_are_marked_but_not_their_methods(parse_module) -> None:
    markers = _markers(
        parse_module,
        {
            "mod.pyx": (
                "cimport cython\n"
                "import typing\n"
                "\n"
                "@cython.final\n"
                "cdef class G:\n"
                "    cpdef int m(self):\n"
                "        return 1\n"
                "\n"
                "@typing.final\n"
                "class Q:\n"
                "    def q(self):\n"
                "        pass\n"
            )
        },
    )

    assert markers["mod.G"] == ("final",)
    assert markers["mod.Q"] == ("final",)
    assert markers["mod.G.m"] == ()
    assert markers["mod.Q.q"] == ()


PXD_KINDS = (
    "cimport cython\n"
    "\n"
    "cdef class F:\n"
    "    @staticmethod\n"
    "    cdef int cs(int x)\n"
    "    @cython.final\n"
    "    cdef int fin(self)\n"
    "    cpdef int plain(self)\n"
    "\n"
    "@cython.final\n"
    "cdef class G:\n"
    "    cpdef int m(self)\n"
)

PYX_KINDS = (
    "cimport cython\n"
    "\n"
    "cdef class F:\n"
    "    @staticmethod\n"
    "    cdef int cs(int x):\n"
    "        return x\n"
    "    @cython.final\n"
    "    cdef int fin(self):\n"
    "        return 1\n"
    "    cpdef int plain(self):\n"
    "        return 1\n"
    "\n"
    "@cython.final\n"
    "cdef class G:\n"
    "    cpdef int m(self):\n"
    "        return 1\n"
)


@pytest.mark.parametrize("with_pyx", [False, True])
def test_pxd_method_kinds(parse_module, with_pyx: bool) -> None:
    files = {"mod.pxd": PXD_KINDS}
    if with_pyx:
        files["mod.pyx"] = PYX_KINDS

    markers = _markers(parse_module, files)

    assert markers["mod.F.cs"] == ("staticmethod",)
    assert markers["mod.F.fin"] == ("final",)
    assert markers["mod.F.plain"] == ()
    assert markers["mod.G"] == ("final",)
    assert markers["mod.G.m"] == ()


def test_abstract_property(parse_module) -> None:
    result = parse_module(
        {
            "mod.pyx": (
                "import abc\n"
                "\n"
                "class P:\n"
                "    @property\n"
                "    @abc.abstractmethod\n"
                "    def x(self):\n"
                '        """X."""\n'
                "    @property\n"
                "    def y(self):\n"
                '        """Y."""\n'
            )
        },
        module_name="mod",
    )
    declarations = {item.qualified_name: item for item in result.declarations}

    assert declarations["mod.P.x"].kind == "property"
    assert declarations["mod.P.x"].markers == ("abstractmethod",)
    assert declarations["mod.P.y"].markers == ()


def test_module_functions_have_no_markers(parse_module) -> None:
    markers = _markers(
        parse_module,
        {
            "mod.pyx": (
                "import functools\n"
                "import typing\n"
                "\n"
                "@functools.cache\n"
                "def g(x):\n"
                "    return x\n"
                "\n"
                "@typing.final\n"
                "def h():\n"
                "    pass\n"
            )
        },
    )

    assert markers["mod.g"] == ()
    assert markers["mod.h"] == ()


def test_method_markers_are_logged(parse_module, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="cython_sphinx_plugin.cython_core.parser")

    parse_module({"mod.pyx": PYTHON_KINDS_PYX}, module_name="mod")

    assert any(
        "Markers of mod.P.ca: abstractmethod, classmethod" in record.getMessage()
        for record in caplog.records
    )
