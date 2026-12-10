"""Sphinx builds for the ``cython:autosummary`` table."""

from __future__ import annotations

import html
import re
from pathlib import Path

import pytest
from sphinx.ext.autosummary import mangle_signature

from support import assert_sphinx_success, build_sphinx, cython_reference_types


def _mangled(parameters: str, max_chars: int) -> str:
    """Sphinx's mangled signature as HTML shows it: smartquotes turn ``...`` into ``…``."""
    return mangle_signature(parameters, max_chars=max_chars).replace("...", "…")

GEO_PYX = '''"""Geo module."""

cdef class Point:
    """A point in the plane. More text."""
    cdef public double x
    def __init__(self, x, y=0):
        """Init."""
    cpdef double norm(self):
        """Return the norm. Second sentence."""
        return 0

def distance(a, b, scale=1.0, offset=0.0, extra=None, another_long_name=None):
    """Distance between points.

    Long text.
    """

def sig_doc(a):
    """sig_doc(a, b) -> int

    Signature in the docstring. Rest.
    """

def a_function_with_a_rather_long_name_for_tests(first, second, third):
    """Long name."""

def no_params():
    """No parameters."""

def google(x):
    """Scale a value.

    Args:
        x: The value.
    """

cdef public int counter  #: The counter value.

cdef struct Pair:
    int a
'''
FILES = {"geo.pyx": GEO_PYX}
# Generation must not touch the hand-written stub pages of these tests.
NO_GENERATE = "cython_autosummary_generate = False\n"


def _project(make_sphinx_project, pages, conf_extra: str = "", **kwargs) -> Path:
    if isinstance(pages, str):
        pages = {"index.rst": pages}
    return make_sphinx_project(
        cython_files=FILES,
        pages=pages,
        conf_extra=NO_GENERATE + conf_extra,
        **kwargs,
    )


def _page(names: list[str], options: str = "", heading: str = "API") -> str:
    body = "".join(f"   {name}\n" for name in names)
    return (
        f"{heading}\n{'=' * len(heading)}\n\n.. cython:autosummary::\n{options}\n{body}"
    )


def _read(project: Path, page: str = "index.html", name: str = "html-1") -> str:
    return (project / "_build" / name / page).read_text(encoding="utf-8")


def _output(result) -> str:
    return result.stdout + result.stderr


def _text(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def _tables(page_html: str) -> list[str]:
    return re.findall(r'<table class="([^"]*)"', page_html)


def _rows(page_html: str) -> list[tuple[str, str]]:
    """The (name and signature, summary) text of every autosummary table row."""
    rows = []
    for table in re.findall(r'<table class="autosummary[^"]*">(.*?)</table>', page_html, re.S):
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S):
            cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
            rows.append(tuple(_text(cell) for cell in cells))
    return rows


def _build(project: Path, **kwargs):
    result = build_sphinx(project, **kwargs)
    assert_sphinx_success(result)
    return result


def test_table_has_one_row_per_name_and_links_through_cython_obj(
    make_sphinx_project,
) -> None:
    page = _page(["geo.distance", "geo.Point", "geo.counter"]) + (
        "\n.. autocython:: geo\n   :members:\n   :undoc-members:\n"
    )
    project = _project(make_sphinx_project, page)
    result = _build(project)

    index = _read(project)
    assert [row[1] for row in _rows(index)] == [
        "Distance between points.",
        "A point in the plane.",
        "The counter value.",
    ]
    assert any(classes.startswith("autosummary") for classes in _tables(index))
    assert {"function", "type", "data"} <= cython_reference_types(index)
    assert "WARNING" not in _output(result)


def test_class_option_adds_table_classes(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, _page(["geo.distance"], "   :class: extra\n"))
    _build(project)

    (classes,) = [c for c in _tables(_read(project)) if "autosummary" in c]
    assert "autosummary" in classes.split()
    assert "extra" in classes.split()


def test_tilde_shows_the_last_component(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, _page(["~geo.Point.norm"]))
    _build(project)

    assert _rows(_read(project)) == [("norm()", "Return the norm.")]


def test_long_signatures_are_mangled_to_the_remaining_width(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, _page(["geo.distance", "geo.Point"]))
    _build(project)

    distance_parameters = "(a, b, scale=1.0, offset=0.0, extra=None, another_long_name=None)"
    expected = [
        "geo.distance"
        + _mangled(distance_parameters, 50 - len("geo.distance")),
        "geo.Point" + _mangled("(x, y=0)", 50 - len("geo.Point")),
    ]
    assert [row[0] for row in _rows(_read(project))] == expected


def test_long_names_keep_at_least_ten_signature_characters(make_sphinx_project) -> None:
    name = "geo.a_function_with_a_rather_long_name_for_tests"
    assert 50 - len(name) < 10
    project = _project(make_sphinx_project, _page([name]))
    _build(project)

    assert [row[0] for row in _rows(_read(project))] == [
        name + _mangled("(first, second, third)", 10)
    ]


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ("   :signatures: short\n", ["geo.distance(…)", "geo.no_params()", "geo.counter"]),
        ("   :signatures: none\n", ["geo.distance", "geo.no_params", "geo.counter"]),
        ("   :nosignatures:\n", ["geo.distance", "geo.no_params", "geo.counter"]),
    ],
)
def test_signature_styles(make_sphinx_project, options, expected) -> None:
    project = _project(
        make_sphinx_project, _page(["geo.distance", "geo.no_params", "geo.counter"], options)
    )
    _build(project)

    assert [row[0] for row in _rows(_read(project))] == expected


def test_data_attributes_and_types_have_no_signature(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project, _page(["geo.counter", "geo.Point.x", "geo.Pair"])
    )
    _build(project)

    assert [row[0] for row in _rows(_read(project))] == [
        "geo.counter",
        "geo.Point.x",
        "geo.Pair",
    ]


def test_invalid_signatures_value_is_an_error(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project, _page(["geo.distance"], "   :signatures: bogus\n")
    )
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    assert re.search(r"ERROR.*invalid option value.*signatures", _output(result), re.S)
    assert _rows(_read(project)) == []


def test_summary_follows_cython_process_docstring(make_sphinx_project) -> None:
    handler = (
        "def setup(app):\n"
        "    def handle(app, what, name, obj, options, lines):\n"
        "        if name == 'geo.distance':\n"
        "            lines[:] = ['Handled summary. Second.']\n"
        "    app.connect('cython-process-docstring', handle)\n"
    )
    project = _project(make_sphinx_project, _page(["geo.distance"]), conf_extra=handler)
    _build(project)

    assert _rows(_read(project))[0][1] == "Handled summary."


def test_summary_after_napoleon(make_sphinx_project) -> None:
    # Only the docstring conversion is checked: napoleon's skip decision with obj=None
    # depends on the Python version (None.__doc__).
    project = _project(
        make_sphinx_project, _page(["geo.google"]), extensions=["sphinx.ext.napoleon"]
    )
    _build(project)

    assert _rows(_read(project))[0][1] == "Scale a value."
    assert "Args:" not in _read(project)


def test_docstring_signature_line_is_the_signature_not_the_summary(
    make_sphinx_project,
) -> None:
    project = _project(make_sphinx_project, _page(["geo.sig_doc"]))
    _build(project)

    assert _rows(_read(project)) == [("geo.sig_doc(a, b)", "Signature in the docstring.")]


def test_names_relative_to_the_module_option(make_sphinx_project) -> None:
    project = _project(
        make_sphinx_project, _page(["distance", "Point"], "   :module: geo\n")
    )
    result = _build(project)

    assert [row[1] for row in _rows(_read(project))] == [
        "Distance between points.",
        "A point in the plane.",
    ]
    assert "WARNING" not in _output(result)


def test_names_relative_to_the_current_module(make_sphinx_project) -> None:
    page = "API\n===\n\n.. cython:currentmodule:: geo\n\n" + _page(["~distance"], heading="X")
    project = _project(make_sphinx_project, page)
    _build(project)

    assert _rows(_read(project)) == [
        (
            "distance"
            + _mangled(
                "(a, b, scale=1.0, offset=0.0, extra=None, another_long_name=None)", 42
            ),
            "Distance between points.",
        )
    ]


def test_unknown_name_warns_at_the_directive_and_gets_no_row(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, _page(["geo.nothing", "geo.distance"]))
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    assert re.search(r"index\.rst:\d+: WARNING: .*'geo\.nothing'", _output(result))
    assert [row[1] for row in _rows(_read(project))] == ["Distance between points."]


STUB = "{name}\n{line}\n\nStub for {name}.\n"


def _stubs(directory: str, *names: str) -> dict[str, str]:
    return {
        f"{directory}/{name}.rst": STUB.format(name=name, line="=" * len(name))
        for name in names
    }


def test_toctree_adds_a_hidden_toctree_with_a_caption(make_sphinx_project) -> None:
    pages = {
        "index.rst": _page(
            ["geo.distance", "geo.Point"], "   :toctree: generated\n   :caption: API pages\n"
        ),
        **_stubs("generated", "geo.distance", "geo.Point"),
    }
    project = _project(make_sphinx_project, pages)
    result = _build(project)

    index = _read(project)
    assert "toctree-wrapper" not in index
    assert "API pages" in index
    assert (project / "_build" / "html-1" / "generated" / "geo.Point.html").is_file()
    assert "WARNING" not in _output(result)


def test_missing_stub_document_warns(make_sphinx_project) -> None:
    pages = {
        "index.rst": _page(["geo.distance", "geo.Point"], "   :toctree: generated\n"),
        **_stubs("generated", "geo.distance"),
    }
    project = _project(make_sphinx_project, pages)
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    assert re.search(
        r"index\.rst:\d+: WARNING: .*stub file not found 'geo\.Point'", _output(result)
    )


def test_excluded_stub_document_warns(make_sphinx_project) -> None:
    pages = {
        "index.rst": _page(["geo.distance", "geo.Point"], "   :toctree: generated\n"),
        **_stubs("generated", "geo.distance", "geo.Point"),
    }
    project = _project(
        make_sphinx_project,
        pages,
        conf_extra='exclude_patterns = ["generated/geo.Point.rst"]\n',
    )
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    assert "references excluded document 'geo.Point'" in _output(result)
    assert "stub file not found" not in _output(result)


def test_toctree_is_relative_to_the_containing_document(make_sphinx_project) -> None:
    pages = {
        "index.rst": "Top\n===\n\n.. toctree::\n\n   api/index\n",
        "api/index.rst": _page(["geo.distance"], "   :toctree: generated\n"),
        **_stubs("api/generated", "geo.distance"),
    }
    project = _project(make_sphinx_project, pages)
    result = _build(project)

    built = project / "_build" / "html-1"
    assert (built / "api" / "generated" / "geo.distance.html").is_file()
    assert "generated/geo.distance.html" in _read(project, "api/index.html")
    assert "WARNING" not in _output(result)


def test_caption_without_toctree_warns(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, _page(["geo.distance"], "   :caption: Lost\n"))
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)

    assert "requires the :toctree: option" in _output(result)


def test_editing_a_summarized_source_rebuilds_the_page(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, _page(["geo.distance"]))
    _build(project)
    source = project / "cython" / "geo.pyx"
    source.write_text(
        source.read_text(encoding="utf-8").replace(
            "Distance between points.", "Edited distance."
        ),
        encoding="utf-8",
    )
    _build(project)

    assert _rows(_read(project))[0][1] == "Edited distance."


def test_works_in_a_myst_page(make_sphinx_project) -> None:
    page = "# API\n\n```{cython:autosummary}\n:nosignatures:\n\ngeo.distance\n```\n"
    project = _project(
        make_sphinx_project,
        {"index.md": page},
        conf_extra='source_suffix = {".rst": "restructuredtext", ".md": "markdown"}\n',
        extensions=["myst_parser"],
    )
    _build(project)

    assert _rows(_read(project)) == [("geo.distance", "Distance between points.")]


def test_parallel_build(make_sphinx_project) -> None:
    pages = {
        "index.rst": "Top\n===\n\n.. toctree::\n\n   one\n   two\n",
        "one.rst": _page(["geo.distance"], heading="One"),
        "two.rst": _page(["geo.Point"], heading="Two"),
    }
    project = _project(make_sphinx_project, pages)
    _build(project, workers=2)

    assert _rows(_read(project, "one.html", "html-2"))[0][1] == "Distance between points."
    assert _rows(_read(project, "two.html", "html-2"))[0][1] == "A point in the plane."
