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
