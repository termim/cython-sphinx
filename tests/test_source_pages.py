"""Highlighted Cython source pages for [source] links."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
from pathlib import Path

from support import PROJECT_ROOT, SOURCE_ROOT, assert_sphinx_success, build_sphinx

GEO_PYX = '''"""Geometry."""

cdef struct Point:
    double x
    double y

def norm(p,
         scale=1.0):
    """Norm."""
    return scale

cdef class Box:
    """Box."""

    cpdef double area(self):
        """Area."""
        return 0.0
'''
INDEX = "Test\n====\n\n.. autocython:: geo\n   :members:\n"
TOCTREE = "Test\n====\n\n.. toctree::\n\n   a\n   b\n"
VIEWCODE = ["sphinx.ext.viewcode"]
LINES = ['<div class="highlight"><pre>', "a\n", "b\n", "c\n", "</pre></div>"]


def _project(make_sphinx_project, *, pages=None, files=None, **options) -> Path:
    options.setdefault("extensions", VIEWCODE)
    return make_sphinx_project(
        cython_files=files or {"geo.pyx": GEO_PYX},
        pages=pages or {"index.rst": INDEX},
        **options,
    )


def _page(project: Path, name: str = "geo.pyx", output: str = "html-1") -> str:
    path = project / "_build" / output / "_cython_modules" / f"{name}.html"
    return path.read_text(encoding="utf-8")


def _build(project: Path, **options) -> subprocess.CompletedProcess[str]:
    result = build_sphinx(project, **options)
    assert_sphinx_success(result)
    return result


def _build_with(project: Path, builder: str) -> subprocess.CompletedProcess[str]:
    """Build with another builder; ``build_sphinx`` always uses ``html``."""
    output = project / "_build" / builder
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(SOURCE_ROOT), environment.get("PYTHONPATH")])
    )
    return subprocess.run(
        [
            sys.executable,
            "-P",
            "-m",
            "sphinx",
            "-b",
            builder,
            "-W",
            "-d",
            str(project / "_build" / f"doctrees-{builder}"),
            "-c",
            str(project),
            str(project / "docs"),
            str(output),
        ],
        cwd=PROJECT_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def _wrap(blocks) -> str:
    from cython_sphinx_plugin.sphinx.source_links import wrap_blocks

    return "".join(wrap_blocks(list(LINES), blocks))


def test_wrap_blocks_nested() -> None:
    html = _wrap([(1, 3, "outer", "#o"), (2, 3, "inner", "#i")])

    positions = [
        html.index('id="outer"'),
        html.index("a\n"),
        html.index('id="inner"'),
        html.index("b\n"),
        html.index("c\n"),
    ]
    assert positions == sorted(positions)
    assert html[html.index("c\n") :].count("</div>") == 3  # two blocks and the <pre>


def test_wrap_blocks_same_start_outer_first() -> None:
    html = _wrap([(1, 1, "field", "#f"), (1, 3, "struct", "#s")])

    assert html.index('id="struct"') < html.index('id="field"')


def test_wrap_blocks_clamps_end() -> None:
    from cython_sphinx_plugin.sphinx.source_links import wrap_blocks

    lines = wrap_blocks(list(LINES), [(2, 99, "x", "#x")])

    assert "</div>" in lines[3]
    assert lines[4] == LINES[4]


def test_wrap_blocks_backlink() -> None:
    assert '<a class="viewcode-back" href="#x">[docs]</a>' in _wrap([(2, 2, "x", "#x")])


def test_source_page_is_written(make_sphinx_project) -> None:
    project = _project(make_sphinx_project)
    _build(project)
    page = _page(project)

    assert '<div class="viewcode-block" id="geo.norm">' in page
    assert '<span class="k">cdef</span>' in page
    assert re.search(
        r'<a class="viewcode-back" href="\.\./index\.html#cython-function-[0-9a-f]{16}">',
        page,
    )


def test_blocks_nest(make_sphinx_project) -> None:
    project = _project(make_sphinx_project)
    _build(project)
    page = _page(project)

    assert page.index('id="geo.Box"') < page.index('id="geo.Box.area"')
    assert page.count("<div") == page.count("</div>")


def test_index_page_lists_sources(make_sphinx_project) -> None:
    project = _project(make_sphinx_project)
    _build(project)

    assert 'href="geo.pyx.html"' in _page(project, "index")


def test_package_source_page(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project,
        files={"pkg/__init__.pyx": '"""Pkg."""\n', "pkg/geo.pyx": GEO_PYX},
        pages={"index.rst": "Test\n====\n\n.. autocython:: pkg.geo\n   :members:\n"},
    )
    _build(project)

    assert 'href="../../index.html#' in _page(project, "pkg/geo.pyx")


def test_line_numbers_follow_viewcode(make_sphinx_project) -> None:
    plain = _project(make_sphinx_project)
    _build(plain)
    assert 'class="linenos"' not in _page(plain)

    numbered = _project(make_sphinx_project, conf_extra="viewcode_line_numbers = True\n")
    _build(numbered, output_name="numbered")
    assert 'class="linenos"' in _page(numbered, output="numbered")


def test_no_pages_when_links_off(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, extensions=[])
    _build(project)

    assert not (project / "_build" / "html-1" / "_cython_modules").exists()


def test_no_pages_for_singlehtml(make_sphinx_project) -> None:
    project = _project(make_sphinx_project)
    result = _build_with(project, "singlehtml")

    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-4000:]
    assert not (project / "_build" / "singlehtml" / "_cython_modules").exists()


def _two_pages(make_sphinx_project, b_page: str) -> Path:
    return _project(
        make_sphinx_project,
        pages={
            "index.rst": TOCTREE,
            "a.rst": "A\n=\n\n.. cython:autofunction:: geo.norm\n",
            "b.rst": b_page,
        },
    )


def test_incremental_build_drops_removed_blocks(make_sphinx_project) -> None:
    project = _two_pages(make_sphinx_project, "B\n=\n\n.. cython:autoclass:: geo.Box\n")
    _build(project)
    assert 'id="geo.Box"' in _page(project)

    (project / "docs" / "b.rst").write_text("B\n=\n", encoding="utf-8")
    _build(project)
    page = _page(project)
    assert 'id="geo.norm"' in page
    assert 'id="geo.Box"' not in page


def test_parallel_build_writes_both_blocks(make_sphinx_project) -> None:
    project = _two_pages(make_sphinx_project, "B\n=\n\n.. cython:autoclass:: geo.Box\n")
    _build(project, workers=2, output_name="parallel")
    page = _page(project, output="parallel")

    assert 'id="geo.norm"' in page
    assert 'id="geo.Box"' in page


def test_block_survives_when_owner_doc_is_removed(make_sphinx_project) -> None:
    project = _two_pages(make_sphinx_project, "B\n=\n\n.. cython:autofunction:: geo.norm\n")
    first = build_sphinx(project, warning_is_error=False)
    assert first.returncode == 0, first.stdout[-4000:] + first.stderr[-4000:]
    assert "duplicate" in (first.stdout + first.stderr).lower()
    assert 'href="../a.html#' in _page(project)

    (project / "docs" / "a.rst").write_text("A\n=\n", encoding="utf-8")
    second = build_sphinx(project, warning_is_error=False)
    assert second.returncode == 0, second.stdout[-4000:] + second.stderr[-4000:]
    page = _page(project)
    assert 'id="geo.norm"' in page
    assert 'href="../b.html#' in page
    assert 'href="../a.html#' not in page


def test_lexer_errors_do_not_warn(caplog) -> None:
    from sphinx.highlighting import PygmentsBridge

    from cython_sphinx_plugin.sphinx.source_links import _highlight

    with caplog.at_level(logging.WARNING):
        html = _highlight(PygmentsBridge("html"), "x = 1 ! 2\n", False)

    assert "<pre>" in html
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
