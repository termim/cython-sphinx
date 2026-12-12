"""Smoke-test wheel and source-distribution contents without source-tree artifacts."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

from support import PROJECT_ROOT

PRETEND_VERSION = "1.2.3"


def test_wheel_and_sdist_build_from_package_sources(tmp_path: Path) -> None:
    package_root = tmp_path / "package"
    package_root.mkdir()
    shutil.copy2(PROJECT_ROOT / "pyproject.toml", package_root / "pyproject.toml")
    shutil.copy2(PROJECT_ROOT / "LICENSE", package_root / "LICENSE")
    shutil.copy2(PROJECT_ROOT / "README.md", package_root / "README.md")
    shutil.copytree(PROJECT_ROOT / "src", package_root / "src")
    dist = tmp_path / "dist"
    environment = os.environ.copy()
    # The copied tree has no .git, so setuptools_scm needs an explicit version.
    environment["SETUPTOOLS_SCM_PRETEND_VERSION"] = PRETEND_VERSION
    environment.pop("SETUPTOOLS_SCM_PRETEND_VERSION_FOR_CYTHON_SPHINX_PLUGIN", None)
    command = [
        sys.executable,
        "-P",
        "-m",
        "build",
        "--no-isolation",
        "--wheel",
        "--sdist",
        "--outdir",
        str(dist),
    ]
    result = subprocess.run(
        command,
        cwd=package_root,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    diagnostics = result.stdout + result.stderr
    assert result.returncode == 0, (
        f"Package build failed with exit code {result.returncode}.\n{diagnostics}"
    )

    dist_names = sorted(path.name for path in dist.iterdir())
    wheel = next(dist.glob("*.whl"))
    source_distribution = next(dist.glob("*.tar.gz"))
    assert wheel.name.startswith(f"cython_sphinx_plugin-{PRETEND_VERSION}-"), (
        f"Unexpected wheel name; built {dist_names}.\n{diagnostics}"
    )
    assert source_distribution.name == f"cython_sphinx_plugin-{PRETEND_VERSION}.tar.gz", (
        f"Unexpected sdist name; built {dist_names}.\n{diagnostics}"
    )
    with zipfile.ZipFile(wheel) as archive:
        assert "cython_sphinx_plugin/sphinx/domains.py" in archive.namelist()
        for template in ("base", "module", "class"):
            assert (
                f"cython_sphinx_plugin/sphinx/templates/cython_autosummary/{template}.rst"
                in archive.namelist()
            )
        assert "cython_sphinx_plugin/services/cython_documentation_service.py" in archive.namelist()
        license_metadata = next(
            name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
        )
        metadata = archive.read(license_metadata).decode("utf-8")
        assert "License-Expression: BSD-2-Clause" in metadata
        assert f"\nVersion: {PRETEND_VERSION}\n" in metadata, metadata
        assert "\nDescription-Content-Type: text/markdown\n" in metadata, metadata
        readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        assert metadata.rstrip().endswith(readme.rstrip()), (
            "README.md is not the wheel's long description"
        )
        assert any(
            name.endswith(".dist-info/licenses/LICENSE")
            for name in archive.namelist()
        )
    with tarfile.open(source_distribution, "r:gz") as archive:
        names = archive.getnames()
    assert any(name.endswith("/src/cython_sphinx_plugin/sphinx/domains.py") for name in names)
    assert any(
        name.endswith("/src/cython_sphinx_plugin/services/cython_documentation_service.py")
        for name in names
    )
    assert any(name.endswith("/LICENSE") for name in names)


def test_sdist_from_tracked_files_ships_docs_example_and_skips_repo_files(
    tmp_path: Path,
) -> None:
    """Build the sdist the way a release does: from git-tracked files plus MANIFEST.in."""
    git = shutil.which("git")
    if git is None:
        pytest.skip("git is not available")
    tracked = subprocess.run(
        [git, "ls-files", "-z"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split("\0")
    package_root = tmp_path / "package"
    for relative in filter(None, tracked):
        source = PROJECT_ROOT / relative
        if source.is_file():
            target = package_root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    # setuptools_scm lists sdist files with `git ls-files`, so the copy needs an index.
    subprocess.run([git, "init", "-q"], cwd=package_root, check=True)
    subprocess.run([git, "add", "-A"], cwd=package_root, check=True)
    dist = tmp_path / "dist"
    environment = os.environ.copy()
    environment["SETUPTOOLS_SCM_PRETEND_VERSION"] = PRETEND_VERSION
    environment.pop("SETUPTOOLS_SCM_PRETEND_VERSION_FOR_CYTHON_SPHINX_PLUGIN", None)
    result = subprocess.run(
        [
            sys.executable,
            "-P",
            "-m",
            "build",
            "--no-isolation",
            "--sdist",
            "--outdir",
            str(dist),
        ],
        cwd=package_root,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"sdist build failed.\n{result.stdout}{result.stderr}"

    source_distribution = dist / f"cython_sphinx_plugin-{PRETEND_VERSION}.tar.gz"
    with tarfile.open(source_distribution, "r:gz") as archive:
        names = [name.split("/", 1)[-1] for name in archive.getnames()]
    # The test copies `git ls-files`, so new example files must be staged first.
    for expected in (
        "docs/example/catalog.pyx",
        "docs/example/geometry.pxd",
        "docs/example/geometry.pyx",
        "docs/example/measure.pyx",
        "docs/example/plugins.pyx",
        "docs/example/records.pxd",
        "docs/example/records.pyx",
        "docs/example/settings.pyx",
        "docs/example/shapes.pxd",
        "docs/example/shapes.pyx",
    ):
        assert expected in names, f"{expected} missing from sdist: {sorted(names)}"
    for excluded in (".readthedocs.yaml", "AGENTS.md", "Makefile"):
        assert excluded not in names, f"{excluded} must not ship in the sdist"
    assert not any(name.startswith(".github/") for name in names), sorted(names)


def test_readme_links_work_outside_the_repository() -> None:
    """PyPI renders README.md as the long description, where relative links break."""
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    targets = re.findall(r"\]\(([^)\s]+)\)", readme)

    assert targets, "README.md has no links"
    relative = [target for target in targets if not target.startswith("https://")]
    assert not relative, f"README.md links must be absolute https URLs: {relative}"
