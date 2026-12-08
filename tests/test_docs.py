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
from cython_sphinx_plugin.sphinx.directives import AUTO_OBJECT_DIRECTIVES, AutoCython
from cython_sphinx_plugin.sphinx.domains import CythonDomain, CythonObjectDescription
from support import PROJECT_ROOT, SOURCE_ROOT, cython_reference_types, cython_signatures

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

# Documented only by the single-object directives in example.rst.
EXPECTED_SHAPES_OBJECTS = {
    "shapes.scale": "cython:function",
    "shapes.Circle": "cython:type",
    "shapes.Circle.area": "cython:function",
    "shapes.Canvas": "cython:class",
    "shapes.Canvas.add": "cython:function",
    "shapes.Marker": "cython:type",
    "shapes.Marker.describe": "cython:function",
    "shapes.Marker.norm": "cython:function",
}

# Signature prefixes: Cython spells the rest (the implicit ``except *`` and the typed
# ``self`` of ``cpdef`` methods), and that spelling may change between Cython releases.
EXPECTED_SHAPES_SIGNATURES = (
    "cpdef double shapes.scale(double value, double factor)",
    "cdef class shapes.Circle(radius=1.0)",
    "cpdef double shapes.Circle.area(",
    "class shapes.Canvas()",
    "def shapes.Canvas.add(self, shape)",
    # Constructor parameters inherited from geometry.Point.__init__.
    "cdef class shapes.Marker(x=0.0, y=0.0)",
    "def shapes.Marker.describe(self)",
    "cpdef double shapes.Marker.norm(",
)


def _registered_names() -> dict[str, set[str]]:
    app = MagicMock()
    register_config(app)
    own_options = set(CythonObjectDescription.option_spec) - set(
        ObjectDescription.option_spec
    )
    return {
        "autocython options": set(AutoCython.option_spec),
        "cython:auto* directives": {f"cython:{name}" for name in AUTO_OBJECT_DIRECTIVES},
        "cython:auto* options": {
            option
            for directive in AUTO_OBJECT_DIRECTIVES.values()
            for option in directive.option_spec
        },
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
    shapes_objects = {
        name: role for name, role in cython_objects.items() if name.startswith("shapes.")
    }
    assert shapes_objects == EXPECTED_SHAPES_OBJECTS, shapes_objects

    example_html = (output / "example.html").read_text(encoding="utf-8")
    signatures = cython_signatures(example_html)
    shapes_signatures = [sig for sig in signatures if "shapes." in sig]
    assert len(shapes_signatures) == len(EXPECTED_SHAPES_SIGNATURES), shapes_signatures
    for signature, prefix in zip(shapes_signatures, EXPECTED_SHAPES_SIGNATURES):
        assert signature.startswith(prefix), (prefix, shapes_signatures)
    missing = {"function", "type", "class", "field"} - cython_reference_types(example_html)
    assert not missing, f"example.html has no resolved cross-reference to: {missing}"
