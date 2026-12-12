"""Verify that CI tests the declared Cython and Sphinx range."""

from __future__ import annotations

import tomllib

import pytest
import yaml
from packaging.requirements import Requirement
from packaging.version import Version

from support import PROJECT_ROOT

INSTALL_COMMAND = 'python -m pip install -e ".[dev]" ${{ matrix.pins }}'
VERSIONS_STEP = "Show Cython and Sphinx versions"


def _tests_job(workflow: str) -> dict:
    path = PROJECT_ROOT / ".github" / "workflows" / workflow
    return yaml.load(path.read_text(), Loader=yaml.BaseLoader)["jobs"]["tests"]


def _matrix(workflow: str) -> list[dict]:
    return _tests_job(workflow)["strategy"]["matrix"]["include"]


def _declared_minimums() -> dict[str, Version]:
    project = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text())["project"]
    minimums = {"Python": Version(project["requires-python"].removeprefix(">="))}
    for text in project["dependencies"]:
        requirement = Requirement(text)
        for specifier in requirement.specifier:
            if specifier.operator == ">=":
                minimums[requirement.name] = Version(specifier.version)
    return minimums


def _pins(entry: dict) -> dict[str, Version]:
    pins = {}
    for text in entry["pins"].split():
        requirement = Requirement(text)
        (specifier,) = requirement.specifier
        assert specifier.operator == "==", f"{text!r} must pin with =="
        pins[requirement.name] = Version(specifier.version)
    return pins


def test_publish_runs_the_same_matrix_as_tests() -> None:
    assert _matrix("publish.yml") == _matrix("tests.yml")


def test_minimum_entry_pins_the_declared_minimums() -> None:
    (entry,) = [entry for entry in _matrix("tests.yml") if entry["name"] == "minimum"]
    minimums = _declared_minimums()

    assert Version(entry["python-version"]) == minimums["Python"]
    assert _pins(entry) == {"Cython": minimums["Cython"], "Sphinx": minimums["Sphinx"]}


def test_matrix_has_an_unpinned_latest_entry() -> None:
    assert any(
        entry["name"] == "latest" and entry["pins"] == "" for entry in _matrix("tests.yml")
    )


def test_matrix_entry_names_are_unique() -> None:
    names = [entry["name"] for entry in _matrix("tests.yml")]

    assert len(names) == len(set(names)), names


@pytest.mark.parametrize("workflow", ["tests.yml", "publish.yml"])
def test_install_step_applies_the_pins(workflow: str) -> None:
    steps = _tests_job(workflow)["steps"]
    install = [index for index, step in enumerate(steps) if step.get("run") == INSTALL_COMMAND]
    versions = [index for index, step in enumerate(steps) if step.get("name") == VERSIONS_STEP]

    assert len(install) == 1, f"{workflow} has no single step running {INSTALL_COMMAND!r}"
    assert len(versions) == 1, f"{workflow} has no single {VERSIONS_STEP!r} step"
    assert versions[0] > install[0], f"{VERSIONS_STEP!r} must follow the install step"
