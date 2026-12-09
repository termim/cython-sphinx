"""Sphinx builds for ``cython:module``, the module index, and ``cython:automodule``."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from support import (
    assert_sphinx_success,
    build_sphinx,
    cython_reference_types,
    cython_signatures,
    read_inventory,
)

MOD_PYX = '"""The mod module."""\n\ndef f():\n    """F."""\n'
MOD = {"mod.pyx": MOD_PYX}
MODULE_PAGE = (
    "API\n===\n\n"
    ".. cython:module:: mod\n"
    "   :synopsis: Demo module.\n"
    "   :platform: Linux\n"
    "   :deprecated:\n"
)


def _project(make_sphinx_project, page: str, files=None, **kwargs) -> Path:
    return make_sphinx_project(
        cython_files=files or MOD, pages={"index.rst": page}, **kwargs
    )


def _built(project: Path, name: str = "html-1") -> Path:
    return project / "_build" / name


def _read(project: Path, page: str, name: str = "html-1") -> str:
    return (_built(project, name) / page).read_text(encoding="utf-8")


def _inventory(project: Path, name: str = "html-1") -> dict[str, str]:
    return read_inventory(_built(project, name) / "objects.inv")


def _output(result) -> str:
    return result.stdout + result.stderr


def test_module_directive_registers_a_module_target(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, MODULE_PAGE)
    assert_sphinx_success(build_sphinx(project))

    assert _inventory(project)["mod"] == "cython:module"
    assert re.search(r'id="cython-module-[0-9a-f]{16}"', _read(project, "index.html"))
    assert "mod (module)" in _read(project, "genindex.html")


def test_module_directive_without_index_registers_nothing(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project, "API\n===\n\n.. cython:module:: mod\n   :no-index:\n"
    )
    result = build_sphinx(project)
    assert_sphinx_success(result)

    assert "mod" not in _inventory(project)
    assert "WARNING" not in _output(result)


def test_module_directive_no_index_entry_keeps_the_target(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project, "API\n===\n\n.. cython:module:: mod\n   :no-index-entry:\n"
    )
    assert_sphinx_success(build_sphinx(project))

    assert _inventory(project)["mod"] == "cython:module"
    assert "mod (module)" not in _read(project, "genindex.html")


def test_module_directive_parses_its_content(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project, "API\n===\n\n.. cython:module:: mod\n\n   Some *text*.\n"
    )
    assert_sphinx_success(build_sphinx(project))

    assert "<em>text</em>" in _read(project, "index.html")


def test_mod_role_resolves_a_module(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, MODULE_PAGE + "\nSee :cython:mod:`mod`.\n")
    result = build_sphinx(project)
    assert_sphinx_success(result)

    assert "module" in cython_reference_types(_read(project, "index.html"))


def test_module_index_lists_synopsis_platform_and_deprecation(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, MODULE_PAGE)
    assert_sphinx_success(build_sphinx(project))

    index = _read(project, "cython-modindex.html")
    for text in ("mod", "Demo module.", "Linux", "Deprecated"):
        assert text in index, text


def test_module_index_is_not_written_without_modules(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, "API\n===\n\n.. cython:autofunction:: mod.f\n")
    assert_sphinx_success(build_sphinx(project))

    assert not (_built(project) / "cython-modindex.html").exists()


@pytest.mark.parametrize(
    "files", [MOD, {"mod.pyx": "cdef int _hidden(int value):\n    return value\n"}]
)
def test_autocython_emits_a_module_target(make_sphinx_project, files) -> None:
    project = _project(make_sphinx_project, "API\n===\n\n.. autocython:: mod\n", files)
    result = build_sphinx(project)
    assert_sphinx_success(result)

    assert _inventory(project)["mod"] == "cython:module"


def test_autocython_passes_module_options(make_sphinx_project) -> None:
    page = (
        "API\n===\n\n.. autocython:: mod\n"
        "   :synopsis: S.\n   :platform: P\n   :deprecated:\n"
    )
    project = _project(make_sphinx_project, page)
    assert_sphinx_success(build_sphinx(project))

    index = _read(project, "cython-modindex.html")
    for text in ("S.", "P", "Deprecated"):
        assert text in index, text


def test_autocython_no_index_suppresses_the_module_target(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project, "API\n===\n\n.. autocython:: mod\n   :members:\n   :no-index:\n"
    )
    assert_sphinx_success(build_sphinx(project))

    assert "mod" not in _inventory(project)


def test_automodule_is_an_alias_of_autocython(make_sphinx_project) -> None:
    automodule = _project(
        make_sphinx_project, "API\n===\n\n.. cython:automodule:: mod\n   :members:\n"
    )
    assert_sphinx_success(build_sphinx(automodule, output_name="automodule"))
    autocython = _project(
        make_sphinx_project, "API\n===\n\n.. autocython:: mod\n   :members:\n"
    )
    assert_sphinx_success(build_sphinx(autocython, output_name="autocython"))

    inventory = _inventory(automodule, "automodule")
    assert inventory["mod"] == "cython:module"
    assert inventory["mod.f"] == "cython:function"
    assert cython_signatures(_read(automodule, "index.html", "automodule")) == (
        cython_signatures(_read(autocython, "index.html", "autocython"))
    )


def test_documenting_a_module_twice_warns_about_the_duplicate_module(
    make_sphinx_project,
) -> None:
    project = _project(
        make_sphinx_project, "API\n===\n\n.. autocython:: mod\n\n.. autocython:: mod\n"
    )
    result = build_sphinx(project, warning_is_error=False)

    assert "Duplicate Cython target mod (module)" in _output(result)


def test_parallel_build_merges_module_targets(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"a.pyx": MOD_PYX, "b.pyx": MOD_PYX},
        pages={
            "index.rst": "API\n===\n\n.. toctree::\n\n   a\n   b\n",
            "a.rst": "A\n=\n\n.. autocython:: a\n   :synopsis: Module A.\n",
            "b.rst": "B\n=\n\n.. autocython:: b\n   :synopsis: Module B.\n",
        },
    )
    result = build_sphinx(project, workers=2, output_name="parallel")
    assert_sphinx_success(result)

    index = _read(project, "cython-modindex.html", "parallel")
    assert "Module A." in index
    assert "Module B." in index


def test_incremental_rebuild_drops_a_removed_module(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, "API\n===\n\n.. autocython:: mod\n")
    assert_sphinx_success(build_sphinx(project, output_name="incremental"))
    assert "mod" in _inventory(project, "incremental")

    (project / "docs" / "index.rst").write_text("API\n===\n\nNothing.\n", encoding="utf-8")
    assert_sphinx_success(build_sphinx(project, output_name="incremental"))

    assert "mod" not in _inventory(project, "incremental")


def test_module_directive_and_automodule_in_a_myst_page(make_sphinx_project) -> None:
    pytest.importorskip("myst_parser")
    project = make_sphinx_project(
        cython_files={"mod.pyx": MOD_PYX, "other.pyx": MOD_PYX},
        extensions=["myst_parser"],
        pages={
            "index.md": (
                "# API\n\n"
                "```{cython:module} mod\n:synopsis: Demo.\n\nSome *text*.\n```\n\n"
                "```{cython:automodule} other\n:members:\n```\n"
            )
        },
    )
    result = build_sphinx(project)
    assert_sphinx_success(result)

    inventory = _inventory(project)
    assert inventory["mod"] == "cython:module"
    assert inventory["other"] == "cython:module"
    assert inventory["other.f"] == "cython:function"
    assert "<em>text</em>" in _read(project, "index.html")
