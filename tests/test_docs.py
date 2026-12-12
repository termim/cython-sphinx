"""Check the project's own documentation against the registered extension surface."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

from sphinx.directives import ObjectDescription

from cython_sphinx_plugin.sphinx.autosummary import CythonAutosummary
from cython_sphinx_plugin.sphinx.config import register_config
from cython_sphinx_plugin.sphinx.directives import (
    AUTO_MODULE_DIRECTIVES,
    AUTO_OBJECT_DIRECTIVES,
    AutoCython,
)
from cython_sphinx_plugin.sphinx.domains import (
    CythonDomain,
    CythonModuleDirective,
    CythonObjectDescription,
)
from support import (
    PROJECT_ROOT,
    SOURCE_ROOT,
    cython_reference_types,
    cython_signature_links,
    cython_signatures,
    read_inventory,
)

DOCS_DIR = PROJECT_ROOT / "docs"
REFERENCE_PAGE = DOCS_DIR / "reference.md"
INLINE_CODE = re.compile(r"(`+)\s?(.+?)\s?\1")

EXPECTED_EXAMPLE_OBJECTS = {
    "geometry": "cython:module",
    "geometry.Point": "cython:type",
    "geometry.Point.x": "cython:field",
    "geometry.Point.norm": "cython:function",
    "geometry.distance": "cython:function",
    "geometry.centroid": "cython:function",
    "geometry.Polygon": "cython:class",
    "geometry.Polygon.area": "cython:function",
}

# Registered by the stub pages that cython:autosummary generates into docs/generated/.
EXPECTED_CATALOG_OBJECTS = {
    "catalog": "cython:module",
    "catalog.Item": "cython:type",
    "catalog.lookup": "cython:function",
    "catalog.CatalogError": "cython:exception",
}
GENERATED_DIR = PROJECT_ROOT / "docs" / "generated"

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

# Rendered by cython:automodule in example.rst, with every new declaration kind.
EXPECTED_RECORDS_OBJECTS = {
    "records": "cython:module",
    "records.MAX_SAMPLES": "cython:data",
    "records.Sample": "cython:struct",
    "records.Sample.value": "cython:field",
    "records.Sample.time": "cython:field",
    "records.Reading": "cython:union",
    "records.Reading.whole": "cython:field",
    "records.Reading.real": "cython:field",
    "records.Unit": "cython:enum",
    "records.Unit.METRE": "cython:enumerator",
    "records.Unit.SECOND": "cython:enumerator",
    "records.SampleCount": "cython:ctypedef",
    "records.Series": "cython:type",
    "records.Series.count": "cython:field",
    "records.Series.empty": "cython:property",
    "records.MeasurementError": "cython:exception",
}
EXPECTED_RECORDS_SIGNATURES = (
    "cdef int records.MAX_SAMPLES",
    "cdef struct records.Sample",
    "double records.Sample.value",
    "long records.Sample.time",
    "cdef union records.Reading",
    "long records.Reading.whole",
    "double records.Reading.real",
    "cpdef enum records.Unit",
    "records.Unit.METRE = 1",
    "records.Unit.SECOND = 2",
    "ctypedef long records.SampleCount",
    "cdef class records.Series",
    "SampleCount records.Series.count",
    "property records.Series.empty: bool",
    "class records.MeasurementError",
    # The ``no-value`` demo in "Single-Object Directives", after the records module.
    "records.Unit.SECOND",
)

# Rendered by cython:automodule from the ``api`` facade: its ``__all__`` and the names
# it re-exports from the other example modules.
EXPECTED_API_OBJECTS = {
    "api": "cython:module",
    "api.Point": "cython:type",
    "api.Point.norm": "cython:function",
    "api.Canvas": "cython:class",
    "api.RecordError": "cython:exception",
    "api.describe": "cython:function",
    "api.calls": "cython:data",
}
# Prefixes, in order; imported members may add more signatures between them.
EXPECTED_API_SIGNATURES = (
    "cdef class api.Point(",
    "cpdef double api.Point.norm(",
    "class api.Canvas(",
    "class api.RecordError",
    "def api.describe(Point point) -> str",
    "cdef int api.calls",
)
# The private ``_palette`` module, documented as ``palette`` (cython_module_aliases);
# its source names stay in the inventory as aliases.
EXPECTED_PALETTE_OBJECTS = {
    name.replace("palette", prefix, 1): role
    for prefix in ("palette", "_palette")
    for name, role in {
        "palette": "cython:module",
        "palette.Color": "cython:type",
        "palette.Color.red": "cython:field",
        "palette.Color.green": "cython:field",
        "palette.Color.blue": "cython:field",
        "palette.mix": "cython:function",
    }.items()
}
EXPECTED_PALETTE_SIGNATURES = (
    "cdef class palette.Color(int red=0, int green=0, int blue=0)",
    "int palette.Color.blue",
    "int palette.Color.green",
    "int palette.Color.red",
    "cpdef Color palette.mix(Color a, Color b)",
)
# Python data of the settings example; ``Options.__init__`` is a special member.
EXPECTED_SETTINGS_OBJECTS = {
    "settings": "cython:module",
    "settings.DEFAULT_TIMEOUT": "cython:data",
    "settings.LEVELS": "cython:data",
    "settings.Mode": "cython:class",
    "settings.Mode.FAST": "cython:field",
    "settings.Mode.SAFE": "cython:field",
    "settings.DEFAULT_MODE": "cython:data",
    "settings.Options": "cython:class",
    "settings.Options.retries": "cython:field",
    "settings.Options.name": "cython:field",
}
# Values are rendered as written in the source.
EXPECTED_SETTINGS_SIGNATURES = (
    "settings.DEFAULT_TIMEOUT: float = 30.0",
    'settings.LEVELS = ("debug", "info", "error")',
    "settings.Mode.FAST = 1",
    "settings.Mode.SAFE = 2",
    "settings.DEFAULT_MODE = Mode.FAST",
    "settings.Options.retries = 3",
    "settings.Options.name: str",
)
# Method kinds and a decorator; ``register`` is documented as a decorator only.
EXPECTED_PLUGINS_OBJECTS = {
    "plugins": "cython:module",
    "plugins.register": "cython:decorator",
    "plugins.Plugin": "cython:class",
    "plugins.Plugin.run": "cython:function",
    "plugins.Plugin.create": "cython:function",
    "plugins.Plugin.describe": "cython:function",
    "plugins.Upper": "cython:class",
    "plugins.Upper.run": "cython:function",
    "plugins.Counter": "cython:type",
    "plugins.Counter.add": "cython:function",
}
# Signature prefixes: Cython spells the rest of ``cdef`` signatures.
EXPECTED_PLUGINS_SIGNATURES = (
    "@plugins.register",
    "class plugins.Plugin",
    "abstractmethod def plugins.Plugin.run(data)",
    "classmethod def plugins.Plugin.create()",
    "static def plugins.Plugin.describe()",
    "final class plugins.Upper",
    "def plugins.Upper.run(data)",
    "cdef class plugins.Counter",
    "final cdef long plugins.Counter.add(",
)
# Fused types and functions, overloads, and a type comment.
EXPECTED_MEASURE_OBJECTS = {
    "measure": "cython:module",
    "measure.number": "cython:ctypedef",
    "measure.clamp": "cython:function",
    "measure.parse": "cython:function",
    "measure.ratio": "cython:function",
}
# Signature prefixes: Cython spells the rest of ``cpdef`` signatures.
EXPECTED_MEASURE_SIGNATURES = (
    "ctypedef fused measure.number (int, double)",
    "cpdef number measure.clamp(number value, number low, number high)",
    "def measure.parse(text: str) -> float",
    "def measure.parse(text: bytes) -> float",
    "def measure.ratio(part: float, whole: float) -> float",
)

# Signature prefixes of the shapes example.
EXPECTED_SHAPES_SIGNATURES = (
    "cpdef double shapes.scale(double value, double factor)",
    "cdef class shapes.Circle(double radius=1.0)",
    "cpdef double shapes.Circle.area(",
    "class shapes.Canvas()",
    "def shapes.Canvas.add(shape)",
    # Constructor parameters inherited from geometry.Point.__init__.
    "cdef class shapes.Marker(double x=0.0, double y=0.0)",
    "def shapes.Marker.describe()",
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
        "cython:auto* directives": {
            f"cython:{name}" for name in (*AUTO_OBJECT_DIRECTIVES, *AUTO_MODULE_DIRECTIVES)
        },
        "cython:auto* options": {
            option
            for directive in AUTO_OBJECT_DIRECTIVES.values()
            for option in directive.option_spec
        },
        "domain object types": {f"cython:{name}" for name in CythonDomain.object_types},
        "domain directives": {
            *(f"cython:{name}" for name in CythonDomain.directives),
            "cython:autosummary",
        },
        "cython:autosummary options": set(CythonAutosummary.option_spec),
        "domain roles": {f"cython:{name}" for name in CythonDomain.roles},
        "description options": own_options,
        "cython:module options": set(CythonModuleDirective.option_spec),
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


def test_project_docs_build_and_render_the_live_example(tmp_path: Path) -> None:
    output = tmp_path / "html"
    # Stubs left by an earlier build would hide a generation regression.
    shutil.rmtree(GENERATED_DIR, ignore_errors=True)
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

    inventory = read_inventory(output / "objects.inv")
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
    records_objects = {
        name: role
        for name, role in cython_objects.items()
        if name == "records" or name.startswith("records.")
    }
    assert records_objects == EXPECTED_RECORDS_OBJECTS, records_objects
    wrong_api = {
        name: (expected, cython_objects.get(name))
        for name, expected in EXPECTED_API_OBJECTS.items()
        if cython_objects.get(name) != expected
    }
    assert not wrong_api, f"Unexpected api objects (expected, found): {wrong_api}"
    assert "api.internal_count" not in cython_objects, cython_objects
    catalog_objects = {
        name: role
        for name, role in cython_objects.items()
        if name == "catalog" or name.startswith("catalog.")
    }
    assert catalog_objects == EXPECTED_CATALOG_OBJECTS, catalog_objects
    settings_objects = {
        name: role
        for name, role in cython_objects.items()
        if name == "settings" or name.startswith("settings.")
    }
    assert settings_objects == EXPECTED_SETTINGS_OBJECTS, settings_objects
    assert "settings._CACHE" not in inventory, inventory
    assert "settings.Options.scratch" not in inventory, inventory
    plugins_objects = {
        name: role
        for name, role in cython_objects.items()
        if name == "plugins" or name.startswith("plugins.")
    }
    assert plugins_objects == EXPECTED_PLUGINS_OBJECTS, plugins_objects
    assert "plugins._REGISTRY" not in inventory, inventory
    assert "plugins.Counter.total" not in inventory, inventory
    measure_objects = {
        name: role
        for name, role in cython_objects.items()
        if name == "measure" or name.startswith("measure.")
    }
    assert measure_objects == EXPECTED_MEASURE_OBJECTS, measure_objects
    palette_objects = {
        name: role for name, role in cython_objects.items() if "palette" in name
    }
    assert palette_objects == EXPECTED_PALETTE_OBJECTS, palette_objects
    for stub in ("catalog", "catalog.Item", "catalog.lookup", "catalog.CatalogError"):
        assert (GENERATED_DIR / f"{stub}.rst").is_file(), stub
        assert (output / "generated" / f"{stub}.html").is_file(), stub

    source_page = output / "_cython_modules" / "geometry.pyx.html"
    assert source_page.is_file(), "The live example has no Cython source page."
    page_html = source_page.read_text(encoding="utf-8")
    assert '<div class="viewcode-block" id="geometry.centroid">' in page_html
    assert (output / "_cython_modules" / "index.html").is_file()

    example_html = (output / "example.html").read_text(encoding="utf-8")
    assert 'href="_cython_modules/geometry.pyx.html#geometry.centroid"' in example_html
    tables = re.findall(r'<table class="autosummary.*?</table>', example_html, re.S)
    assert len(tables) == 2, tables
    # The geometry table links to the targets that autocython registers above it.
    assert {"function", "type", "class"} <= cython_reference_types(tables[0]), tables[0]
    assert "generated/catalog.html" in example_html
    signatures = cython_signatures(example_html)
    shapes_signatures = [sig for sig in signatures if "shapes." in sig]
    assert len(shapes_signatures) == len(EXPECTED_SHAPES_SIGNATURES), shapes_signatures
    for signature, prefix in zip(shapes_signatures, EXPECTED_SHAPES_SIGNATURES):
        assert signature.startswith(prefix), (prefix, shapes_signatures)
    records_signatures = [sig for sig in signatures if "records." in sig]
    assert len(records_signatures) == len(EXPECTED_RECORDS_SIGNATURES), records_signatures
    for signature, prefix in zip(records_signatures, EXPECTED_RECORDS_SIGNATURES):
        assert signature.startswith(prefix), (prefix, records_signatures)
    assert records_signatures[-1] == EXPECTED_RECORDS_SIGNATURES[-1], records_signatures
    palette_signatures = [sig for sig in signatures if "palette" in sig]
    assert palette_signatures == list(EXPECTED_PALETTE_SIGNATURES), palette_signatures
    api_signatures = [sig for sig in signatures if "api." in sig]
    position = 0
    for prefix in EXPECTED_API_SIGNATURES:
        position = next(
            (
                index + 1
                for index, signature in enumerate(api_signatures[position:], position)
                if signature.startswith(prefix)
            ),
            None,
        )
        assert position is not None, (prefix, api_signatures)
    settings_signatures = [
        signature
        for signature in signatures
        if signature.startswith("settings.")
        and (" = " in signature or signature.endswith(": str"))
    ]
    assert settings_signatures == list(EXPECTED_SETTINGS_SIGNATURES), settings_signatures
    plugins_signatures = [signature for signature in signatures if "plugins." in signature]
    assert len(plugins_signatures) == len(EXPECTED_PLUGINS_SIGNATURES), plugins_signatures
    for prefix in EXPECTED_PLUGINS_SIGNATURES:
        matches = [s for s in plugins_signatures if s.startswith(prefix)]
        assert len(matches) == 1, (prefix, plugins_signatures)
    measure_signatures = [signature for signature in signatures if "measure." in signature]
    assert len(measure_signatures) == len(EXPECTED_MEASURE_SIGNATURES), measure_signatures
    for prefix in EXPECTED_MEASURE_SIGNATURES:
        matches = [s for s in measure_signatures if s.startswith(prefix)]
        assert len(matches) == 1, (prefix, measure_signatures)
    assert not any("__pyx" in s or "[" in s for s in measure_signatures), measure_signatures
    links = cython_signature_links(example_html)
    expected_links = {
        # Signatures are spelled as written: no implied ``except *``, no typed ``self``.
        "cpdef double geometry.distance(Point a, Point b)": ["geometry.Point"] * 2,
        "def api.describe(Point point) -> str": ["geometry.Point"],
        "SampleCount records.Series.count": ["records.SampleCount"],
        # A data value that names a documented object links to it.
        "settings.DEFAULT_MODE = Mode.FAST": ["settings.Mode.FAST"],
        # The return type and the three parameters.
        "cpdef number measure.clamp(number value, number low, number high)": [
            "measure.number"
        ]
        * 4,
    }
    for signature, titles in expected_links.items():
        assert [title for _, title in links[signature]] == titles, (signature, links)
    assert re.search(
        r'class="reference internal" href="[^"#]*#cython-function-[0-9a-f]+"'
        r"[^>]*>(?:<[^>]+>)*measure\.clamp",
        example_html,
    ), "the :any: reference to measure.clamp is not resolved"
    missing = {
        "function",
        "type",
        "class",
        "field",
        "data",
        "struct",
        "union",
        "enum",
        "enumerator",
        "ctypedef",
        "property",
        "exception",
        "module",
    } - cython_reference_types(example_html)
    assert not missing, f"example.html has no resolved cross-reference to: {missing}"
