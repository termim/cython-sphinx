"""Sphinx builds for autodoc coexistence, diagnostics, references, and rebuilds."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from support import (
    assert_sphinx_success,
    build_sphinx,
    cython_reference_types,
    cython_signatures,
)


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
                ".. autocython:: sample\n   :members:\n   :undoc-members:\n"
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
                ".. autocython:: sample\n   :members:\n   :undoc-members:\n"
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
                ".. autocython:: sample\n   :members:\n   :undoc-members:\n"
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
                ".. autocython:: sample\n   :members:\n   :undoc-members:\n"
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
                ".. autocython:: sample\n   :members:\n   :undoc-members:\n"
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
                ".. autocython:: sample\n   :members:\n   :undoc-members:\n"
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


def test_short_signature_style_preserves_qualified_targets(
    make_sphinx_project,
) -> None:
    cython_files = {
        "sample.pyx": (
            "def greet(name: str) -> str:\n"
            "    return name\n"
            "\n"
            "class Widget:\n"
            "    def close(self):\n"
            "        pass\n"
        ),
        "native.pxd": (
            "cdef class NativeWidget:\n"
            "    cdef int value\n"
            "    cpdef int read(self)\n"
        ),
    }
    pages = {
        "index.rst": (
            "API\n===\n\n"
            ".. toctree::\n\n"
            "   api\n"
            "   guide\n"
        ),
        "api.rst": (
            "Declarations\n============\n\n"
            ".. autocython:: sample\n   :members:\n   :undoc-members:\n\n"
            ".. autocython:: native\n   :members:\n   :undoc-members:\n"
        ),
        "guide.rst": (
            "Guide\n=====\n\n"
            "See :cython:func:`sample.greet`, "
            ":cython:class:`sample.Widget`, "
            ":cython:func:`sample.Widget.close`, "
            ":cython:type:`native.NativeWidget`, "
            ":cython:field:`native.NativeWidget.value`, and "
            ":cython:func:`native.NativeWidget.read`.\n"
        ),
    }
    qualified_project = make_sphinx_project(
        cython_files=cython_files,
        pages=pages,
        cython_signature_style="qualified",
    )
    qualified_result = build_sphinx(
        qualified_project,
        output_name="style-qualified",
    )
    assert_sphinx_success(qualified_result)
    qualified_api = _html(
        qualified_project,
        "api.html",
        "style-qualified",
    )
    qualified_guide = _html(
        qualified_project,
        "guide.html",
        "style-qualified",
    )

    short_project = make_sphinx_project(
        cython_files=cython_files,
        pages=pages,
        cython_signature_style="short",
    )
    short_result = build_sphinx(short_project, output_name="style-short")
    assert_sphinx_success(short_result)
    short_api = _html(short_project, "api.html", "style-short")
    short_guide = _html(short_project, "guide.html", "style-short")

    assert "sample.greet" in qualified_api
    assert "sample.Widget.close" in qualified_api
    assert "native.NativeWidget.value" in qualified_api
    assert "sample.greet" not in short_api
    assert "greet" in short_api
    assert "Widget.close" in short_api
    assert "NativeWidget.value" in short_api
    target_ids = lambda text: set(re.findall(r'id="(cython-[^"]+)"', text))
    references = lambda text: set(
        re.findall(r'href="([^"]*#cython-[^"]+)"', text)
    )
    assert target_ids(qualified_api) == target_ids(short_api)
    assert references(qualified_guide) == references(short_guide)
    assert references(short_guide)


def test_signature_style_directive_option_overrides_global_setting(
    make_sphinx_project,
) -> None:
    cython_files = {"sample.pxd": "cpdef int greet(int value)\n"}
    short_pages = {
        "index.rst": (
            "API\n===\n\n"
            ".. autocython:: sample\n   :members:\n   :undoc-members:\n"
            "   :signature-style: short\n"
        )
    }
    project = make_sphinx_project(
        cython_files=cython_files,
        pages=short_pages,
        cython_signature_style="qualified",
    )
    short_result = build_sphinx(project, output_name="override-short")
    assert_sphinx_success(short_result)
    short_signatures = cython_signatures(_html(project, build_name="override-short"))
    assert len(short_signatures) == 1, short_signatures
    assert re.search(r"\bgreet\(", short_signatures[0]), short_signatures
    assert "sample." not in short_signatures[0], short_signatures

    qualified_pages = {
        "index.rst": (
            "API\n===\n\n"
            ".. autocython:: sample\n   :members:\n   :undoc-members:\n"
            "   :signature-style: qualified\n"
        )
    }
    project = make_sphinx_project(
        cython_files=cython_files,
        pages=qualified_pages,
        cython_signature_style="short",
    )
    qualified_result = build_sphinx(project, output_name="override-qualified")
    assert_sphinx_success(qualified_result)
    qualified_signatures = cython_signatures(
        _html(project, build_name="override-qualified")
    )
    assert len(qualified_signatures) == 1, qualified_signatures
    assert "sample.greet(" in qualified_signatures[0], qualified_signatures


@pytest.mark.parametrize(
    ("global_style", "directive_style", "diagnostic"),
    [
        ("invalid", None, "Invalid cython_signature_style"),
        (None, "invalid", "Signature style must be one of: qualified, short."),
    ],
)
def test_invalid_signature_styles_emit_errors_without_fallback(
    make_sphinx_project,
    global_style: str | None,
    directive_style: str | None,
    diagnostic: str,
) -> None:
    directive = ".. autocython:: sample\n   :members:\n   :undoc-members:\n"
    if directive_style is not None:
        directive += f"   :signature-style: {directive_style}\n"
    project = make_sphinx_project(
        cython_files={"sample.pxd": "cpdef int greet(int value)\n"},
        pages={"index.rst": f"API\n===\n\n{directive}"},
        cython_signature_style=global_style,
    )

    result = build_sphinx(project)
    diagnostics = result.stdout + result.stderr
    assert result.returncode != 0, diagnostics
    assert diagnostic in diagnostics
    output = project / "_build" / "html-1" / "index.html"
    if output.exists():
        assert "cython-function-" not in output.read_text(encoding="utf-8")


def test_duplicate_cython_targets_emit_a_warning(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"sample.pxd": "cpdef int answer(int value)\n"},
        pages={
            "index.rst": (
                "Declarations\n============\n\n"
                ".. autocython:: sample\n   :members:\n   :undoc-members:\n\n"
                ".. autocython:: sample\n   :members:\n   :undoc-members:\n"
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


MYST_SAMPLE_PYX = (
    "cpdef int answer(int value):\n"
    '    """Return the answer."""\n'
    "    return value\n"
    "\n"
    "cdef class Point:\n"
    '    """A point."""\n'
    "    cdef public double x\n"
    "\n"
    "class Widget:\n"
    '    """A Python class."""\n'
)


def test_myst_page_renders_autocython_and_resolves_references(
    make_sphinx_project,
) -> None:
    pytest.importorskip("myst_parser")
    project = make_sphinx_project(
        cython_files={"sample.pyx": MYST_SAMPLE_PYX},
        extensions=["myst_parser"],
        pages={
            "index.md": (
                "# API\n\n"
                "```{autocython} sample\n:members:\n:undoc-members:\n```\n\n"
                "See {cython:func}`sample.answer`, {cython:type}`sample.Point` and "
                "{cython:class}`sample.Widget`.\n"
            )
        },
    )

    result = build_sphinx(project)
    assert_sphinx_success(result)
    html = _html(project)
    assert ".. cython:" not in html, "generated reStructuredText rendered as text"
    for object_type in ("function", "type", "class"):
        assert re.search(rf'href="[^"]*#cython-{object_type}-[^"]+"', html), (
            f"no resolved {object_type} cross-reference in the MyST page"
        )
    assert "Return the answer." in html


def test_duplicate_cython_targets_in_a_myst_page_emit_a_warning(
    make_sphinx_project,
) -> None:
    pytest.importorskip("myst_parser")
    project = make_sphinx_project(
        cython_files={"sample.pxd": "cpdef int answer(int value)\n"},
        extensions=["myst_parser"],
        pages={
            "index.md": (
                "# Declarations\n\n"
                "```{autocython} sample\n:members:\n:undoc-members:\n```\n\n"
                "```{autocython} sample\n:members:\n:undoc-members:\n```\n"
            )
        },
    )

    result = build_sphinx(project, warning_is_error=False)
    diagnostics = result.stdout + result.stderr

    assert result.returncode == 0, diagnostics
    assert "Duplicate Cython target sample.answer (function)" in diagnostics


def test_rst_and_myst_pages_cross_reference_each_other_in_parallel(
    make_sphinx_project,
) -> None:
    pytest.importorskip("myst_parser")
    project = make_sphinx_project(
        cython_files={
            "first.pyx": "cpdef int one(int value):\n    return value\n",
            "second.pyx": "cpdef int two(int value):\n    return value\n",
        },
        extensions=["myst_parser"],
        pages={
            "index.rst": (
                "API\n===\n\n"
                ".. toctree::\n\n"
                "   markdown\n\n"
                ".. autocython:: first\n   :members:\n   :undoc-members:\n\n"
                "See :cython:func:`second.two`.\n"
            ),
            "markdown.md": (
                "# Markdown\n\n"
                "```{autocython} second\n:members:\n:undoc-members:\n```\n\n"
                "See {cython:func}`first.one`.\n"
            ),
        },
    )

    result = build_sphinx(project, workers=2, output_name="parallel")
    assert_sphinx_success(result)
    index = _html(project, build_name="parallel")
    markdown = _html(project, "markdown.html", build_name="parallel")
    assert re.search(r'href="markdown.html#cython-function-[^"]+"', index), index
    assert re.search(r'href="index.html#cython-function-[^"]+"', markdown), markdown


def test_myst_page_applies_members_and_signature_style_options(
    make_sphinx_project,
) -> None:
    pytest.importorskip("myst_parser")
    project = make_sphinx_project(
        cython_files={"sample.pyx": MYST_SAMPLE_PYX},
        extensions=["myst_parser"],
        pages={
            "index.md": (
                "# API\n\n"
                "```{autocython} sample\n:members:\n:undoc-members:\n"
                ":members: answer\n"
                ":signature-style: short\n"
                "```\n\n"
                "See {cython:func}`sample.answer`.\n"
            )
        },
    )

    result = build_sphinx(project)
    assert_sphinx_success(result)
    html = _html(project)
    assert re.search(r'href="[^"]*#cython-function-[^"]+"', html), html
    signatures = cython_signatures(html)
    assert len(signatures) == 1, (
        f":members: answer should render only answer, not Point or Widget: {signatures}"
    )
    (signature,) = signatures
    assert re.search(r"\banswer\(", signature), signature
    assert "sample." not in signature, (
        f"short signature style should drop the module path: {signature}"
    )


@pytest.mark.parametrize(
    ("page_name", "page", "extensions"),
    [
        (
            "index.rst",
            "API\n===\n\n.. autocython:: broken\n   :members:\n   :undoc-members:\n",
            (),
        ),
        (
            "index.md",
            "# API\n\n```{autocython} broken\n:members:\n:undoc-members:\n```\n",
            ("myst_parser",),
        ),
    ],
    ids=["rst", "myst"],
)
def test_docstring_markup_warning_points_at_the_cython_source_line(
    make_sphinx_project, page_name: str, page: str, extensions: tuple[str, ...]
) -> None:
    if extensions:
        pytest.importorskip("myst_parser")
    project = make_sphinx_project(
        cython_files={
            "broken.pyx": (
                "cpdef int one(int value):\n"
                '    """Return one.\n'
                "\n"
                "    *unclosed emphasis\n"
                '    """\n'
                "    return value\n"
            )
        },
        extensions=list(extensions),
        pages={page_name: page},
    )

    result = build_sphinx(project, warning_is_error=False)
    diagnostics = result.stdout + result.stderr
    warnings = [
        line
        for line in diagnostics.splitlines()
        if "WARNING: Inline emphasis start-string" in line
    ]

    assert result.returncode == 0, diagnostics
    assert warnings, diagnostics
    assert all("broken.pyx:4: WARNING" in line for line in warnings), warnings


def test_paired_source_docstring_warning_points_at_the_pyx_line(
    make_sphinx_project,
) -> None:
    project = make_sphinx_project(
        cython_files={
            "paired.pxd": "cpdef int one(int value)\n",
            "paired.pyx": (
                "# implementation\n"
                "\n"
                "cpdef int one(int value):\n"
                '    """Return one.\n'
                "\n"
                "    *unclosed emphasis\n"
                '    """\n'
                "    return value\n"
            ),
        },
        pages={
            "index.rst": (
                "API\n===\n\n.. autocython:: paired\n   :members:\n   :undoc-members:\n"
            )
        },
    )

    result = build_sphinx(project, warning_is_error=False)
    diagnostics = result.stdout + result.stderr
    warnings = [
        line
        for line in diagnostics.splitlines()
        if "WARNING: Inline emphasis start-string" in line
    ]

    assert result.returncode == 0, diagnostics
    assert warnings, diagnostics
    assert all("paired.pyx:6: WARNING" in line for line in warnings), warnings


MULTI_LINE_HEADERS_PYX = (
    "def wrapped(a,\n"
    "            b):\n"
    '    """Return.\n'
    "\n"
    "    *unclosed emphasis\n"
    '    """\n'
    "\n"
    "\n"
    "cdef class C:\n"
    '    """C."""\n'
    "\n"
    "    cpdef method(self,\n"
    "                 a,\n"
    "                 b=1):\n"
    '        """Method.\n'
    "\n"
    "        *unclosed emphasis\n"
    '        """\n'
    "\n"
    "\n"
    "def deco(f):\n"
    '    """Return f."""\n'
    "    return f\n"
    "\n"
    "\n"
    "@deco\n"
    "def decorated(a,\n"
    "              b):\n"
    '    """Decorated.\n'
    "\n"
    "    *unclosed emphasis\n"
    '    """\n'
)


def test_docstring_warning_after_a_multi_line_header_points_at_its_line(
    make_sphinx_project,
) -> None:
    project = make_sphinx_project(
        cython_files={"multi.pyx": MULTI_LINE_HEADERS_PYX},
        pages={
            "index.rst": (
                "API\n===\n\n.. autocython:: multi\n   :members:\n   :undoc-members:\n"
            )
        },
    )

    result = build_sphinx(project, warning_is_error=False)
    diagnostics = result.stdout + result.stderr
    warnings = [
        line
        for line in diagnostics.splitlines()
        if "WARNING: Inline emphasis start-string" in line
    ]

    assert result.returncode == 0, diagnostics
    lines = {line.split(": WARNING")[0].rsplit("multi.pyx:", 1)[1] for line in warnings}
    # The problems are at lines 5, 17 and 31, after headers of two, three and two lines.
    assert lines == {"5", "17", "31"}, warnings

# --- cython:autoclass, cython:automethod, cython:autofunction ------------------------

OBJECT_PXD = (
    "cdef class Box:\n"
    "    cdef public int size\n"
    "    cpdef int grow(self, int amount)\n"
    "\n"
    "cpdef int area(int width, int height)\n"
)

OBJECT_PYX = (
    "cdef class Box:\n"
    '    """A box."""\n'
    "    cpdef int grow(self, int amount):\n"
    '        """Grow the box."""\n'
    "        return amount\n"
    "    def describe(self):\n"
    '        """Describe the box."""\n'
    "        return 'box'\n"
    "\n"
    "cpdef int area(int width, int height):\n"
    '    """Return the area."""\n'
    "    return width * height\n"
    "\n"
    "class Outer:\n"
    '    """An outer Python class."""\n'
    "    def run(self):\n"
    '        """Run it."""\n'
)

OBJECT_FILES = {"sample.pxd": OBJECT_PXD, "sample.pyx": OBJECT_PYX}


def test_single_object_directives_render_one_declaration_each(
    make_sphinx_project,
) -> None:
    project = make_sphinx_project(
        cython_files=OBJECT_FILES,
        pages={
            "index.rst": (
                "API\n===\n\n"
                ".. cython:autofunction:: sample.area\n\n"
                ".. cython:automethod:: sample.Box.grow\n\n"
                ".. cython:autoclass:: sample.Outer\n\n"
                "See :cython:func:`sample.area`, :cython:func:`sample.Box.grow`, and "
                ":cython:class:`sample.Outer`.\n"
            )
        },
    )

    result = build_sphinx(project)
    assert_sphinx_success(result)
    html = _html(project)
    signatures = cython_signatures(html)
    assert len(signatures) == 3, signatures
    assert signatures[0].startswith("cpdef int sample.area("), signatures
    assert "sample.Box.grow(" in signatures[1], signatures
    assert signatures[2] == "class sample.Outer", signatures
    assert "Return the area." in html
    assert cython_reference_types(html) == {"function", "class"}


@pytest.mark.parametrize(
    ("members", "expected", "reference", "reference_type"),
    [
        (None, ["sample.Box"], ":cython:type:`sample.Box`", "type"),
        (
            "",
            ["sample.Box", "sample.Box.describe", "sample.Box.grow", "sample.Box.size"],
            ":cython:field:`sample.Box.size`",
            "field",
        ),
        (
            "grow",
            ["sample.Box", "sample.Box.grow"],
            ":cython:func:`sample.Box.grow`",
            "function",
        ),
    ],
    ids=["no-members", "all-members", "named-member"],
)
def test_autoclass_members_option_selects_direct_members(
    make_sphinx_project,
    members: str | None,
    expected: list[str],
    reference: str,
    reference_type: str,
) -> None:
    option = (
        ""
        if members is None
        else f"   :members: {members}".rstrip() + "\n   :undoc-members:\n"
    )
    project = make_sphinx_project(
        cython_files=OBJECT_FILES,
        pages={
            "index.rst": (
                "API\n===\n\n"
                ".. cython:autoclass:: sample.Box\n"
                f"{option}\n"
                f"See {reference}.\n"
            )
        },
    )

    result = build_sphinx(project)
    assert_sphinx_success(result)
    html = _html(project)
    signatures = cython_signatures(html)
    rendered = [re.search(r"sample(?:\.\w+)+", sig).group(0) for sig in signatures]
    assert rendered == expected, signatures
    assert cython_reference_types(html) == {reference_type}, reference


def test_automethod_relative_target_with_module_and_short_style(
    make_sphinx_project,
) -> None:
    project = make_sphinx_project(
        cython_files=OBJECT_FILES,
        pages={
            "index.rst": (
                "API\n===\n\n"
                ".. cython:automethod:: Box.grow\n"
                "   :module: sample\n"
                "   :signature-style: short\n\n"
                "See :cython:func:`sample.Box.grow`.\n"
            )
        },
    )

    result = build_sphinx(project)
    assert_sphinx_success(result)
    html = _html(project)
    (signature,) = cython_signatures(html)
    assert "Box.grow(" in signature, signature
    assert "sample." not in signature, signature
    assert cython_reference_types(html) == {"function"}


@pytest.mark.parametrize(
    ("directive", "message"),
    [
        (
            ".. cython:autofunction:: sample.missing",
            "No Cython declaration named 'sample.missing' was found.",
        ),
        (
            ".. cython:automethod:: sample.Box.size",
            # Fields are labelled as autodoc labels them: attributes.
            "Cython 'sample.Box.size' is not a method (found: attribute).",
        ),
        (
            ".. cython:autoclass:: sample.area",
            "Cython 'sample.area' is not a class (found: function).",
        ),
    ],
    ids=["missing", "field-as-method", "function-as-class"],
)
def test_unknown_or_wrong_kind_target_warns_once_at_the_directive(
    make_sphinx_project, directive: str, message: str
) -> None:
    project = make_sphinx_project(
        cython_files=OBJECT_FILES,
        pages={"index.rst": f"API\n===\n\n{directive}\n"},
    )

    result = build_sphinx(project, warning_is_error=False)
    diagnostics = result.stdout + result.stderr
    warnings = [line for line in diagnostics.splitlines() if "WARNING:" in line]

    assert result.returncode == 0, diagnostics
    assert len(warnings) == 1, warnings
    assert message in warnings[0], warnings
    assert "index.rst:4" in warnings[0], warnings
    assert cython_signatures(_html(project)) == []


def test_autoclass_unmatched_member_warns_at_the_directive(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files=OBJECT_FILES,
        pages={
            "index.rst": (
                "API\n===\n\n"
                ".. cython:autoclass:: sample.Box\n"
                "   :members: grow, missing\n"
            )
        },
    )

    result = build_sphinx(project, warning_is_error=False)
    diagnostics = result.stdout + result.stderr
    warnings = [line for line in diagnostics.splitlines() if "WARNING:" in line]

    assert result.returncode == 0, diagnostics
    assert len(warnings) == 1, warnings
    assert "Cython member selection 'missing' matched no eligible declarations." in (
        warnings[0]
    )
    assert "index.rst:4" in warnings[0], warnings
    assert len(cython_signatures(_html(project))) == 2


def test_editing_pxd_rebuilds_single_object_directive_output(
    make_sphinx_project,
) -> None:
    project = make_sphinx_project(
        cython_files={"sample.pxd": "cpdef int area(int width)\n"},
        pages={"index.rst": "API\n===\n\n.. cython:autofunction:: sample.area\n"},
    )

    first = build_sphinx(project, output_name="incremental")
    assert_sphinx_success(first)
    assert "int width" in cython_signatures(_html(project, build_name="incremental"))[0]

    (project / "cython" / "sample.pxd").write_text(
        "cpdef int area(int height)\n", encoding="utf-8"
    )
    second = build_sphinx(project, output_name="incremental")
    assert_sphinx_success(second)
    (signature,) = cython_signatures(_html(project, build_name="incremental"))
    assert "int height" in signature, signature


def test_myst_page_renders_cython_autoclass(make_sphinx_project) -> None:
    pytest.importorskip("myst_parser")
    project = make_sphinx_project(
        cython_files=OBJECT_FILES,
        extensions=["myst_parser"],
        pages={
            "index.md": (
                "# API\n\n"
                "```{cython:autoclass} sample.Outer\n"
                ":members:\n"
                "```\n\n"
                "See {cython:func}`sample.Outer.run`.\n"
            )
        },
    )

    result = build_sphinx(project)
    assert_sphinx_success(result)
    html = _html(project)
    assert cython_signatures(html) == ["class sample.Outer", "def sample.Outer.run()"]
    assert cython_reference_types(html) == {"function"}


def test_autodoc_autoclass_coexists_with_cython_autoclass(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files=OBJECT_FILES,
        python_files={
            "runtime_api.py": (
                "class Runtime:\n"
                '    """Python-facing class."""\n'
            )
        },
        pages={
            "index.rst": (
                "API\n===\n\n"
                ".. autoclass:: runtime_api.Runtime\n\n"
                ".. cython:autoclass:: sample.Box\n"
            )
        },
    )

    result = build_sphinx(project)
    assert_sphinx_success(result)
    html = _html(project)
    assert "Python-facing class." in html
    assert cython_signatures(html) == ["cdef class sample.Box"]
