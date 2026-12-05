"""Source resolution behavior for configured Cython roots."""

from __future__ import annotations

from pathlib import Path

from cython_sphinx_plugin.services.source_resolver import (
    resolve_module_source,
    resolve_search_paths,
)


def test_resolves_qualified_module_from_configured_source_root(
    tmp_path: Path,
) -> None:
    source_root = tmp_path / "cython"
    module_path = source_root / "pkg" / "module.pxd"
    module_path.parent.mkdir(parents=True)
    module_path.write_text("cpdef int answer(int value)\n", encoding="utf-8")
    search_paths = resolve_search_paths(
        ["cython"],
        [],
        project_root=tmp_path,
        default_source_dir=tmp_path / "docs",
    )

    resolution = resolve_module_source("pkg.module", search_paths)

    assert resolution.sources is not None
    assert resolution.sources.pxd_path == module_path.resolve()
    assert resolution.sources.pyx_path is None


def test_missing_module_returns_a_structured_error(tmp_path: Path) -> None:
    source_root = tmp_path / "cython"
    source_root.mkdir()
    search_paths = resolve_search_paths(
        [str(source_root)],
        [],
        project_root=tmp_path,
        default_source_dir=tmp_path / "docs",
    )

    resolution = resolve_module_source("pkg.missing", search_paths)

    assert resolution.sources is None
    assert len(resolution.issues) == 1
    assert resolution.issues[0].code == "module-not-found"
    assert resolution.issues[0].severity == "error"
    assert str(source_root) in resolution.issues[0].message


def test_ambiguous_module_in_multiple_roots_is_rejected(tmp_path: Path) -> None:
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    for path in (
        first_root / "pkg" / "module.pxd",
        second_root / "pkg" / "module.pyx",
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("cpdef int answer(int value)\n", encoding="utf-8")
    search_paths = resolve_search_paths(
        [str(first_root), str(second_root)],
        [],
        project_root=tmp_path,
        default_source_dir=tmp_path / "docs",
    )

    resolution = resolve_module_source("pkg.module", search_paths)

    assert resolution.sources is None
    assert len(resolution.issues) == 1
    issue = resolution.issues[0]
    assert issue.code == "ambiguous-module"
    assert issue.severity == "error"
    assert str(first_root / "pkg" / "module.pxd") in issue.message
    assert str(second_root / "pkg" / "module.pyx") in issue.message
