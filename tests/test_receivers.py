"""Method signatures leave out their receiver (``self``/``cls``), as autodoc does."""

from __future__ import annotations

from pathlib import Path

from cython_sphinx_plugin.cython_core.model import Declaration
from cython_sphinx_plugin.services.autosummary import summarize
from cython_sphinx_plugin.services.class_content import constructor_parameters
from cython_sphinx_plugin.services.cython_documentation_service import (
    ALL,
    MemberOptions,
)
from cython_sphinx_plugin.services.source_resolver import resolve_search_paths
from cython_sphinx_plugin.services.type_hints import (
    HintedParameter,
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


def _one(document_module, source: str, name: str, *, suffix: str = "pyx") -> Declaration:
    return _declarations(document_module, {f"mod.{suffix}": source})[name]


def test_def_method_drops_self(document_module) -> None:
    m = _one(
        document_module, "class P:\n    def m(self, a, b=None):\n        pass\n", "mod.P.m"
    )

    assert m.signature == "def m(a, b=None)"
    assert m.parameters is not None
    assert [parameter.name for parameter in m.parameters] == ["a", "b"]


def test_classmethod_drops_cls(document_module) -> None:
    c = _one(
        document_module,
        "class P:\n    @classmethod\n    def c(cls, y):\n        pass\n",
        "mod.P.c",
    )

    assert c.signature == "def c(y)"


def test_staticmethod_keeps_first(document_module) -> None:
    s = _one(
        document_module,
        "class P:\n    @staticmethod\n    def s(x, y):\n        pass\n",
        "mod.P.s",
    )

    assert s.signature == "def s(x, y)"


def test_cpdef_method_drops_self(document_module) -> None:
    norm = _one(
        document_module,
        "cdef class K:\n    cpdef double norm(self, double scale=1.0):\n        return scale\n",
        "mod.K.norm",
    )

    assert norm.signature == "cpdef double norm(double scale=1.0)"
    assert norm.untyped_signature == "cpdef norm(scale=1.0)"


def test_cdef_method_drops_typed_self(document_module) -> None:
    add = _one(
        document_module,
        "cdef class K:\n    cdef long add(K self, long count) except -1\n",
        "mod.K.add",
        suffix="pxd",
    )

    assert add.signature == "cdef long add(long count) except -1"


def test_cdef_staticmethod_keeps_first(document_module) -> None:
    make = _one(
        document_module,
        "cdef class K:\n    @staticmethod\n    cdef K make(int n):\n        return K()\n",
        "mod.K.make",
    )

    assert make.signature == "cdef K make(int n)"


def test_self_only_method(document_module) -> None:
    close = _one(
        document_module, "class P:\n    def close(self):\n        pass\n", "mod.P.close"
    )

    assert close.signature == "def close()"
    assert close.parameters == ()


def test_star_first_parameter_kept(document_module) -> None:
    f = _one(document_module, "class P:\n    def f(*args):\n        pass\n", "mod.P.f")

    assert f.signature == "def f(*args)"


def test_module_function_keeps_first(document_module) -> None:
    f = _one(document_module, "def f(self, x):\n    pass\n", "mod.f")

    assert f.signature == "def f(self, x)"


def test_constructor_signature_not_dropped_twice(document_module) -> None:
    declarations = _declarations(
        document_module, {"mod.pyx": "class P:\n    def __init__(self, a, b):\n        pass\n"}
    )

    assert constructor_parameters(declarations["mod.P"], declarations.values()) == "a, b"


def test_autosummary_static_method_parameters(tmp_path: Path) -> None:
    root = tmp_path / "src"
    root.mkdir()
    (root / "r.pyx").write_text(
        "class P:\n"
        "    @staticmethod\n"
        "    def s(x, y):\n"
        '        """S."""\n'
        "    def m(self, a):\n"
        '        """M."""\n',
        encoding="utf-8",
    )
    search_paths = resolve_search_paths(
        [str(root)], [], project_root=tmp_path, default_source_dir=tmp_path
    )

    result = summarize(["r.P.s", "r.P.m"], search_paths, docstring_signature=False)

    assert not result.issues, result.issues
    assert [item.parameters for item in result.items] == ["x, y", "a"]


def test_type_hints_without_receiver(document_module) -> None:
    m = _one(
        document_module,
        "class P:\n    def m(self, a: int) -> str:\n        pass\n",
        "mod.P.m",
    )

    hints = declaration_type_hints(m)

    assert hints is not None
    assert hints.parameters == (HintedParameter("a", "", "int"),)
    assert hints.return_type == "str"


def test_type_comment_method(document_module) -> None:
    m = _one(
        document_module,
        "class P:\n    def m(self, a):\n        # type: (int) -> str\n        pass\n",
        "mod.P.m",
    )

    assert m.signature == "def m(a: int) -> str"


def test_overload_stubs_drop_self(document_module) -> None:
    get = _one(
        document_module,
        "from typing import overload\n"
        "class P:\n"
        "    @overload\n"
        "    def get(self, key: int) -> int: ...\n"
        "    @overload\n"
        "    def get(self, key: str) -> str: ...\n"
        "    def get(self, key):\n"
        "        return key\n",
        "mod.P.get",
    )

    assert [overload.signature for overload in get.overloads] == [
        "def get(key: int) -> int",
        "def get(key: str) -> str",
    ]
    assert get.signature == "def get(key)"
