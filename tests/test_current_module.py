"""Sphinx builds for the current Cython module and the ``cython:obj`` role."""

from __future__ import annotations

import re
from pathlib import Path

from support import (
    assert_sphinx_success,
    build_sphinx,
    cython_reference_types,
    read_inventory,
)

MOD_PYX = (
    '"""The mod module."""\n'
    "\n"
    "cdef class Point:\n"
    '    """A point."""\n'
    "    cdef public double x\n"
    "\n"
    "def f():\n"
    '    """F."""\n'
)
OTHER_PYX = '"""The other module."""\n\ndef f():\n    """Other F."""\n'
FILES = {"mod.pyx": MOD_PYX, "other.pyx": OTHER_PYX}

# Shows the current Cython module where it is placed on a page.
PROBE = '''
from docutils import nodes
from sphinx.util.docutils import SphinxDirective


class CurrentModuleProbe(SphinxDirective):
    def run(self):
        value = self.env.ref_context.get("cython:module")
        return [nodes.paragraph(text=f"current-module=[{value}]")]


def setup(app):
    app.add_directive("probe", CurrentModuleProbe)
'''


def _project(make_sphinx_project, pages: dict[str, str]) -> Path:
    return make_sphinx_project(cython_files=FILES, pages=pages, conf_extra=PROBE)


def _read(project: Path, page: str = "index.html") -> str:
    return (project / "_build" / "html-1" / page).read_text(encoding="utf-8")


def _probes(html: str) -> list[str]:
    return re.findall(r"current-module=\[([^\]]*)\]", html)


def _output(result) -> str:
    return result.stdout + result.stderr


def _toctree(*pages: str) -> str:
    return ".. toctree::\n\n" + "".join(f"   {page}\n" for page in pages) + "\n"


def test_module_directive_sets_the_current_module(make_sphinx_project) -> None:
    page = "API\n===\n\n.. probe::\n\n.. cython:module:: mod\n\n.. probe::\n"
    project = _project(make_sphinx_project, {"index.rst": page})
    assert_sphinx_success(build_sphinx(project))

    assert _probes(_read(project)) == ["None", "mod"]


def test_module_directive_without_index_still_sets_the_current_module(
    make_sphinx_project,
) -> None:
    page = "API\n===\n\n.. cython:module:: mod\n   :no-index:\n\n.. probe::\n"
    project = _project(make_sphinx_project, {"index.rst": page})
    assert_sphinx_success(build_sphinx(project))

    assert _probes(_read(project)) == ["mod"]


def test_currentmodule_sets_and_clears_the_module_without_a_target(
    make_sphinx_project,
) -> None:
    page = (
        "API\n===\n\n"
        ".. cython:currentmodule:: mod\n\n.. probe::\n\n"
        ".. cython:currentmodule:: None\n\n.. probe::\n"
    )
    project = _project(make_sphinx_project, {"index.rst": page})
    result = build_sphinx(project)
    assert_sphinx_success(result)

    assert _probes(_read(project)) == ["mod", "None"]
    assert "mod" not in read_inventory(project / "_build" / "html-1" / "objects.inv")
    assert "mod (module)" not in _read(project, "genindex.html")
    assert "WARNING" not in _output(result)


def test_current_module_is_per_document(make_sphinx_project) -> None:
    pages = {
        "index.rst": "API\n===\n\n" + _toctree("second") + ".. cython:currentmodule:: mod\n",
        "second.rst": "Second\n======\n\n.. probe::\n",
    }
    project = _project(make_sphinx_project, pages)
    assert_sphinx_success(build_sphinx(project))

    assert _probes(_read(project, "second.html")) == ["None"]


def test_autocython_and_automodule_set_the_current_module(make_sphinx_project) -> None:
    page = (
        "API\n===\n\n"
        ".. autocython:: mod\n\n.. probe::\n\n"
        ".. cython:automodule:: other\n\n.. probe::\n"
    )
    project = _project(make_sphinx_project, {"index.rst": page})
    assert_sphinx_success(build_sphinx(project))

    assert _probes(_read(project)) == ["mod", "other"]


def test_obj_role_links_every_object_type(make_sphinx_project) -> None:
    pages = {
        "index.rst": (
            "API\n===\n\n"
            + _toctree("refs")
            + ".. autocython:: mod\n   :members:\n   :undoc-members:\n"
        ),
        "refs.rst": (
            "Refs\n====\n\n"
            ":cython:obj:`mod.f`, :cython:obj:`mod.Point`, :cython:obj:`mod.Point.x`,"
            " :cython:obj:`mod`\n"
        ),
    }
    project = _project(make_sphinx_project, pages)
    assert_sphinx_success(build_sphinx(project))

    assert cython_reference_types(_read(project, "refs.html")) == {
        "function",
        "type",
        "field",
        "module",
    }


def test_unresolved_obj_role_is_plain_text_without_a_warning(
    make_sphinx_project,
) -> None:
    page = "API\n===\n\nSee :cython:obj:`nowhere.missing`.\n"
    project = _project(make_sphinx_project, {"index.rst": page})
    result = build_sphinx(project)
    assert_sphinx_success(result)

    html = _read(project)
    assert "nowhere.missing" in html
    assert 'class="reference internal"' not in html.split("See", 1)[1].split("</p>")[0]
    assert "WARNING" not in _output(result)


def test_ambiguous_obj_role_warns(make_sphinx_project) -> None:
    page = (
        "API\n===\n\n"
        ".. autocython:: mod\n   :members:\n\n"
        ".. autocython:: other\n   :members:\n\n"
        "See :cython:obj:`f`.\n"
    )
    project = _project(make_sphinx_project, {"index.rst": page})
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    assert "Ambiguous Cython obj cross-reference to 'f'" in _output(result)


def test_other_roles_still_warn_for_unresolved_names(make_sphinx_project) -> None:
    page = "API\n===\n\nSee :cython:func:`nowhere.missing`.\n"
    project = _project(make_sphinx_project, {"index.rst": page})
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    assert "Unresolved Cython func cross-reference to 'nowhere.missing'" in _output(result)


def test_current_module_does_not_change_how_roles_resolve(make_sphinx_project) -> None:
    pages = {
        "index.rst": (
            "API\n===\n\n"
            + _toctree("refs")
            + ".. autocython:: mod\n   :members:\n\n"
            + ".. autocython:: other\n   :members:\n"
        ),
        "refs.rst": (
            "Refs\n====\n\n"
            ".. cython:currentmodule:: other\n\n"
            "See :cython:func:`mod.f` and :cython:func:`f`.\n"
        ),
    }
    project = _project(make_sphinx_project, pages)
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    # A qualified name still resolves; a short one is not completed with the current
    # module ``other``, so it stays ambiguous as before.
    assert cython_reference_types(_read(project, "refs.html")) == {"function"}
    assert "Ambiguous Cython func cross-reference to 'f'" in _output(result)
