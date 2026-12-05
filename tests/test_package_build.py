"""Smoke-test wheel and source-distribution contents without source-tree artifacts."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

from support import PROJECT_ROOT


def test_wheel_and_sdist_build_from_package_sources(tmp_path: Path) -> None:
    package_root = tmp_path / "package"
    package_root.mkdir()
    shutil.copy2(PROJECT_ROOT / "pyproject.toml", package_root / "pyproject.toml")
    shutil.copytree(PROJECT_ROOT / "src", package_root / "src")
    dist = tmp_path / "dist"
    environment = os.environ.copy()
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

    wheel = next(dist.glob("*.whl"))
    source_distribution = next(dist.glob("*.tar.gz"))
    with zipfile.ZipFile(wheel) as archive:
        assert "cython_sphinx_plugin/sphinx/domains.py" in archive.namelist()
        assert "cython_sphinx_plugin/services/cython_documentation_service.py" in archive.namelist()
    with tarfile.open(source_distribution, "r:gz") as archive:
        names = archive.getnames()
    assert any(name.endswith("/src/cython_sphinx_plugin/sphinx/domains.py") for name in names)
    assert any(
        name.endswith("/src/cython_sphinx_plugin/services/cython_documentation_service.py")
        for name in names
    )
