"""Name resolution, summaries, and member lists for ``cython:autosummary``."""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from cython_sphinx_plugin.services import cython_documentation_service
from cython_sphinx_plugin.services.autosummary import (
    SummaryItem,
    class_members,
    module_members,
    package_submodules,
    summarize,
)
from cython_sphinx_plugin.services.source_resolver import (
    SourceSearchPaths,
    resolve_search_paths,
)

M_PYX = '''"""Module m. Second sentence."""

cdef struct Pair:
    int a
    int b

cdef enum Color:
    RED
    GREEN

cdef enum:
    ANON = 1

ctypedef int Size

cdef public int counter  #: The counter.

class Err(Exception):
    """An error."""

cdef class Base:
    """Base class."""
    cdef public double x
    def __init__(self, double x, y=2):
        """Init doc."""
    cpdef double area(self, int k):
        """Area of it.

        More.
        """
        return 0
    @property
    def size(self):
        """Size."""
        return 1

cdef class Child(Base):
    """Child(a, b)

    The child.
    """
    cpdef double area(self, int k):
        return 1

def f(a, int b, *args, c=3, **kw):
    """f(a, b) -> int

    Does f.
    """
'''
A_PYX = '"""Module a."""\n\ndef f():\n    """A f."""\n'
B_PYX = '"""Module b."""\n\ndef f():\n    """B f."""\n'


@pytest.fixture
def search_paths(tmp_path: Path) -> SourceSearchPaths:
    root = tmp_path / "src"
    root.mkdir()
    for name, text in {"m.pyx": M_PYX, "a.pyx": A_PYX, "b.pyx": B_PYX}.items():
        (root / name).write_text(text, encoding="utf-8")
    return resolve_search_paths(
        [str(root)], [], project_root=tmp_path, default_source_dir=tmp_path
    )


def _one(names, search_paths, **kwargs) -> SummaryItem:
    result = summarize(names, search_paths, **kwargs)
    assert not result.issues, result.issues
    assert len(result.items) == 1, result.items
    return result.items[0]


def _doc(item: SummaryItem) -> str:
    return inspect.cleandoc(item.docstring or "")


def test_absolute_name(search_paths) -> None:
    item = _one(["m.f"], search_paths)

    assert (item.display_name, item.qualified_name, item.module_name) == ("m.f", "m.f", "m")
    assert item.kind == "function"
    assert item.directive_kind == "function"


def test_relative_names_prefer_the_module_option_then_the_current_module(
    search_paths,
) -> None:
    assert _one(["f"], search_paths, module="a", current_module="b").qualified_name == "a.f"
    assert _one(["f"], search_paths, current_module="b").qualified_name == "b.f"
    # Not found relative to ``a``, so the name is taken as absolute.
    assert _one(["b.f"], search_paths, module="a").qualified_name == "b.f"


def test_tilde_shows_the_last_component_only(search_paths) -> None:
    item = _one(["~m.Base.area"], search_paths)

    assert item.display_name == "area"
    assert item.qualified_name == "m.Base.area"


def test_module_name_gives_a_module_item(search_paths) -> None:
    item = _one(["m"], search_paths)

    assert (item.kind, item.directive_kind, item.module_name) == ("module", "module", "m")
    assert item.declaration is None
    assert item.parameters is None
    assert _doc(item) == "Module m. Second sentence."


@pytest.mark.parametrize(
    ("name", "kind", "directive_kind", "parameters", "docstring"),
    [
        ("m.f", "function", "function", "a, b", "Does f."),
        ("m.Base", "extension_type", "class", "x, y=2", "Base class."),
        ("m.Child", "extension_type", "class", "a, b", "The child."),
        ("m.Base.area", "function", "method", "k", "Area of it.\n\nMore."),
        ("m.Base.size", "property", "property", None, "Size."),
        ("m.Base.x", "field", "attribute", None, ""),
        ("m.Err", "exception", "exception", None, "An error."),
        ("m.Pair", "struct", "type", None, ""),
        ("m.Color", "enum", "type", None, ""),
        ("m.Size", "ctypedef", "type", None, ""),
        ("m.Color.RED", "enumerator", "attribute", None, ""),
        ("m.ANON", "enumerator", "data", None, ""),
        ("m.counter", "variable", "data", None, "The counter."),
    ],
)
def test_every_declaration_kind(
    search_paths, name, kind, directive_kind, parameters, docstring
) -> None:
    item = _one([name], search_paths)

    assert item.qualified_name == name
    assert item.module_name == "m"
    assert item.kind == kind
    assert item.directive_kind == directive_kind
    assert item.parameters == parameters
    assert _doc(item) == docstring
    assert item.declaration is not None
    assert item.declaration.qualified_name == name


def test_without_docstring_signatures_the_declared_parameters_are_used(
    search_paths,
) -> None:
    function = _one(["m.f"], search_paths, docstring_signature=False)
    child = _one(["m.Child"], search_paths, docstring_signature=False)

    assert function.parameters == "a, b, *args, c=3, **kw"
    assert _doc(function) == "f(a, b) -> int\n\nDoes f."
    assert child.parameters == "x, y=2"
    assert _doc(child).startswith("Child(a, b)")


def test_class_content_selects_the_class_docstring(search_paths) -> None:
    assert _doc(_one(["m.Base"], search_paths, class_content="init")) == "Init doc."
    assert (
        _doc(_one(["m.Base"], search_paths, class_content="both"))
        == "Base class.\n\nInit doc."
    )


def test_inherited_docstrings_follow_the_setting(search_paths) -> None:
    inherited = _one(["m.Child.area"], search_paths)
    own = _one(["m.Child.area"], search_paths, inherit_docstrings=False)

    assert _doc(inherited) == "Area of it.\n\nMore."
    assert _doc(own) == ""


def test_unknown_name_gives_an_issue_and_no_item(search_paths) -> None:
    result = summarize(["m.nothing", "m.f"], search_paths)

    assert [item.qualified_name for item in result.items] == ["m.f"]
    assert [issue.code for issue in result.issues] == ["name-not-found"]
    assert "m.nothing" in result.issues[0].message


def test_sources_are_returned_for_rebuild_dependencies(search_paths) -> None:
    result = summarize(["m.f", "a.f"], search_paths)

    assert {path.name for path in result.sources} == {"m.pyx", "a.pyx"}


def test_each_module_is_parsed_once_per_call(search_paths, monkeypatch) -> None:
    parsed: list[str] = []
    original = cython_documentation_service.parse_module_sources

    def counting(sources, include_dirs):
        parsed.append(sources.module_name)
        return original(sources, include_dirs)

    monkeypatch.setattr(cython_documentation_service, "parse_module_sources", counting)
    summarize(["m.f", "m.Base", "m.Base.area", "m"], search_paths)

    assert parsed.count("m") == 1


# --- Member lists and submodules ---------------------------------------------

MM_PYX = '''"""Member lists."""

from a import f as af

__all__ = ["pub", "C"]

cdef extern from "x.h":
    int ext_fn()

def pub():
    """Public."""

def _priv():
    """Private."""

class E(Exception):
    """An error."""

cdef class C:
    """C."""
    cdef public int w
    def __init__(self, a):
        """Init."""
    def go(self):
        """Go."""
    def _hidden(self):
        """Hidden."""
    @property
    def p(self):
        """P."""
        return 1

cdef class Child(C):
    """Child."""
    def own(self):
        """Own."""

cdef public int v  #: V.

cdef enum:
    ANON = 1

cdef struct S:
    int a

cdef enum Col:
    RED

ctypedef int T
'''


@pytest.fixture
def member_paths(tmp_path: Path) -> SourceSearchPaths:
    root = tmp_path / "src"
    files = {
        "a.pyx": A_PYX,
        "mm.pyx": MM_PYX,
        "pkg/__init__.pyx": '"""The package."""\n',
        "pkg/one.pyx": '"""One."""\n',
        "pkg/_two.pxd": "cdef int two\n",
        "pkg/three.pxd": "cdef int three\n",
        "pkg/three.pyx": '"""Three."""\n',
        "pkg/sub/__init__.pxd": "cdef int sub\n",
        "pkg/sub/leaf.pyx": '"""Leaf."""\n',
        "pkg/data/notes.pyx": '"""No package: no __init__."""\n',
        "plain/y.pyx": '"""Y."""\n',
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return resolve_search_paths(
        [str(root)], [], project_root=tmp_path, default_source_dir=tmp_path
    )


def test_module_members_are_grouped_by_kind(member_paths) -> None:
    members = module_members("mm", member_paths)

    assert members.functions == ("pub",)
    assert members.all_functions == ("_priv", "pub")
    assert members.classes == ("C", "Child")
    assert members.exceptions == ("E",)
    assert members.attributes == ("ANON", "v")
    assert members.types == ("Col", "S", "T")
    # ``extern`` declarations are never listed.
    assert "ext_fn" not in members.all_functions
    assert dict(members.kinds) == {
        "_priv": "function",
        "pub": "function",
        "C": "class",
        "Child": "class",
        "E": "exception",
        "ANON": "data",
        "v": "data",
        "Col": "type",
        "S": "type",
        "T": "type",
    }


def test_module_all_is_ignored_by_default_and_honoured_on_request(member_paths) -> None:
    honoured = module_members("mm", member_paths, ignore_module_all=False)

    assert honoured.functions == ("pub",)
    assert honoured.classes == ("C",)
    assert honoured.exceptions == ()
    assert honoured.attributes == ()
    assert honoured.types == ()
    assert honoured.all_classes == ("C", "Child")


def test_imported_names_are_listed_only_on_request(member_paths) -> None:
    assert "af" not in module_members("mm", member_paths).all_functions
    imported = module_members("mm", member_paths, imported_members=True)

    assert "af" in imported.functions
    assert dict(imported.kinds)["af"] == "function"


def test_skip_callback_can_drop_or_keep_a_member(member_paths) -> None:
    def skip(declaration, default):
        return {"pub": True, "_priv": False}.get(declaration.qualified_name[3:])

    members = module_members("mm", member_paths, skip=skip)

    assert members.functions == ("_priv",)
    assert members.all_functions == ("_priv",)


def test_class_members(member_paths) -> None:
    base = class_members("mm.C", member_paths)
    child = class_members("mm.Child", member_paths)

    assert base.methods == ("__init__", "go")
    assert base.all_methods == ("__init__", "_hidden", "go")
    assert base.attributes == ("p", "w")
    assert base.inherited_members == ()
    assert child.methods == ("__init__", "go", "own")
    assert child.inherited_members == ("__init__", "_hidden", "go", "p", "w")


def test_package_submodules(member_paths) -> None:
    submodules = package_submodules("pkg", member_paths)

    assert submodules.issues == ()
    assert submodules.modules == ("one", "sub", "three")
    assert submodules.all_modules == ("_two", "one", "sub", "three")


def test_package_submodules_follow_module_all(member_paths) -> None:
    submodules = package_submodules("pkg", member_paths, public_names=("_two", "one"))

    assert submodules.modules == ("_two", "one")
    assert submodules.all_modules == ("_two", "one", "sub", "three")


def test_a_directory_without_a_cython_init_is_not_a_package(member_paths) -> None:
    submodules = package_submodules("plain", member_paths)

    assert submodules.modules == submodules.all_modules == ()
    assert [issue.code for issue in submodules.issues] == ["not-a-package"]


def test_a_package_name_resolves_to_its_init_module(member_paths) -> None:
    item = _one(["pkg"], member_paths)
    sub = _one(["pkg.sub"], member_paths)

    assert (item.kind, _doc(item)) == ("module", "The package.")
    assert sub.kind == "module"
    documentation = cython_documentation_service.document_cython_module(
        "pkg", member_paths, options=cython_documentation_service.MemberOptions()
    )
    assert documentation.sources is not None
    assert documentation.module_docstring == "The package."
