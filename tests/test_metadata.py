"""Check that the package, Sphinx extension, and docs report one version."""

from __future__ import annotations

import importlib.metadata
import logging
import runpy
import sys
from unittest.mock import MagicMock

import pytest
from packaging.version import Version

import cython_sphinx_plugin
from cython_sphinx_plugin import _metadata
from support import PROJECT_ROOT


def test_version_matches_installed_distribution() -> None:
    installed = importlib.metadata.version(_metadata.DISTRIBUTION)

    assert cython_sphinx_plugin.__version__ == installed
    assert cython_sphinx_plugin.__version__ != _metadata.UNKNOWN_VERSION
    Version(cython_sphinx_plugin.__version__)  # raises InvalidVersion if not PEP 440


def test_sphinx_setup_reports_package_version() -> None:
    metadata = cython_sphinx_plugin.setup(MagicMock())

    assert metadata["version"] == cython_sphinx_plugin.__version__
    assert metadata["parallel_read_safe"] is True


def test_resolve_version_falls_back_when_not_installed(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def missing(distribution: str) -> str:
        raise importlib.metadata.PackageNotFoundError(distribution)

    monkeypatch.setattr(_metadata, "version", missing)
    with caplog.at_level(logging.DEBUG, logger=_metadata.__name__):
        resolved = _metadata.resolve_version()

    assert resolved == _metadata.UNKNOWN_VERSION
    assert "is not installed" in caplog.text
    Version(resolved)


def test_docs_release_is_package_version(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "path", list(sys.path))  # conf.py prepends src/

    namespace = runpy.run_path(str(PROJECT_ROOT / "docs" / "conf.py"))

    assert namespace["release"] == cython_sphinx_plugin.__version__
    assert namespace["release"].startswith(namespace["version"])
