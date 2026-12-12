"""Shared temporary-project helpers for parser and Sphinx tests."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from support import PROJECT_ROOT, SOURCE_ROOT


@pytest.fixture(autouse=True)
def _empty_parse_cache():
    """Start every test with an empty parse cache, as every Sphinx build does."""
    from cython_sphinx_plugin.cython_core import clear_parse_cache

    clear_parse_cache()
    yield


def _write_cython_sources(
    tmp_path: Path,
    files: Mapping[str, str],
    include_files: Mapping[str, str] | None,
):
    """Write sources under ``tmp_path`` and return the resolved search paths."""
    from cython_sphinx_plugin.services.source_resolver import resolve_search_paths

    source_root = tmp_path / "cython"
    include_root = tmp_path / "include"
    source_root.mkdir(exist_ok=True)
    include_root.mkdir(exist_ok=True)
    for root, root_files in (
        (source_root, files),
        (include_root, include_files or {}),
    ):
        for relative_path, content in root_files.items():
            path = root / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

    return resolve_search_paths(
        [str(source_root)],
        [str(include_root)],
        project_root=tmp_path,
        default_source_dir=source_root,
    )


def legacy_member_options(members, include_private: bool, include_extern: bool):
    """Translate the pre-autodoc fixture keywords into ``MemberOptions``.

    Undocumented members are shown and source order is kept, as before; the private
    flag shows both private and special (dunder) names.
    """
    from cython_sphinx_plugin.services.cython_documentation_service import (
        ALL,
        MemberOptions,
    )

    if isinstance(members, tuple) and "*" in members:
        members = ALL
    hidden = ALL if include_private else None
    return MemberOptions(
        members=members,
        undoc_members=True,
        private_members=hidden,
        special_members=hidden,
        extern_members=include_extern,
        member_order="bysource",
    )


@pytest.fixture
def document_module(tmp_path: Path):
    """Write Cython sources and return the public documentation service result."""
    from cython_sphinx_plugin.services.cython_documentation_service import (
        ALL,
        document_cython_module,
    )

    def document(
        files: Mapping[str, str],
        *,
        module_name: str = "sample",
        include_files: Mapping[str, str] | None = None,
        members: tuple[str, ...] | None = None,
        include_private: bool = False,
        include_extern: bool = False,
        options=None,
    ):
        search_paths = _write_cython_sources(tmp_path, files, include_files)
        if options is None:
            options = legacy_member_options(
                members if members else ALL, include_private, include_extern
            )
        return document_cython_module(module_name, search_paths, options=options)

    return document


@pytest.fixture
def parse_module(tmp_path: Path):
    """Write Cython sources and return the parser's ``ModuleParseResult``."""
    from cython_sphinx_plugin.cython_core.parser import parse_module_sources
    from cython_sphinx_plugin.services.source_resolver import resolve_module_source

    def parse(
        files: Mapping[str, str],
        *,
        module_name: str = "sample",
        include_files: Mapping[str, str] | None = None,
    ):
        search_paths = _write_cython_sources(tmp_path, files, include_files)
        resolution = resolve_module_source(module_name, search_paths)
        assert resolution.sources is not None, resolution.issues
        return parse_module_sources(resolution.sources, resolution.include_dirs)

    return parse


@pytest.fixture
def document_object(tmp_path: Path):
    """Write Cython sources and document one class, method, or function."""
    from cython_sphinx_plugin.services.cython_documentation_service import (
        ALL,
        document_cython_object,
    )

    def document(
        files: Mapping[str, str],
        target: str,
        *,
        object_kind: str,
        module_name: str | None = None,
        include_files: Mapping[str, str] | None = None,
        members: tuple[str, ...] | None = None,
        include_private: bool = False,
        include_extern: bool = False,
        options=None,
    ):
        search_paths = _write_cython_sources(tmp_path, files, include_files)
        if options is None:
            selected = None if members is None else (members or ALL)
            options = legacy_member_options(selected, include_private, include_extern)
        return document_cython_object(
            target,
            search_paths,
            object_kind=object_kind,
            module_name=module_name,
            options=options,
        )

    return document


@pytest.fixture
def make_sphinx_project(tmp_path: Path):
    """Create an isolated Sphinx project with configurable Cython fixtures."""

    def create(
        *,
        cython_files: Mapping[str, str] | None = None,
        include_files: Mapping[str, str] | None = None,
        python_files: Mapping[str, str] | None = None,
        pages: Mapping[str, str] | None = None,
        cython_signature_style: str | None = None,
        extensions: Sequence[str] = (),
        conf_extra: str = "",
        load_autodoc: bool = True,
    ) -> Path:
        project = tmp_path / "sphinx-project"
        docs = project / "docs"
        cython_root = project / "cython"
        include_root = project / "include"
        python_root = project / "python"
        for directory in (docs, cython_root, include_root, python_root):
            directory.mkdir(parents=True, exist_ok=True)

        for root, files in (
            (cython_root, cython_files or {}),
            (include_root, include_files or {}),
            (python_root, python_files or {}),
        ):
            for relative_path, content in files.items():
                path = root / relative_path
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")

        autodoc = ["sphinx.ext.autodoc"] if load_autodoc else []
        conf = f"""\
import sys

sys.path.insert(0, {str(python_root)!r})

extensions = [*{autodoc!r}, "cython_sphinx_plugin", *{list(extensions)!r}]
project = "Cython Sphinx test"
root_doc = "index"
cython_source_roots = [{str(cython_root)!r}]
cython_include_dirs = [{str(include_root)!r}]
html_static_path = []
"""
        if cython_signature_style is not None:
            conf += f"cython_signature_style = {cython_signature_style!r}\n"
        if conf_extra:
            conf += "\n" + conf_extra.rstrip("\n") + "\n"
        (project / "conf.py").write_text(conf, encoding="utf-8")
        page_sources = pages or {"index.rst": "Test project\n============\n"}
        for relative_path, content in page_sources.items():
            path = docs / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return project

    return create


