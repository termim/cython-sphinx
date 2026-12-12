"""Source links: [source] after Cython objects, without importing modules."""

from __future__ import annotations

import os
import pickle
import shutil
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
# Box is declared in the .pxd too, so this fixture covers a .pxd-declared class.
GEO_PXD = (
    "#: A pair.\n"
    "cdef struct Pair:\n"
    "    int a  #: A.\n"
    "    int b  #: B.\n"
    "\n"
    "cdef class Box:\n"
    "    cpdef double area(self)\n"
)
INDEX = "Test\n====\n\n.. autocython:: geo\n   :members:\n"
BAD_SETTING = "cython_viewcode must be True, False or None; source links are off."
LINK = (
    r'<a class="reference internal" href="_cython_modules/geo\.pyx\.html#geo\.norm">'
    r'<span class="viewcode-link">'
)


def _project(make_sphinx_project, *, pages=None, files=None, **options) -> Path:
    return make_sphinx_project(
        cython_files=files or {"geo.pyx": GEO_PYX},
        pages=pages or {"index.rst": INDEX},
        **options,
    )


def _html(project: Path, page: str = "index", output: str = "html-1") -> str:
    return (project / "_build" / output / f"{page}.html").read_text(encoding="utf-8")


def _built(project: Path, **options) -> str:
    result = build_sphinx(project, **options)
    assert_sphinx_success(result)
    return _html(project)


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


def test_links_off_without_viewcode_or_setting(make_sphinx_project) -> None:
    assert "viewcode-link" not in _built(_project(make_sphinx_project))


def test_links_on_with_viewcode_extension(make_sphinx_project) -> None:
    html = _built(_project(make_sphinx_project, extensions=["sphinx.ext.viewcode"]))

    assert re.search(LINK, html), html
    assert "[source]" in html


def test_setting_true_without_viewcode(make_sphinx_project) -> None:
    html = _built(_project(make_sphinx_project, conf_extra="cython_viewcode = True\n"))

    assert re.search(LINK, html)


def test_setting_false_overrides_viewcode(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project,
        extensions=["sphinx.ext.viewcode"],
        conf_extra="cython_viewcode = False\n",
    )

    assert "viewcode-link" not in _built(project)


def test_every_generated_object_gets_one_link(make_sphinx_project) -> None:
    # C declarations are documented from a .pxd, so the struct lives in geo.pxd.
    project = _project(
        make_sphinx_project,
        files={"geo.pyx": GEO_PYX, "geo.pxd": GEO_PXD},
        conf_extra="cython_viewcode = True\n",
    )
    html = _built(project)
    fragments = re.findall(r'_cython_modules/(geo\.p[xy][dx])\.html#([\w.]+)"', html)

    assert sorted(fragments) == sorted(
        [
            ("geo.pxd", "geo.Pair"),
            ("geo.pxd", "geo.Pair.a"),
            ("geo.pxd", "geo.Pair.b"),
            ("geo.pyx", "geo.norm"),
            ("geo.pyx", "geo.Box"),
            ("geo.pyx", "geo.Box.area"),
        ]
    )


def test_pyx_only_class_links_to_the_pyx_page(make_sphinx_project) -> None:
    pyx = GEO_PYX + (
        "\n"
        "cdef class Extra:\n"
        '    """Only in the pyx."""\n'
    )
    project = _project(
        make_sphinx_project,
        files={"geo.pyx": pyx, "geo.pxd": GEO_PXD},
        conf_extra="cython_viewcode = True\n",
    )
    html = _built(project)

    assert re.search(
        r'<a class="reference internal" href="_cython_modules/geo\.pyx\.html#geo\.Extra">'
        r'<span class="viewcode-link">',
        html,
    )


def test_package_module_page_path(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project,
        files={"pkg/__init__.pyx": '"""Pkg."""\n', "pkg/geo.pyx": GEO_PYX},
        pages={"index.rst": "Test\n====\n\n.. autocython:: pkg.geo\n   :members:\n"},
        conf_extra="cython_viewcode = True\n",
    )

    assert 'href="_cython_modules/pkg/geo.pyx.html#pkg.geo.norm"' in _built(project)


def test_manual_directive_has_no_link(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project,
        pages={"index.rst": "Test\n====\n\n.. cython:function:: def manual(x)\n"},
        conf_extra="cython_viewcode = True\n",
    )

    assert "viewcode-link" not in _built(project)


def test_singlehtml_has_no_link(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, conf_extra="cython_viewcode = True\n")
    result = _build_with(project, "singlehtml")

    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-4000:]
    html = (project / "_build" / "singlehtml" / "index.html").read_text(encoding="utf-8")
    assert "viewcode-link" not in html


def test_domain_records_sources(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, conf_extra="cython_viewcode = True\n")
    _built(project)
    with (project / "_build" / "doctrees-html-1" / "environment.pickle").open("rb") as f:
        environment = pickle.load(f)

    record = environment.domaindata["cython"]["sources"][("geo.norm", "index")]
    assert record.lines == (7, 10)
    assert record.path.endswith("geo.pyx")
    assert record.page == "_cython_modules/geo.pyx"
    assert record.anchor.startswith("cython-function-")


def test_parallel_build_keeps_sources(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project,
        pages={
            "index.rst": "Test\n====\n\n.. toctree::\n\n   a\n   b\n",
            "a.rst": "A\n=\n\n.. cython:autofunction:: geo.norm\n",
            "b.rst": "B\n=\n\n.. cython:autoclass:: geo.Box\n   :members:\n",
        },
        conf_extra="cython_viewcode = True\n",
    )
    result = build_sphinx(project, workers=2, output_name="parallel")
    assert_sphinx_success(result)

    assert 'href="_cython_modules/geo.pyx.html#geo.norm"' in _html(project, "a", "parallel")
    assert 'href="_cython_modules/geo.pyx.html#geo.Box"' in _html(project, "b", "parallel")


def test_bad_setting_warns(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, conf_extra='cython_viewcode = "yes"\n')
    result = build_sphinx(project, warning_is_error=False)

    assert BAD_SETTING in result.stdout + result.stderr
    assert "viewcode-link" not in _html(project)


def test_no_index_object_has_no_link(make_sphinx_project) -> None:
    # Sphinx registers no target for :no-index:, so there is nothing to link back to.
    page = (
        "Test\n====\n\n"
        ".. cython:autofunction:: geo.norm\n   :no-index:\n\n"
        ".. cython:autoclass:: geo.Box\n"
    )
    project = _project(
        make_sphinx_project, pages={"index.rst": page}, conf_extra="cython_viewcode = True\n"
    )
    html = _built(project)

    assert "_cython_modules/geo.pyx.html#geo.norm" not in html
    assert 'href="_cython_modules/geo.pyx.html#geo.Box"' in html
    with (project / "_build" / "doctrees-html-1" / "environment.pickle").open("rb") as f:
        sources = pickle.load(f).domaindata["cython"]["sources"]
    assert ("geo.norm", "index") not in sources


def test_supported_builders() -> None:
    from types import SimpleNamespace

    from cython_sphinx_plugin.sphinx.source_links import is_supported_builder

    def builder(name: str, output_format: str = "html") -> SimpleNamespace:
        return SimpleNamespace(name=name, format=output_format)

    assert is_supported_builder(builder("html"), enable_epub=False)
    assert is_supported_builder(builder("dirhtml"), enable_epub=False)
    assert not is_supported_builder(builder("singlehtml"), enable_epub=True)
    assert not is_supported_builder(builder("latex", "latex"), enable_epub=True)
    assert not is_supported_builder(builder("epub"), enable_epub=False)
    assert is_supported_builder(builder("epub"), enable_epub=True)


def test_epub_follows_viewcode_enable_epub(make_sphinx_project) -> None:
    conf = 'cython_viewcode = True\nversion = "1"\ncopyright = "2026"\n'
    for enable_epub, expected in ((False, False), (True, True)):
        project = _project(
            make_sphinx_project,
            extensions=["sphinx.ext.viewcode"],
            conf_extra=conf + f"viewcode_enable_epub = {enable_epub}\n",
        )
        result = _build_with(project, "epub")
        assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-4000:]
        output = project / "_build" / "epub"
        text = (output / "index.xhtml").read_text(encoding="utf-8")
        assert ("viewcode-link" in text) is expected, enable_epub
        assert (output / "_cython_modules" / "geo.pyx.xhtml").is_file() is expected
        shutil.rmtree(project / "_build")
