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
