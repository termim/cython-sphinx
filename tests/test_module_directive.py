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


def test_a_module_documented_twice_on_one_page_has_one_target(make_sphinx_project) -> None:
    # The first module directive owns the target; a later autocython only fills in
    # module-index fields the first left empty.
    page = (
        "API\n===\n\n"
        ".. cython:module:: mod\n"
        "   :platform: Linux\n\n"
        ".. autocython:: mod\n"
        "   :members:\n"
        "   :synopsis: Demo module.\n"
    )
    project = _project(make_sphinx_project, page)
    result = build_sphinx(project)
    assert_sphinx_success(result)

    assert "Duplicate" not in _output(result)
    assert _inventory(project)["mod"] == "cython:module"
    assert len(re.findall(r'id="cython-module-', _read(project, "index.html"))) == 1
    index = _read(project, "cython-modindex.html")
    assert "Demo module." in index
    assert "Linux" in index


@pytest.mark.parametrize("workers", [1, 2])
def test_a_module_split_across_pages_builds_cleanly(make_sphinx_project, workers) -> None:
    project = make_sphinx_project(
        cython_files={"mod.pyx": MOD_PYX + '\ndef g():\n    """G."""\n'},
        pages={
            "index.rst": (
                "API\n===\n\n.. toctree::\n\n   a\n\n"
                ".. autocython:: mod\n   :members: g\n   :synopsis: Line one.\n"
            ),
            "a.rst": "A\n=\n\n.. autocython:: mod\n   :members: f\n",
        },
    )
    result = build_sphinx(project, workers=workers, output_name=f"split-{workers}")
    assert_sphinx_success(result)

    assert "Duplicate" not in _output(result)
    inventory = _inventory(project, f"split-{workers}")
    assert inventory["mod"] == "cython:module"
    assert inventory["mod.f"] == "cython:function"
    assert inventory["mod.g"] == "cython:function"
    assert "Line one." in _read(project, "cython-modindex.html", f"split-{workers}")


def test_a_hand_written_module_wins_over_an_automatic_one(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files=MOD,
        pages={
            "index.rst": "API\n===\n\n.. toctree::\n\n   b\n\n.. autocython:: mod\n",
            "b.rst": "B\n=\n\n.. cython:module:: mod\n   :synopsis: From b.\n",
        },
    )
    result = build_sphinx(project)
    assert_sphinx_success(result)

    assert "Duplicate" not in _output(result)
    index = _read(project, "cython-modindex.html")
    assert "From b." in index
    assert 'href="b.html#cython-module-' in index


@pytest.mark.parametrize("workers", [1, 2])
@pytest.mark.parametrize("hand_written", ["a", "z"])
def test_a_hand_written_module_owns_the_target_in_any_read_order(
    make_sphinx_project, workers: int, hand_written: str
) -> None:
    # Pages are read in name order (``a`` before ``index`` before ``z``); a parallel
    # build merges them in any order. The hand-written page owns the target either way,
    # and an automatic page fills in the synopsis it left empty.
    automatic = "z" if hand_written == "a" else "a"
    project = make_sphinx_project(
        cython_files=MOD,
        pages={
            "index.rst": f"API\n===\n\n.. toctree::\n\n   {hand_written}\n   {automatic}\n",
            f"{hand_written}.rst": "H\n=\n\n.. cython:module:: mod\n   :platform: Linux\n",
            f"{automatic}.rst": "A\n=\n\n.. autocython:: mod\n   :synopsis: From auto.\n",
        },
    )
    name = f"order-{hand_written}-{workers}"
    result = build_sphinx(project, workers=workers, output_name=name)
    assert_sphinx_success(result)

    assert "Duplicate" not in _output(result)
    index = _read(project, "cython-modindex.html", name)
    assert f'href="{hand_written}.html#cython-module-' in index
    assert "From auto." in index
    assert "Linux" in index
    assert _inventory(project, name)["mod"] == "cython:module"


def test_two_hand_written_module_directives_warn(make_sphinx_project) -> None:
    page = "API\n===\n\n.. cython:module:: mod\n\n.. cython:module:: mod\n"
    project = _project(make_sphinx_project, page)
    result = build_sphinx(project, warning_is_error=False)

    assert "Duplicate Cython target mod (module)" in _output(result)
    assert "Duplicate ID" not in _output(result)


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
