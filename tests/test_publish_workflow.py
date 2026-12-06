"""Verify that the PyPI workflow uses the package's supported build path."""

import yaml

from support import PROJECT_ROOT


def test_publish_workflow_builds_distributions_without_cibuildwheel() -> None:
    workflow_path = PROJECT_ROOT / ".github" / "workflows" / "publish.yml"
    workflow = yaml.load(workflow_path.read_text(), Loader=yaml.BaseLoader)
    build_steps = workflow["jobs"]["build"]["steps"]

    assert not any(
        step.get("uses", "").startswith("pypa/cibuildwheel@")
        for step in build_steps
    )
    assert any(
        step.get("run") == "python -P -m build --wheel --sdist --outdir dist"
        for step in build_steps
    )


VERIFY_STEP = "Verify built version matches release tag"
BUILD_COMMAND = "python -P -m build --wheel --sdist --outdir dist"


def _publish_build_steps() -> list[dict]:
    workflow_path = PROJECT_ROOT / ".github" / "workflows" / "publish.yml"
    workflow = yaml.load(workflow_path.read_text(), Loader=yaml.BaseLoader)
    return workflow["jobs"]["build"]["steps"]


def test_publish_build_checks_out_full_history_for_setuptools_scm() -> None:
    checkout = next(
        step for step in _publish_build_steps()
        if step.get("uses", "").startswith("actions/checkout@")
    )

    assert checkout.get("with", {}).get("fetch-depth") == "0", (
        "The publish build checkout must use fetch-depth 0 so setuptools_scm sees the tag"
    )


def test_publish_build_verifies_built_version_against_tag() -> None:
    steps = _publish_build_steps()
    names = [step.get("name", "") for step in steps]
    build_index = next(
        (i for i, step in enumerate(steps) if step.get("run") == BUILD_COMMAND), None
    )

    assert VERIFY_STEP in names, f"Missing step {VERIFY_STEP!r}; steps: {names}"
    assert build_index is not None, f"Missing build step {BUILD_COMMAND!r}"
    assert names.index(VERIFY_STEP) > build_index, (
        f"Step {VERIFY_STEP!r} must run after the build step; steps: {names}"
    )
    assert not any("pyproject.toml" in step.get("run", "") for step in steps), (
        "No publish build step may read the version from pyproject.toml"
    )
