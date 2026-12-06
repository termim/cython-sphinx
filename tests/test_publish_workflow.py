"""Verify that the PyPI workflow uses the package's supported build path."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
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


RELEASE_JOB = "github-release"
RELEASE_STEP = "Create GitHub release"
DIST_FILES = (
    "cython_sphinx_plugin-1.2.3-py3-none-any.whl",
    "cython_sphinx_plugin-1.2.3.tar.gz",
)
FAKE_GH = """#!/bin/sh
echo "$*" >> "$GH_CALL_LOG"
if [ "$1 $2" = "release view" ]; then
    [ -n "${FAKE_RELEASE_EXISTS:-}" ] && exit 0
    exit 1
fi
exit 0
"""


def _publish_workflow() -> dict:
    workflow_path = PROJECT_ROOT / ".github" / "workflows" / "publish.yml"
    return yaml.load(workflow_path.read_text(), Loader=yaml.BaseLoader)


def _release_step() -> dict:
    steps = _publish_workflow()["jobs"][RELEASE_JOB]["steps"]
    return next(step for step in steps if step.get("name") == RELEASE_STEP)


def test_release_job_runs_after_publish_with_least_privilege() -> None:
    workflow = _publish_workflow()
    jobs = workflow["jobs"]

    assert RELEASE_JOB in jobs, f"Missing job {RELEASE_JOB!r}; jobs: {list(jobs)}"
    job = jobs[RELEASE_JOB]
    needs = job.get("needs")
    assert needs in ("publish", ["publish"]), f"{RELEASE_JOB} needs {needs!r}, not publish"
    assert job.get("permissions") == {"contents": "write"}, (
        f"{RELEASE_JOB} permissions are {job.get('permissions')!r}"
    )
    assert workflow["permissions"] == {"contents": "read"}, (
        f"Workflow-level permissions are {workflow['permissions']!r}"
    )
    writers = [
        name for name, other in jobs.items()
        if name != RELEASE_JOB and other.get("permissions", {}).get("contents") == "write"
    ]
    assert not writers, f"Only {RELEASE_JOB} may have contents: write; also: {writers}"
    assert any(
        step.get("uses", "").startswith("actions/download-artifact@")
        and step.get("with", {}).get("name") == "python-package-distributions"
        for step in job["steps"]
    ), f"{RELEASE_JOB} must download the python-package-distributions artifact"


def test_release_step_script_uses_environment_only() -> None:
    step = _release_step()
    script = step["run"]

    assert "GH_TOKEN" in step.get("env", {}), f"{RELEASE_STEP} must set GH_TOKEN"
    assert "${{" not in script, f"{RELEASE_STEP} script must read values from env only"
    fragments = ("gh release create", "--generate-notes", "--verify-tag", "dist/*", "--clobber")
    for fragment in fragments:
        assert fragment in script, f"{RELEASE_STEP} script is missing {fragment!r}"


@pytest.mark.parametrize(
    ("tag", "release_exists", "expected_command", "prerelease"),
    [
        ("v1.2.3", False, "release create v1.2.3", False),
        ("v1.2.3rc1", False, "release create v1.2.3rc1", True),
        ("v1.2.3", True, "release upload v1.2.3", False),
    ],
    ids=["final-tag", "rc-tag", "existing-release"],
)
def test_release_step_script_behaviour(
    tmp_path: Path, tag: str, release_exists: bool, expected_command: str, prerelease: bool
) -> None:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is not available")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_gh = bin_dir / "gh"
    fake_gh.write_text(FAKE_GH)
    fake_gh.chmod(0o755)
    dist = tmp_path / "dist"
    dist.mkdir()
    for name in DIST_FILES:
        (dist / name).write_text("")
    call_log = tmp_path / "gh-calls.log"
    environment = {
        **os.environ,
        "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}",
        "GH_CALL_LOG": str(call_log),
        "GH_REPO": "example/repo",
        "GH_TOKEN": "dummy",
        "TAG_NAME": tag,
    }
    environment.pop("FAKE_RELEASE_EXISTS", None)
    if release_exists:
        environment["FAKE_RELEASE_EXISTS"] = "1"

    result = subprocess.run(
        [bash, "-c", _release_step()["run"]],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    calls = call_log.read_text().splitlines() if call_log.exists() else []
    diagnostics = f"gh calls: {calls}\noutput:\n{result.stdout}{result.stderr}"

    assert result.returncode == 0, diagnostics
    action_calls = [call for call in calls if not call.startswith("release view")]
    assert len(action_calls) == 1, diagnostics
    call = action_calls[0]
    assert call.startswith(expected_command), diagnostics
    for name in DIST_FILES:
        assert f"dist/{name}" in call, diagnostics
    if expected_command.startswith("release create"):
        assert "--verify-tag" in call and "--generate-notes" in call, diagnostics
        assert ("--prerelease" in call) is prerelease, diagnostics
    else:
        assert "--clobber" in call, diagnostics
