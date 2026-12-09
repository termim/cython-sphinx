"""Unit coverage for Cython source parsing and declaration selection."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("filename", "source"),
    [
        ("sample.pxd", "cpdef int answer(int value)\n"),
        (
            "sample.pyx",
            "cpdef int answer(int value):\n"
            "    return value\n",
        ),
    ],
)
def test_single_source_files_are_documented(
    document_module, filename: str, source: str
) -> None:
    result = document_module({filename: source})

    assert [item.qualified_name for item in result.declarations] == ["sample.answer"]
    assert result.sources is not None
    assert result.sources.pxd_path is not None if filename.endswith(".pxd") else True
    assert result.sources.pyx_path is not None if filename.endswith(".pyx") else True


def test_paired_sources_keep_pxd_api_and_pyx_docstring_and_location(
    document_module, tmp_path: Path
) -> None:
    result = document_module(
        {
            "sample.pxd": "cpdef int answer(int value)\n",
            "sample.pyx": (
                "cpdef int answer(int value):\n"
                '    """Implementation documentation."""\n'
                "    return value\n"
            ),
        }
    )

    answer = next(item for item in result.declarations if item.qualified_name.endswith("answer"))
    assert answer.signature.startswith("cpdef int answer(")
    assert answer.docstring == "Implementation documentation."
    assert answer.source_path == (tmp_path / "cython/sample.pyx").resolve()
    assert answer.line == 1
    assert {path.suffix for path in result.source_files} >= {".pxd", ".pyx"}


def test_cimports_use_configured_include_directories(document_module, tmp_path: Path) -> None:
    result = document_module(
        {
            "sample.pxd": (
                "from dependency cimport Number\n"
                "cdef Number convert(Number value)\n"
            )
        },
        include_files={"dependency.pxd": "ctypedef int Number\n"},
    )

    assert any(item.qualified_name == "sample.convert" for item in result.declarations)
    assert (tmp_path / "include/dependency.pxd").resolve() in result.source_files
    assert not any(issue.code == "unresolved-cimport" for issue in result.issues)


def test_missing_cimport_is_a_located_warning_without_hiding_other_declarations(
    document_module, tmp_path: Path
) -> None:
    result = document_module(
        {
            "sample.pyx": (
                "from missing_dependency cimport Missing\n"
                "cpdef int unaffected(int value):\n"
                "    return value\n"
            )
        }
    )

    diagnostic = next(
        issue for issue in result.issues if issue.code == "unresolved-cimport"
    )
    assert diagnostic.severity == "warning"
    assert diagnostic.source_path == (tmp_path / "cython/sample.pyx").resolve()
    assert diagnostic.line == 1
    assert any(item.qualified_name == "sample.unaffected" for item in result.declarations)


def test_signature_mismatch_reports_warning_and_retains_pxd_declaration(
    document_module,
) -> None:
    result = document_module(
        {
            "sample.pxd": "cdef int calculate(int value)\n",
            "sample.pyx": (
                "cdef long calculate(long value):\n"
                "    return value\n"
            ),
        }
    )

    diagnostic = next(
        issue
        for issue in result.issues
        if issue.code == "implementation-signature-mismatch"
    )
    assert diagnostic.severity == "warning"
    assert any(item.qualified_name == "sample.calculate" for item in result.declarations)


def test_nested_extension_members_are_selected_and_private_members_are_filtered(
    document_module,
) -> None:
    files = {
        "sample.pxd": (
            "cdef class Container:\n"
            "    cdef int value\n"
            "    cpdef int read(self)\n"
            "    cdef int _hidden(self)\n"
        )
    }

    default_result = document_module(files)
    visible_names = {item.qualified_name for item in default_result.declarations}
    assert "sample.Container" in visible_names
    assert "sample.Container.value" in visible_names
    assert "sample.Container.read" in visible_names
    assert "sample.Container._hidden" not in visible_names

    selected_result = document_module(files, members=("Container",))
    selected_names = {item.qualified_name for item in selected_result.declarations}
    assert selected_names == {
        "sample.Container",
        "sample.Container.value",
        "sample.Container.read",
    }


def test_paired_sources_keep_pyx_only_python_declarations(
    document_module, tmp_path: Path
) -> None:
    result = document_module(
        {
            "sample.pxd": (
                "cdef class Container:\n"
                "    cpdef int read(self)\n"
                "cpdef int answer(int value)\n"
            ),
            "sample.pyx": (
                "cdef class Container:\n"
                "    cpdef int read(self):\n"
                "        return 1\n"
                "    def describe(self):\n"
                '        """Describe the container."""\n'
                "        return 'container'\n"
                "\n"
                "cpdef int answer(int value):\n"
                '    """Implementation documentation."""\n'
                "    return value\n"
                "\n"
                "def greet(name):\n"
                '    """Greet someone."""\n'
                "    return name\n"
                "\n"
                "class Widget:\n"
                '    """A Python class."""\n'
                "    def close(self):\n"
                '        """Close it."""\n'
                "        pass\n"
            ),
        }
    )

    names = [item.qualified_name for item in result.declarations]
    declarations = {item.qualified_name: item for item in result.declarations}
    for name in (
        "sample.Container",
        "sample.Container.read",
        "sample.answer",
        "sample.Container.describe",
        "sample.greet",
        "sample.Widget",
        "sample.Widget.close",
    ):
        assert name in declarations, f"{name} missing; got {names}"
    assert len(names) == len(set(names)), f"duplicate declarations: {names}"
    assert declarations["sample.answer"].docstring == "Implementation documentation."
    assert declarations["sample.greet"].docstring == "Greet someone."
    assert declarations["sample.greet"].source_path == (tmp_path / "cython/sample.pyx").resolve()
    assert declarations["sample.Widget"].kind == "python_class"
    assert declarations["sample.Widget.close"].member_parent == "sample.Widget"
    assert declarations["sample.Container.describe"].member_parent == "sample.Container"
    assert names.index("sample.answer") < names.index("sample.greet"), names


def test_python_declarations_are_parsed_from_pyx(document_module, tmp_path: Path) -> None:
    result = document_module(
        {
            "sample.pyx": (
                "def greet(name: str, punctuation='!') -> str:\n"
                '    """Greet someone."""\n'
                "    return name + punctuation\n"
                "\n"
                "class Widget:\n"
                '    """A Python class."""\n'
                "    def close(self, timeout: int = 1) -> None:\n"
                '        """Close it."""\n'
                "        pass\n"
                "\n"
                "cdef class CContainer:\n"
                "    def method(self, value=None):\n"
                "        return value\n"
            )
        }
    )

    declarations = {item.qualified_name: item for item in result.declarations}
    greet = declarations["sample.greet"]
    widget = declarations["sample.Widget"]
    close = declarations["sample.Widget.close"]
    method = declarations["sample.CContainer.method"]

    assert greet.kind == "function"
    assert greet.signature == "def greet(name: str, punctuation='!') -> str"
    assert greet.docstring == "Greet someone."
    assert greet.source_path == (tmp_path / "cython/sample.pyx").resolve()
    assert greet.line == 1

    assert widget.kind == "python_class"
    assert widget.signature == "class Widget"
    assert widget.docstring == "A Python class."

    assert close.kind == "function"
    assert close.member_parent == "sample.Widget"
    assert close.signature == "def close(self, timeout: int=1) -> None"
    assert close.docstring == "Close it."

    assert method.kind == "function"
    assert method.member_parent == "sample.CContainer"


def test_python_class_selection_includes_public_methods_only(document_module) -> None:
    files = {
        "sample.pyx": (
            "class Widget:\n"
            "    def close(self):\n"
            "        pass\n"
            "    def _hidden(self):\n"
            "        pass\n"
        )
    }

    default_result = document_module(files)
    assert {item.qualified_name for item in default_result.declarations} == {
        "sample.Widget",
        "sample.Widget.close",
    }

    selected_result = document_module(files, members=("Widget",))
    assert {item.qualified_name for item in selected_result.declarations} == {
        "sample.Widget",
        "sample.Widget.close",
    }

    private_result = document_module(files, include_private=True)
    assert "sample.Widget._hidden" in {
        item.qualified_name for item in private_result.declarations
    }


@pytest.mark.parametrize(
    ("include_private", "include_extern", "expected"),
    [
        (False, False, {"sample.public"}),
        (True, False, {"sample.public", "sample._private"}),
        (False, True, {"sample.public", "sample.external"}),
        (True, True, {"sample.public", "sample._private", "sample.external"}),
    ],
)
def test_private_and_extern_options_are_independent(
    document_module,
    include_private: bool,
    include_extern: bool,
    expected: set[str],
) -> None:
    result = document_module(
        {
            "sample.pxd": (
                "cpdef int public(int value)\n"
                "cpdef int _private(int value)\n"
                'cdef extern from "header.h":\n'
                "    int external(int value)\n"
            )
        },
        include_private=include_private,
        include_extern=include_extern,
    )

    assert {item.qualified_name for item in result.declarations} == expected


def test_malformed_source_has_a_located_error(document_module, tmp_path: Path) -> None:
    result = document_module({"sample.pyx": "cpdef int broken(:\n"})

    diagnostic = next(issue for issue in result.issues if issue.severity == "error")
    assert diagnostic.source_path == (tmp_path / "cython/sample.pyx").resolve()
    assert diagnostic.line == 1
    assert diagnostic.raw_message
    assert result.raw_diagnostics


def test_parse_failure_does_not_affect_a_subsequent_valid_parse(
    document_module,
) -> None:
    failed = document_module({"sample.pyx": "cpdef int broken(:\n"})
    recovered = document_module(
        {
            "sample.pyx": (
                "cpdef int answer(int value):\n"
                "    return value\n"
            )
        }
    )

    assert any(issue.severity == "error" for issue in failed.issues)
    assert [item.qualified_name for item in recovered.declarations] == [
        "sample.answer"
    ]
    assert not any(issue.severity == "error" for issue in recovered.issues)


def test_nested_python_classes_are_qualified_by_their_enclosing_class(
    document_module,
) -> None:
    result = document_module(
        {
            "sample.pyx": (
                "class Outer:\n"
                '    """An outer class."""\n'
                "    def run(self):\n"
                "        pass\n"
                "    class Inner:\n"
                '        """A nested class."""\n'
                "        def m(self):\n"
                "            pass\n"
                "\n"
                "cdef class Native:\n"
                "    def method(self):\n"
                "        pass\n"
            )
        }
    )

    parents = {item.qualified_name: item.member_parent for item in result.declarations}
    assert parents == {
        "sample.Outer": None,
        "sample.Outer.run": "sample.Outer",
        "sample.Outer.Inner": "sample.Outer",
        "sample.Outer.Inner.m": "sample.Outer.Inner",
        "sample.Native": None,
        "sample.Native.method": "sample.Native",
    }


# --- Module docstrings ---------------------------------------------------------------

MODULE_DOC_PYX = (
    "# A comment.\n"
    "\n"
    '"""Implementation module.\n'
    "\n"
    'More text."""\n'
    "\n"
    "def f():\n"
    "    pass\n"
)
IMPLEMENTATION_DOC = "Implementation module.\n\nMore text."
MODULE_DOC_PXD = '"""Declaration module."""\n\ncdef int g(int x)\n'


@pytest.mark.parametrize(
    ("files", "expected_doc", "expected_file", "expected_line"),
    [
        ({"sample.pyx": MODULE_DOC_PYX}, IMPLEMENTATION_DOC, "sample.pyx", 3),
        ({"sample.pxd": MODULE_DOC_PXD}, "Declaration module.", "sample.pxd", 1),
        (
            {"sample.pxd": MODULE_DOC_PXD, "sample.pyx": MODULE_DOC_PYX},
            IMPLEMENTATION_DOC,
            "sample.pyx",
            3,
        ),
        (
            {"sample.pxd": MODULE_DOC_PXD, "sample.pyx": "def f():\n    pass\n"},
            "Declaration module.",
            "sample.pxd",
            1,
        ),
    ],
)
def test_module_docstring_comes_from_the_pyx_then_the_pxd(
    document_module,
    files: dict[str, str],
    expected_doc: str,
    expected_file: str,
    expected_line: int,
) -> None:
    result = document_module(files)

    assert result.module_docstring == expected_doc
    assert result.module_docstring_path is not None
    assert result.module_docstring_path.name == expected_file
    assert result.module_docstring_line == expected_line


@pytest.mark.parametrize(
    "files",
    [
        {"sample.pyx": "def f():\n    pass\n"},
        {"sample.pxd": "cdef int g(int x)\n"},
        {"sample.pyx": '""""""\ndef f():\n    pass\n'},
        {"sample.pyx": 'def f():\n    """Function doc, not module doc."""\n'},
    ],
)
def test_module_without_a_docstring_reports_none(document_module, files) -> None:
    result = document_module(files)

    assert result.module_docstring is None
    assert result.module_docstring_path is None
    assert result.module_docstring_line is None


# --- Class bases ---------------------------------------------------------------------

BASES_PYX = (
    "from geometry cimport Shape\n"
    "cimport geometry\n"
    "import collections\n"
    "\n"
    "cdef class A:\n"
    "    pass\n"
    "\n"
    "cdef class B(A):\n"
    "    pass\n"
    "\n"
    "cdef class C(Shape):\n"
    "    pass\n"
    "\n"
    "cdef class D(geometry.Shape):\n"
    "    pass\n"
    "\n"
    "cdef class L(list):\n"
    "    pass\n"
    "\n"
    "class P(A):\n"
    "    pass\n"
    "\n"
    "class Q(collections.OrderedDict, Exception):\n"
    "    pass\n"
    "\n"
    "class R:\n"
    "    pass\n"
    "\n"
    "class S(P):\n"
    "    pass\n"
)


def _bases_by_class(result) -> dict[str, tuple]:
    return {
        item.qualified_name: item.bases
        for item in result.declarations
        # Classes derived from an exception (``sample.Q``) are ``exception``s.
        if item.kind in ("extension_type", "python_class", "exception")
    }


def test_class_bases_are_recorded_for_extension_types_and_python_classes(
    document_module,
) -> None:
    from cython_sphinx_plugin.cython_core import ClassBase

    result = document_module(
        {"sample.pyx": BASES_PYX},
        include_files={"geometry.pxd": "cdef class Shape:\n    cdef double width\n"},
    )

    assert not [issue for issue in result.issues if issue.severity == "error"]
    assert _bases_by_class(result) == {
        "sample.A": (),
        "sample.B": (ClassBase("A", "sample.A", "sample"),),
        "sample.C": (ClassBase("geometry.Shape", "geometry.Shape", "geometry"),),
        "sample.D": (ClassBase("geometry.Shape", "geometry.Shape", "geometry"),),
        "sample.L": (ClassBase("list", None, None),),
        "sample.P": (ClassBase("A", "sample.A", "sample"),),
        "sample.Q": (
            ClassBase("collections.OrderedDict", None, None),
            ClassBase("Exception", None, None),
        ),
        "sample.R": (),
        "sample.S": (ClassBase("P", "sample.P", "sample"),),
    }


def test_class_bases_declared_in_the_pxd_survive_the_merge_with_the_pyx(
    document_module,
) -> None:
    from cython_sphinx_plugin.cython_core import ClassBase

    result = document_module(
        {
            "sample.pxd": "cdef class A:\n    pass\n\ncdef class B(A):\n    pass\n",
            "sample.pyx": (
                "cdef class A:\n"
                '    """Base."""\n'
                "\n"
                "cdef class B(A):\n"
                '    """Derived."""\n'
            ),
        }
    )

    bases = _bases_by_class(result)
    assert bases == {"sample.A": (), "sample.B": (ClassBase("A", "sample.A", "sample"),)}
    derived = next(item for item in result.declarations if item.qualified_name == "sample.B")
    assert derived.docstring == "Derived."


def test_cython_defaults_classes_are_not_documented(document_module) -> None:
    # Cython stores the runtime defaults of these functions in internal
    # ``__pyx_defaults`` extension types; they are not part of the module's API.
    source = (
        "def f(x=[], *, y={}):\n"
        '    """F."""\n'
        "\n"
        "cdef class Box:\n"
        '    """Box."""\n'
        "    def m(self, a=[]):\n"
        '        """M."""\n'
        "\n"
        "def outer():\n"
        "    def inner(q=[]):\n"
        "        pass\n"
        "    return inner\n"
    )

    result = document_module({"sample.pyx": source}, include_private=True)

    names = {entry.declaration.qualified_name for entry in result.entries}
    assert not [name for name in names if "__pyx_" in name]
    assert {"sample.f", "sample.Box", "sample.Box.m", "sample.outer"} <= names


def test_cython_closure_classes_are_not_documented(document_module) -> None:
    # Closures, generators, and lambdas keep their variables in internal
    # ``__pyx_scope_struct`` extension types, with one field per variable.
    source = (
        "def outer(n):\n"
        '    """Outer."""\n'
        "    def inner():\n"
        "        return n\n"
        "    return inner\n"
        "\n"
        "def gen():\n"
        '    """Gen."""\n'
        "    yield 1\n"
        "\n"
        "cdef class Box:\n"
        '    """Box."""\n'
        "    def m(self):\n"
        '        """M."""\n'
        "        return [lambda: self for _ in range(2)]\n"
    )

    result = document_module({"sample.pyx": source}, include_private=True)

    names = {entry.declaration.qualified_name for entry in result.entries}
    assert not [name for name in names if "__pyx_" in name]
    assert {"sample.outer", "sample.gen", "sample.Box", "sample.Box.m"} <= names
