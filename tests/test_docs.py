"""Check the project's own documentation against the registered extension surface."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import zlib
from pathlib import Path
from unittest.mock import MagicMock

from sphinx.directives import ObjectDescription

from cython_sphinx_plugin.sphinx.config import register_config
from cython_sphinx_plugin.sphinx.directives import AutoCython
from cython_sphinx_plugin.sphinx.domains import CythonDomain, CythonObjectDescription
from support import PROJECT_ROOT, SOURCE_ROOT

DOCS_DIR = PROJECT_ROOT / "docs"
REFERENCE_PAGE = DOCS_DIR / "reference.md"
INLINE_CODE = re.compile(r"(`+)\s?(.+?)\s?\1")

EXPECTED_EXAMPLE_OBJECTS = {
    "geometry.Point": "cython:type",
    "geometry.Point.x": "cython:field",
    "geometry.Point.norm": "cython:function",
    "geometry.distance": "cython:function",
    "geometry.centroid": "cython:function",
    "geometry.Polygon": "cython:class",
    "geometry.Polygon.area": "cython:function",
}


def _registered_names() -> dict[str, set[str]]:
    app = MagicMock()
    register_config(app)
    own_options = set(CythonObjectDescription.option_spec) - set(
        ObjectDescription.option_spec
    )
    return {
        "autocython options": set(AutoCython.option_spec),
        "domain object types": {f"cython:{name}" for name in CythonDomain.object_types},
        "domain directives": {f"cython:{name}" for name in CythonDomain.directives},
        "domain roles": {f"cython:{name}" for name in CythonDomain.roles},
        "description options": own_options,
        "config values": {call.args[0] for call in app.add_config_value.call_args_list},
    }


def test_reference_page_lists_every_registered_name() -> None:
    inline_code = {
        match.group(2) for match in INLINE_CODE.finditer(REFERENCE_PAGE.read_text())
    }
    missing = {
        group: sorted(names - inline_code)
        for group, names in _registered_names().items()
        if names - inline_code
    }

    assert not missing, f"{REFERENCE_PAGE.name} is missing registered names: {missing}"


def _read_inventory(path: Path) -> dict[str, str]:
    """Map object names to `domain:role` from a Sphinx version 2 objects.inv."""
    header_lines = 4
    raw = path.read_bytes().split(b"\n", header_lines)
    body = zlib.decompress(raw[header_lines]).decode("utf-8")
    inventory: dict[str, str] = {}
    for line in body.splitlines():
        name, role, *_ = line.split(" ", 2)
        inventory[name] = role
    return inventory


def test_project_docs_build_and_render_the_live_example(tmp_path: Path) -> None:
    output = tmp_path / "html"
    environment = os.environ.copy()
    environment["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(SOURCE_ROOT), environment.get("PYTHONPATH")])
    )
    result = subprocess.run(
        [
            sys.executable,
            "-P",
            "-m",
            "sphinx",
            "-W",
            "-b",
            "html",
            "-d",
            str(tmp_path / "doctrees"),
            str(DOCS_DIR),
            str(output),
        ],
        cwd=PROJECT_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    build_log = f"stdout:\n{result.stdout[-4000:]}\nstderr:\n{result.stderr[-4000:]}"
    assert result.returncode == 0, f"Project docs build failed.\n{build_log}"

    inventory = _read_inventory(output / "objects.inv")
    cython_objects = {
        name: role for name, role in inventory.items() if role.startswith("cython:")
    }
    wrong = {
        name: (expected, cython_objects.get(name))
        for name, expected in EXPECTED_EXAMPLE_OBJECTS.items()
        if cython_objects.get(name) != expected
    }
    assert not wrong, f"Unexpected example objects (expected, found): {wrong}"
    assert "geometry._clamp" not in cython_objects, cython_objects

    example_html = (output / "example.html").read_text(encoding="utf-8")
    for anchor_type in ("function", "type", "class", "field"):
        assert re.search(rf'href="#cython-{anchor_type}-[0-9a-f]+"', example_html), (
            f"example.html has no resolved {anchor_type} cross-reference"
        )
