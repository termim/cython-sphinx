"""Sphinx builds for autodoc coexistence, diagnostics, references, and rebuilds."""

from __future__ import annotations

import re
from pathlib import Path

from support import assert_sphinx_success, build_sphinx


def _html(project: Path, page: str = "index.html", build_name: str = "html-1") -> str:
    return (project / "_build" / build_name / page).read_text(encoding="utf-8")


def test_autodoc_coexists_with_autocython_and_cross_references(
    make_sphinx_project,
) -> None:
    project = make_sphinx_project(
        cython_files={
            "sample.pxd": "cpdef int answer(int value)\n",
        },
        python_files={
            "runtime_api.py": (
                "def public(value):\n"
                '    """Python-facing API."""\n'
                "    return value\n"
            )
        },
        pages={
            "index.rst": (
                "API\n===\n\n"
                ".. toctree::\n\n"
                "   api\n"
                "   usage\n"
            ),
            "api.rst": (
                "Declarations\n============\n\n"
                ".. automodule:: runtime_api\n"
                   "   :members:\n\n"
                ".. autocython:: sample\n"
            ),
            "usage.rst": (
                "Usage\n=====\n\n"
                "See :cython:func:`sample.answer`.\n"
            ),
        },
    )

    result = build_sphinx(project)
    assert_sphinx_success(result)
    api_html = _html(project, "api.html")
    usage_html = _html(project, "usage.html")
    assert "Python-facing API." in api_html
    assert "sample.answer" in api_html
    assert re.search(r'href="api\.html#cython-function-[^"]+"', usage_html)


def test_configured_cimport_builds_without_warnings(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={
            "sample.pxd": (
                "from dependency cimport Number\n"
                "cdef Number convert(Number value)\n"
            )
        },
        include_files={"dependency.pxd": "ctypedef int Number\n"},
        pages={
            "index.rst": (
                "Declarations\n============\n\n"
                ".. autocython:: sample\n"
            )
        },
    )

    result = build_sphinx(project)
    assert_sphinx_success(result)
    assert "sample.convert" in _html(project)


def test_missing_cimport_warning_is_located_and_keeps_documentable_objects(
    make_sphinx_project,
) -> None:
    project = make_sphinx_project(
        cython_files={
            "sample.pyx": (
                "from missing_dependency cimport Missing\n"
                "cpdef int unaffected(int value):\n"
                "    return value\n"
            )
        },
        pages={
            "index.rst": (
                "Declarations\n============\n\n"
                ".. autocython:: sample\n"
            )
        },
    )

    result = build_sphinx(project, warning_is_error=False)
    diagnostics = result.stdout + result.stderr
    assert result.returncode == 0, diagnostics
    assert "missing_dependency.pxd" in diagnostics
    assert "sample.pyx:1" in diagnostics
    assert "sample.unaffected" in _html(project)


def test_editing_pxd_dependency_rebuilds_autocython_output(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"sample.pxd": "cdef int before(int value)\n"},
        pages={
            "index.rst": (
                "Declarations\n============\n\n"
                ".. autocython:: sample\n"
            )
        },
    )

    first = build_sphinx(project, output_name="incremental")
    assert_sphinx_success(first)
    first_html = _html(project, build_name="incremental")
    assert "sample.before" in first_html

    (project / "cython" / "sample.pxd").write_text(
        "cdef int after(int value)\n", encoding="utf-8"
    )
    second = build_sphinx(project, output_name="incremental")
    assert_sphinx_success(second)
    second_html = _html(project, build_name="incremental")
    assert "sample.after" in second_html
    assert "sample.before" not in second_html


def test_editing_included_pxd_dependency_rebuilds_autocython_output(
    make_sphinx_project,
) -> None:
    project = make_sphinx_project(
        cython_files={
            "sample.pxd": (
                "from dependency cimport Number\n"
                "cdef Number convert(Number value)\n"
            )
        },
        include_files={"dependency.pxd": "ctypedef int Number\n"},
        pages={
            "index.rst": (
                "Declarations\n============\n\n"
                ".. autocython:: sample\n"
            )
        },
    )

    first = build_sphinx(project, output_name="included-dependency")
    assert_sphinx_success(first)
    assert "sample.convert" in _html(project, build_name="included-dependency")

    (project / "include" / "dependency.pxd").write_text(
        "# Number is no longer declared\n", encoding="utf-8"
    )
    second = build_sphinx(
        project,
        warning_is_error=False,
        output_name="included-dependency",
    )
    diagnostics = second.stdout + second.stderr
    assert second.returncode == 0, diagnostics
    assert "dependency/Number.pxd" in diagnostics
    assert "sample.pxd:1" in diagnostics
    assert "sample.convert" in _html(project, build_name="included-dependency")


def test_serial_and_parallel_builds_have_equivalent_targets_and_references(
    make_sphinx_project,
) -> None:
    project = make_sphinx_project(
        cython_files={
            "sample.pxd": (
                "cdef class Widget:\n"
                "    cdef int value\n"
                "    cpdef int read(self)\n"
                "cpdef int answer(int value)\n"
            )
        },
        pages={
            "index.rst": (
                "API\n===\n\n"
                ".. toctree::\n\n"
                "   api\n"
                "   guide\n"
            ),
            "api.rst": (
                "Declarations\n============\n\n"
                ".. autocython:: sample\n"
            ),
            "guide.rst": (
                "Guide\n=====\n\n"
                "See :cython:func:`sample.answer` and "
                ":cython:type:`sample.Widget`.\n"
            ),
        },
    )

    serial = build_sphinx(project, workers=1, output_name="serial")
    parallel = build_sphinx(project, workers=2, output_name="parallel")
    assert_sphinx_success(serial)
    assert_sphinx_success(parallel)
    assert "doing serial read" not in (parallel.stdout + parallel.stderr).lower()

    serial_api = _html(project, "api.html", "serial")
    parallel_api = _html(project, "api.html", "parallel")
    serial_guide = _html(project, "guide.html", "serial")
    parallel_guide = _html(project, "guide.html", "parallel")
    targets = lambda text: set(re.findall(r'id="(cython-[^"]+)"', text))
    references = lambda text: set(
        re.findall(r'href="([^"]*#cython-[^"]+)"', text)
    )
    assert targets(serial_api) == targets(parallel_api)
    assert references(serial_guide) == references(parallel_guide)
    assert references(serial_guide)


def test_python_classes_functions_and_cross_references(
    make_sphinx_project,
) -> None:
    project = make_sphinx_project(
        cython_files={
            "sample.pyx": (
                "def greet(name: str) -> str:\n"
                '    """Greet someone."""\n'
                "    return name\n"
                "\n"
                "class Widget:\n"
                '    """A Python class."""\n'
                "    def close(self):\n"
                '        """Close it."""\n'
                "        pass\n"
            )
        },
        pages={
            "index.rst": (
                "API\n===\n\n"
                ".. autocython:: sample\n"
                "   :members: Widget, greet\n\n"
                "See :cython:class:`sample.Widget` and "
                ":cython:func:`sample.Widget.close`.\n"
            )
        },
    )

    result = build_sphinx(project)
    assert_sphinx_success(result)
    html = _html(project)
    assert "sample.greet" in html
    assert "sample.Widget" in html
    assert "sample.Widget.close" in html
    assert re.search(r'href="[^"]*#cython-class-[^"]+"', html)
    assert re.search(r'href="[^"]*#cython-function-[^"]+"', html)


def test_duplicate_cython_targets_emit_a_warning(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"sample.pxd": "cpdef int answer(int value)\n"},
        pages={
            "index.rst": (
                "Declarations\n============\n\n"
                ".. autocython:: sample\n\n"
                ".. autocython:: sample\n"
            )
        },
    )

    result = build_sphinx(project, warning_is_error=False)
    diagnostics = result.stdout + result.stderr

    assert result.returncode == 0, diagnostics
    assert "Duplicate Cython target sample.answer (function)" in diagnostics


def test_unresolved_cython_reference_emits_a_located_warning(
    make_sphinx_project,
) -> None:
    project = make_sphinx_project(
        pages={
            "index.rst": (
                "References\n==========\n\n"
                "See :cython:func:`missing.answer`.\n"
            )
        }
    )

    result = build_sphinx(project, warning_is_error=False)
    diagnostics = result.stdout + result.stderr

    assert result.returncode == 0, diagnostics
    assert "Unresolved Cython func cross-reference to 'missing.answer'." in diagnostics
    assert "index.rst:4" in diagnostics


def test_malformed_cython_domain_signature_emits_a_located_warning(
    make_sphinx_project,
) -> None:
    project = make_sphinx_project(
        pages={
            "index.rst": (
                "Declarations\n============\n\n"
                ".. cython:function:: cpdef int sample.broken\n"
            )
        }
    )

    result = build_sphinx(project, warning_is_error=False)
    diagnostics = result.stdout + result.stderr

    assert result.returncode == 0, diagnostics
    assert "Malformed Cython function signature" in diagnostics
    assert "index.rst:4" in diagnostics
