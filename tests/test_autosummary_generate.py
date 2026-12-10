"""Settings, scanning, and stub generation for ``cython:autosummary``."""

from __future__ import annotations

import os
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from cython_sphinx_plugin.sphinx.autosummary_generate import (
    AutosummaryEntry,
    find_autosummary_entries,
)
from cython_sphinx_plugin.sphinx.config import (
    AUTOSUMMARY_SETTINGS,
    get_autosummary_settings,
    register_config,
)
from support import assert_sphinx_success, build_sphinx, cython_reference_types

GEO_PYX = '''"""Geo module."""

cdef class Point:
    """A point."""
    cdef public double x
    def __init__(self, x):
        """Init."""
    cpdef double norm(self):
        """The norm."""
        return 0

def distance(a, b):
    """Distance."""

def helper():
    """Helper."""

class GeoError(Exception):
    """An error."""

cdef struct Pair:
    int a

cdef public int counter  #: The counter.
'''
PACKAGE = {
    "pkg/__init__.pyx": '"""The package."""\n\ndef top():\n    """Top."""\n',
    "pkg/one.pyx": '"""One."""\n\ndef f():\n    """F."""\n',
    "pkg/sub/__init__.pxd": "cdef int sub_value\n",
    "pkg/sub/leaf.pyx": '"""Leaf."""\n',
    "plain/y.pyx": '"""Y."""\n',
}
FILES = {"geo.pyx": GEO_PYX, **PACKAGE}


# --- Settings ----------------------------------------------------------------

SPHINX_DEFAULTS = {
    "generate": True,
    "generate_overwrite": True,
    "context": {},
    "filename_map": {},
    "imported_members": False,
    "ignore_module_all": True,
}
SPHINX_SCOPES = {
    "generate": "env",
    "generate_overwrite": "",
    "context": "env",
    "filename_map": "html",
    "imported_members": "",
    "ignore_module_all": "env",
}


def _app(inherit: bool = True, **values) -> SimpleNamespace:
    config = SimpleNamespace(cython_inherit_autodoc_defaults=inherit)
    for key in SPHINX_DEFAULTS:
        setattr(config, f"cython_autosummary_{key}", None)
    for name, value in values.items():
        setattr(config, name, value)
    return SimpleNamespace(config=config, confdir="/conf")


def test_settings_default_to_sphinx_defaults() -> None:
    settings = get_autosummary_settings(_app())

    assert {key: getattr(settings, key) for key in SPHINX_DEFAULTS} == SPHINX_DEFAULTS


def test_settings_fall_back_to_autosummary_values() -> None:
    values = {
        "generate": ["index"],
        "generate_overwrite": False,
        "context": {"a": 1},
        "filename_map": {"x": "y"},
        "imported_members": True,
        "ignore_module_all": False,
    }
    app = _app(**{f"autosummary_{key}": value for key, value in values.items()})

    settings = get_autosummary_settings(app)

    assert {key: getattr(settings, key) for key in values} == values


def test_own_settings_win_and_inheritance_can_be_switched_off() -> None:
    app = _app(cython_autosummary_generate=False, autosummary_generate=True)
    assert get_autosummary_settings(app).generate is False

    app = _app(inherit=False, autosummary_generate_overwrite=False)
    assert get_autosummary_settings(app).generate_overwrite is True


def test_settings_use_sphinx_rebuild_scopes() -> None:
    app = MagicMock()
    register_config(app)
    scopes = {
        call.args[0]: call.args[2] for call in app.add_config_value.call_args_list
    }

    assert set(AUTOSUMMARY_SETTINGS) == {f"cython_autosummary_{key}" for key in SPHINX_SCOPES}
    assert {
        key: scopes[f"cython_autosummary_{key}"] for key in SPHINX_SCOPES
    } == SPHINX_SCOPES


# --- Scanner -----------------------------------------------------------------


def _entries(text: str, *, markdown: bool = False, filename: str = "/docs/index.rst"):
    return find_autosummary_entries(
        text.splitlines(), filename=Path(filename), markdown=markdown
    )


def test_scanner_reads_rst_directives_and_options() -> None:
    text = (
        ".. cython:autosummary::\n"
        "   :toctree: generated\n"
        "   :template: custom.rst\n"
        "   :recursive:\n"
        "   :nosignatures:\n"
        "\n"
        "   geo.distance\n"
        "   ~geo.Point\n"
        "\n"
        "Text.\n"
        "\n"
        ".. cython:autosummary::\n"
        "\n"
        "   geo.helper\n"
    )

    assert _entries(text) == [
        AutosummaryEntry("geo.distance", str(Path("/docs/generated")), "custom.rst", True),
        AutosummaryEntry("geo.Point", str(Path("/docs/generated")), "custom.rst", True),
        AutosummaryEntry("geo.helper", None, "", False),
    ]


@pytest.mark.parametrize(
    "directive",
    [
        ".. cython:module:: geo",
        ".. cython:currentmodule:: geo",
        ".. cython:automodule:: geo",
        ".. autocython:: geo",
    ],
)
def test_scanner_tracks_the_current_module(directive) -> None:
    text = f"{directive}\n\n.. cython:autosummary::\n\n   distance\n   geo.helper\n"

    assert [entry.name for entry in _entries(text)] == ["geo.distance", "geo.helper"]


def test_scanner_ignores_python_autosummary() -> None:
    assert _entries(".. autosummary::\n   :toctree: x\n\n   os.path\n") == []


@pytest.mark.parametrize("fence", ["```", ":::"])
def test_scanner_reads_myst_directives_with_option_lines(fence) -> None:
    text = (
        "# API\n\n"
        f"{fence}{{cython:module}} geo\n{fence}\n\n"
        f"{fence}{{cython:autosummary}}\n"
        ":toctree: generated\n"
        ":recursive:\n"
        "\n"
        "distance\n"
        f"{fence}\n"
    )

    assert _entries(text, markdown=True, filename="/docs/index.md") == [
        AutosummaryEntry("geo.distance", str(Path("/docs/generated")), "", True)
    ]


def test_scanner_reads_myst_yaml_options() -> None:
    text = (
        "```{cython:autosummary}\n"
        "---\n"
        "toctree: generated\n"
        "template: custom.rst\n"
        "---\n"
        "geo.distance\n"
        "```\n"
    )

    assert _entries(text, markdown=True, filename="/docs/index.md") == [
        AutosummaryEntry("geo.distance", str(Path("/docs/generated")), "custom.rst", False)
    ]


# --- Generation --------------------------------------------------------------


def _table(names: list[str], options: str = "   :toctree: generated\n") -> str:
    return ".. cython:autosummary::\n" + options + "\n" + "".join(f"   {n}\n" for n in names)


def _project(make_sphinx_project, pages, conf_extra: str = "", **kwargs) -> Path:
    if isinstance(pages, str):
        pages = {"index.rst": "API\n===\n\n" + pages}
    return make_sphinx_project(
        cython_files=FILES, pages=pages, conf_extra=conf_extra, **kwargs
    )


def _docs(project: Path) -> Path:
    return project / "docs"


def _stub(project: Path, name: str, directory: str = "generated") -> str:
    return (_docs(project) / directory / f"{name}.rst").read_text(encoding="utf-8")


def _read(project: Path, page: str) -> str:
    return (project / "_build" / "html-1" / page).read_text(encoding="utf-8")


def _output(result) -> str:
    return result.stdout + result.stderr


def _build(project: Path, **kwargs):
    result = build_sphinx(project, **kwargs)
    assert_sphinx_success(result)
    return result


def test_stubs_are_generated_with_the_packaged_templates(make_sphinx_project) -> None:
    names = ["geo", "geo.Point", "geo.distance", "geo.counter", "geo.Point.norm"]
    project = _project(make_sphinx_project, _table(names))
    result = _build(project)

    module = _stub(project, "geo")
    assert "geo\n===" in module
    assert ".. cython:automodule:: geo" in module
    point = _stub(project, "geo.Point")
    assert ".. cython:currentmodule:: geo" in point
    assert re.search(r"\.\. cython:autoclass:: Point\n\s+:module: geo", point)
    assert ".. cython:autofunction:: distance" in _stub(project, "geo.distance")
    assert ".. cython:autodata:: counter" in _stub(project, "geo.counter")
    assert ".. cython:automethod:: Point.norm" in _stub(project, "geo.Point.norm")
    assert "[cython-autosummary] generating" in _output(result)
    # Sphinx reads sources as utf-8-sig by default; stubs are written without a BOM.
    assert not (_docs(project) / "generated" / "geo.rst").read_bytes().startswith(b"\xef")
    assert "WARNING" not in _output(result)


def test_struct_and_exception_stubs_use_type_and_exception_directives(
    make_sphinx_project,
) -> None:
    project = _project(make_sphinx_project, _table(["geo.Pair", "geo.GeoError"]))
    _build(project)

    assert ".. cython:autotype:: Pair" in _stub(project, "geo.Pair")
    assert ".. cython:autoexception:: GeoError" in _stub(project, "geo.GeoError")


def test_module_stub_lists_members_and_links_to_class_stubs(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, _table(["geo", "geo.Point"]))
    _build(project)

    module = _stub(project, "geo")
    for name in ("distance", "helper", "Point", "GeoError", "Pair", "counter"):
        assert re.search(rf"^\s+{name}$", module, re.M), name
    # The module stub's table links to the class registered by the class stub.
    assert "type" in cython_reference_types(_read(project, "generated/geo.html"))


def test_generation_can_be_switched_off(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project,
        _table(["geo.distance"]),
        conf_extra="cython_autosummary_generate = False\n",
    )
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    assert not (_docs(project) / "generated").exists()
    assert "stub file not found 'geo.distance'" in _output(result)


def test_a_list_of_documents_limits_scanning(make_sphinx_project) -> None:
    pages = {
        "index.rst": "Top\n===\n\n.. toctree::\n\n   one\n   two\n",
        "one.rst": "One\n===\n\n" + _table(["geo.distance"]),
        "two.rst": "Two\n===\n\n" + _table(["geo.helper"]),
    }
    project = _project(
        make_sphinx_project, pages, conf_extra='cython_autosummary_generate = ["one"]\n'
    )
    build_sphinx(project, warning_is_error=False)

    generated = _docs(project) / "generated"
    assert (generated / "geo.distance.rst").is_file()
    assert not (generated / "geo.helper.rst").exists()


def test_missing_document_in_the_generate_list_warns(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project,
        _table(["geo.distance"]),
        conf_extra='cython_autosummary_generate = ["index", "nowhere"]\n',
    )
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    assert "file not found: nowhere" in _output(result)
    assert (_docs(project) / "generated" / "geo.distance.rst").is_file()


def test_overwrite_off_keeps_an_edited_stub(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project,
        _table(["geo.distance"]),
        conf_extra="cython_autosummary_generate_overwrite = False\n",
    )
    _build(project)
    stub = _docs(project) / "generated" / "geo.distance.rst"
    stub.write_text("Edited\n======\n", encoding="utf-8")
    _build(project)

    assert stub.read_text(encoding="utf-8") == "Edited\n======\n"


def test_overwrite_on_replaces_an_edited_stub(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, _table(["geo.distance"]))
    _build(project)
    stub = _docs(project) / "generated" / "geo.distance.rst"
    stub.write_text("Edited\n======\n", encoding="utf-8")
    _build(project)

    assert ".. cython:autofunction:: distance" in stub.read_text(encoding="utf-8")


def test_unchanged_stubs_are_not_rewritten(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, _table(["geo.distance"]))
    _build(project)
    stub = _docs(project) / "generated" / "geo.distance.rst"
    os.utime(stub, (1_000_000, 1_000_000))
    _build(project)

    assert stub.stat().st_mtime == 1_000_000


def test_recursive_documents_submodules_and_subpackages(make_sphinx_project) -> None:
    options = "   :toctree: generated\n   :recursive:\n"
    project = _project(make_sphinx_project, _table(["pkg"], options))
    result = _build(project)

    generated = _docs(project) / "generated"
    for name in ("pkg", "pkg.one", "pkg.sub", "pkg.sub.leaf"):
        assert (generated / f"{name}.rst").is_file(), name
    assert ".. cython:automodule:: pkg.sub.leaf" in _stub(project, "pkg.sub.leaf")
    assert "WARNING" not in _output(result)


def test_recursive_on_a_directory_without_cython_init_warns(make_sphinx_project) -> None:
    options = "   :toctree: generated\n   :recursive:\n"
    project = _project(make_sphinx_project, _table(["plain"], options))
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    assert re.search(r"WARNING: .*'plain'", _output(result))
    assert not (_docs(project) / "generated" / "plain.rst").exists()


def test_stubs_follow_a_table_in_a_subdirectory(make_sphinx_project) -> None:
    pages = {
        "index.rst": "Top\n===\n\n.. toctree::\n\n   api/index\n",
        "api/index.rst": "API\n===\n\n" + _table(["geo.distance"]),
    }
    project = _project(make_sphinx_project, pages)
    result = _build(project)

    assert (_docs(project) / "api" / "generated" / "geo.distance.rst").is_file()
    assert not (_docs(project) / "generated").exists()
    assert "WARNING" not in _output(result)


def test_templates_path_override_and_template_option(make_sphinx_project) -> None:
    pages = (
        _table(["geo.distance"])
        + "\n"
        + _table(["geo.helper"], "   :toctree: generated\n   :template: custom.rst\n")
    )
    project = _project(
        make_sphinx_project, pages, conf_extra='templates_path = ["_templates"]\n'
    )
    # Templates live next to conf.py; test builds use ``-c project``, so confdir != srcdir.
    templates = project / "_templates"
    (templates / "cython_autosummary").mkdir(parents=True)
    (templates / "cython_autosummary" / "base.rst").write_text(
        "{{ fullname | underline }}\n\nOverridden base for {{ objname }}.\n",
        encoding="utf-8",
    )
    (templates / "custom.rst").write_text(
        "{{ fullname | underline }}\n\nCustom template.\n", encoding="utf-8"
    )
    _build(project)

    assert "Overridden base for distance." in _stub(project, "geo.distance")
    assert "Custom template." in _stub(project, "geo.helper")


def test_context_and_filename_map_apply(make_sphinx_project) -> None:
    pages = _table(["geo.distance"], "   :toctree: generated\n   :template: ctx.rst\n")
    conf = (
        'templates_path = ["_templates"]\n'
        'cython_autosummary_context = {"extra": "From the context."}\n'
        'cython_autosummary_filename_map = {"geo.distance": "dist"}\n'
    )
    project = _project(make_sphinx_project, pages, conf_extra=conf)
    (project / "_templates").mkdir()
    (project / "_templates" / "ctx.rst").write_text(
        "{{ fullname | underline }}\n\n{{ extra }}\n", encoding="utf-8"
    )
    result = _build(project)

    assert "From the context." in _stub(project, "dist")
    assert "generated/dist.html" in _read(project, "index.html")
    assert "WARNING" not in _output(result)


def test_skip_member_handler_removes_a_member_from_generated_lists(
    make_sphinx_project,
) -> None:
    handler = (
        "def setup(app):\n"
        "    def skip(app, what, name, obj, skip, options):\n"
        "        return True if name == 'helper' else None\n"
        "    app.connect('cython-skip-member', skip)\n"
    )
    project = _project(make_sphinx_project, _table(["geo"]), conf_extra=handler)
    _build(project)

    module = _stub(project, "geo")
    assert re.search(r"^\s+distance$", module, re.M)
    assert not re.search(r"^\s+helper$", module, re.M)


def test_source_suffix_without_rst_warns_and_skips_generation(make_sphinx_project) -> None:
    page = "# API\n\n```{cython:autosummary}\n:toctree: generated\n\ngeo.distance\n```\n"
    project = _project(
        make_sphinx_project,
        {"index.md": page},
        conf_extra='source_suffix = {".md": "markdown"}\n',
        extensions=["myst_parser"],
    )
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    assert "source_suffix does not contain .rst" in _output(result)
    assert not (_docs(project) / "generated").exists()


def test_myst_pages_are_scanned(make_sphinx_project) -> None:
    page = "# API\n\n```{cython:autosummary}\n:toctree: generated\n\ngeo.distance\n```\n"
    project = _project(
        make_sphinx_project,
        {"index.md": page},
        conf_extra='source_suffix = {".rst": "restructuredtext", ".md": "markdown"}\n',
        extensions=["myst_parser"],
    )
    result = _build(project)

    assert ".. cython:autofunction:: distance" in _stub(project, "geo.distance")
    assert "WARNING" not in _output(result)


def test_invalid_setting_warns_once_at_conf_py(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project,
        _table(["geo.distance"], "   :nosignatures:\n"),
        conf_extra='cython_autosummary_generate_overwrite = "yes"\n',
    )
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    warnings = re.findall(
        r"conf\.py.*WARNING: .*cython_autosummary_generate_overwrite", _output(result)
    )
    assert len(warnings) == 1


def test_default_members_option_duplicates_targets_as_in_python_autosummary(
    make_sphinx_project,
) -> None:
    # Pinned: the module stub documents its members, and so does the class stub, as
    # with Python's autosummary and autodoc_default_options = {"members": True}.
    project = _project(
        make_sphinx_project,
        _table(["geo", "geo.Point"]),
        conf_extra='autodoc_default_options = {"members": True}\n',
    )
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    assert re.search(r"WARNING: .*[Dd]uplicate.*geo\.Point", _output(result))
