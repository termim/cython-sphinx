"""Verify the Read the Docs configuration builds the project docs from this package."""

from __future__ import annotations

import re
import tomllib

import yaml

from support import PROJECT_ROOT

CONFIG_PATH = PROJECT_ROOT / ".readthedocs.yaml"


def _config() -> dict:
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


def _pyproject() -> dict:
    return tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def _version_tuple(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def test_readthedocs_builds_sphinx_docs_strictly() -> None:
    config = _config()

    assert config.get("version") == 2, f"version is {config.get('version')!r}, not 2"
    sphinx = config.get("sphinx", {})
    configuration = sphinx.get("configuration")
    assert configuration, "sphinx.configuration is not set"
    assert (PROJECT_ROOT / configuration).is_file(), (
        f"sphinx.configuration {configuration!r} does not exist"
    )
    assert sphinx.get("fail_on_warning") is True, "sphinx.fail_on_warning must be true"


def test_readthedocs_installs_the_package_with_an_existing_extra() -> None:
    install = _config().get("python", {}).get("install", [])
    extras = _pyproject()["project"]["optional-dependencies"]

    package_installs = [entry for entry in install if entry.get("path") == "."]
    assert package_installs, f"python.install has no `path: .` entry: {install}"
    for entry in package_installs:
        assert entry.get("method") == "pip", f"python.install method is {entry!r}"
        for extra in entry.get("extra_requirements", []):
            assert extra in extras, f"extra {extra!r} is not in pyproject.toml"


def test_readthedocs_python_satisfies_requires_python() -> None:
    python = str(_config()["build"]["tools"]["python"])
    requires = _pyproject()["project"]["requires-python"]
    minimum = re.fullmatch(r">=\s*([0-9.]+)", requires)

    assert minimum, f"requires-python {requires!r} is not a simple lower bound"
    assert _version_tuple(python) >= _version_tuple(minimum.group(1)), (
        f"build.tools.python {python} is below requires-python {requires}"
    )


def test_readthedocs_fetches_tags_for_setuptools_scm() -> None:
    jobs = _config().get("build", {}).get("jobs", {})
    commands = jobs.get("post_checkout", [])

    assert any("git fetch" in command and "--tags" in command for command in commands), (
        f"build.jobs.post_checkout does not fetch tags: {commands}"
    )


def test_documentation_url_is_published() -> None:
    urls = _pyproject()["project"]["urls"]

    assert urls.get("Documentation", "").startswith("https://"), (
        f"project.urls.Documentation is missing or not https: {urls}"
    )
