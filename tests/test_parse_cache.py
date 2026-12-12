"""Each module is parsed once per build; edits and new builds parse it again."""

from __future__ import annotations

import os
import re
from pathlib import Path

from cython_sphinx_plugin.cython_core import (
    ParseCacheStats,
    clear_parse_cache,
    parse_cache_stats,
)
from cython_sphinx_plugin.cython_core.parser import parse_module_sources
from cython_sphinx_plugin.services.source_resolver import ModuleSources
from cython_sphinx_plugin.sphinx.parse_cache import start_build

from support import assert_sphinx_success, build_sphinx

F_SOURCE = 'def f():\n    """F."""\n'
G_SOURCE = 'def g():\n    """G."""\n'
GEOMETRY_PYX = (
    '"""Geometry."""\n'
    "\n"
    "cdef class Point:\n"
    '    """A point."""\n'
    "    cdef public double x\n"
    "\n"
    "def distance(Point a, Point b):\n"
    '    """Distance between two points."""\n'
    "    return 0.0\n"
)
SUMMARY = re.compile(
    r"Cython parse cache: (\d+) module parse\(s\), (\d+) reuse\(s\), "
    r"(\d+) parsed again after a source change"
)


def _sources(root: Path, name: str = "sample") -> ModuleSources:
    return ModuleSources(
        module_name=name, source_root=root, pxd_path=None, pyx_path=root / f"{name}.pyx"
    )


def _names(result) -> list[str]:
    return [declaration.qualified_name for declaration in result.declarations]


def _rewrite(path: Path, text: str) -> None:
    """Write ``text`` and move the modification time forward by one second."""
    before = path.stat().st_mtime_ns if path.exists() else 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    later = max(before, path.stat().st_mtime_ns) + 1_000_000_000
    os.utime(path, ns=(later, later))


def test_repeated_parse_of_unchanged_module_returns_the_cached_result(
    tmp_path: Path,
) -> None:
    _rewrite(tmp_path / "sample.pyx", F_SOURCE)

    first = parse_module_sources(_sources(tmp_path))
    second = parse_module_sources(_sources(tmp_path))

    assert second is first
    assert parse_cache_stats() == ParseCacheStats(
        parses=1, reuses=1, stale=0, entries=1
    )


def test_editing_the_module_source_parses_it_again(tmp_path: Path) -> None:
    _rewrite(tmp_path / "sample.pyx", F_SOURCE)
    parse_module_sources(_sources(tmp_path))

    _rewrite(tmp_path / "sample.pyx", G_SOURCE)
    second = parse_module_sources(_sources(tmp_path))

    assert "sample.g" in _names(second)
    assert "sample.f" not in _names(second)
    stats = parse_cache_stats()
    assert (stats.parses, stats.reuses, stats.stale) == (2, 0, 1)


def test_editing_a_cimported_pxd_parses_the_module_again(tmp_path: Path) -> None:
    shapes = tmp_path / "include" / "shapes.pxd"
    _rewrite(shapes, "cdef class Point:\n    cdef int x\n")
    _rewrite(
        tmp_path / "src" / "sample.pyx",
        'from shapes cimport Point\n\ndef area(Point p):\n    """Area."""\n    return 0\n',
    )
    include_dirs = (tmp_path / "include",)

    first = parse_module_sources(_sources(tmp_path / "src"), include_dirs)
    assert shapes.resolve() in first.source_files

    _rewrite(shapes, "cdef class Point:\n    cdef int x\n    cdef int y\n")
    second = parse_module_sources(_sources(tmp_path / "src"), include_dirs)

    assert second is not first
    assert parse_cache_stats().stale == 1


def test_a_missing_source_that_appears_is_parsed(tmp_path: Path) -> None:
    first = parse_module_sources(_sources(tmp_path))
    assert first.diagnostics
    assert not first.declarations

    _rewrite(tmp_path / "sample.pyx", F_SOURCE)
    second = parse_module_sources(_sources(tmp_path))

    assert "sample.f" in _names(second)
    assert parse_cache_stats().stale == 1


def test_different_include_dirs_are_cached_separately(tmp_path: Path) -> None:
    _rewrite(tmp_path / "sample.pyx", F_SOURCE)
    (tmp_path / "include").mkdir()

    parse_module_sources(_sources(tmp_path))
    parse_module_sources(_sources(tmp_path), (tmp_path / "include",))

    stats = parse_cache_stats()
    assert (stats.parses, stats.reuses) == (2, 0)


def test_same_module_name_in_two_roots_is_cached_separately(tmp_path: Path) -> None:
    _rewrite(tmp_path / "a" / "sample.pyx", F_SOURCE)
    _rewrite(tmp_path / "b" / "sample.pyx", G_SOURCE)

    in_a = parse_module_sources(_sources(tmp_path / "a"))
    in_b = parse_module_sources(_sources(tmp_path / "b"))

    assert _names(in_a) == ["sample.f"]
    assert _names(in_b) == ["sample.g"]
    assert parse_cache_stats().parses == 2


def test_clear_parse_cache_returns_the_counts_and_empties_the_cache(
    tmp_path: Path,
) -> None:
    _rewrite(tmp_path / "sample.pyx", F_SOURCE)
    first = parse_module_sources(_sources(tmp_path))
    parse_module_sources(_sources(tmp_path))

    previous = clear_parse_cache()

    assert previous == ParseCacheStats(parses=1, reuses=1, stale=0, entries=1)
    assert parse_cache_stats() == ParseCacheStats()
    again = parse_module_sources(_sources(tmp_path))
    assert again is not first
    assert parse_cache_stats().parses == 1


def test_build_start_clears_the_parse_cache(tmp_path: Path) -> None:
    _rewrite(tmp_path / "sample.pyx", F_SOURCE)
    parse_module_sources(_sources(tmp_path))

    start_build(object())

    assert parse_cache_stats() == ParseCacheStats()


def test_build_parses_a_module_once_for_several_directives(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"geometry.pyx": GEOMETRY_PYX},
        pages={
            "index.rst": (
                "Geometry\n========\n\n"
                ".. autocython:: geometry\n   :members:\n\n"
                ".. cython:autoclass:: geometry.Point\n   :no-index:\n\n"
                ".. cython:autofunction:: geometry.distance\n   :no-index:\n"
            )
        },
    )

    result = build_sphinx(project)

    assert_sphinx_success(result)
    summaries = SUMMARY.findall(result.stdout + result.stderr)
    assert summaries == [("1", "2", "0")], summaries
