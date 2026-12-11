"""Sphinx builds rendering Python module data, class attributes, and instance attributes."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from support import (
    assert_sphinx_success,
    build_sphinx,
    cython_reference_types,
    cython_signatures,
    read_inventory,
)

PDATA_PYX = (
    '"""Python data."""\n'
    "import enum\n"
    "\n"
    "#: The limit.\n"
    "LIMIT = 10\n"
    "RATIO: float = 0.5\n"
    '"""The ratio."""\n'
    "\n"
    "\n"
    "class Color(enum.Enum):\n"
    '    """Colors."""\n'
    "\n"
    "    RED = 1  #: Red.\n"
    "    GREEN = 2  #: Green.\n"
    "\n"
    "\n"
    "class Config:\n"
    '    """Settings."""\n'
    "\n"
    "    retries = 3  #: Retries.\n"
    "\n"
    "    def __init__(self, name):\n"
    "        #: The name.\n"
    "        self.name: str = name\n"
    "\n"
    "\n"
    "cdef class Counter:\n"
    '    """A counter."""\n'
    "\n"
    "    step = 1  #: Step.\n"
)

MODULE_PAGE = "API\n===\n\n.. autocython:: pdata\n   :members:\n   :member-order: bysource\n"


def _build(
    make_sphinx_project,
    page: str,
    *,
    files: dict[str, str] | None = None,
    conf_extra: str = "",
) -> tuple[Path, str, str]:
    """Build one page with warnings as errors; return the project, HTML and output."""
    project = make_sphinx_project(
        cython_files=files or {"pdata.pyx": PDATA_PYX},
        pages={"index.rst": page},
        conf_extra=conf_extra,
    )
    result = build_sphinx(project)
    assert_sphinx_success(result)
    page_html = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    return project, page_html, result.stdout + result.stderr


def _data_signatures(page_html: str) -> list[str]:
    return [
        signature
        for signature in cython_signatures(page_html)
        if " = " in signature or signature.endswith(": str")
    ]


def _text(page_html: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", page_html))


def test_automodule_renders_python_data(make_sphinx_project) -> None:
    project, page_html, _ = _build(make_sphinx_project, MODULE_PAGE)

    assert _data_signatures(page_html) == [
        "pdata.LIMIT = 10",
        "pdata.RATIO: float = 0.5",
        "pdata.Color.RED = 1",
        "pdata.Color.GREEN = 2",
        "pdata.Config.retries = 3",
        "pdata.Config.name: str",
        "pdata.Counter.step = 1",
    ]
    inventory = read_inventory(project / "_build" / "html-1" / "objects.inv")
    assert inventory["pdata.LIMIT"] == "cython:data"
    assert inventory["pdata.Config.retries"] == "cython:field"
    assert inventory["pdata.Config.name"] == "cython:field"
    text = _text(page_html)
    for docstring in ("The limit.", "The ratio.", "Retries.", "The name."):
        assert docstring in text


def test_python_data_roles_resolve(make_sphinx_project) -> None:
    page = MODULE_PAGE + (
        "\nSee :cython:data:`pdata.LIMIT`, :cython:attr:`pdata.Config.retries`, "
        ":cython:field:`pdata.Counter.step` and :cython:obj:`pdata.RATIO`.\n"
    )

    _, page_html, _ = _build(make_sphinx_project, page)

    assert {"data", "field"} <= cython_reference_types(page_html)


def test_autodata_and_autoattribute(make_sphinx_project) -> None:
    page = (
        "API\n===\n\n.. cython:autodata:: pdata.RATIO\n\n"
        ".. cython:autoattribute:: pdata.Config.name\n"
    )

    _, page_html, _ = _build(make_sphinx_project, page)

    assert cython_signatures(page_html) == [
        "pdata.RATIO: float = 0.5",
        "pdata.Config.name: str",
    ]


def test_no_value_hides_python_values(make_sphinx_project) -> None:
    page = "API\n===\n\n.. autocython:: pdata\n   :members:\n   :no-value:\n"

    _, page_html, _ = _build(make_sphinx_project, page)

    signatures = cython_signatures(page_html)
    expected_signatures = (
        "pdata.LIMIT",
        "pdata.RATIO: float",
        "pdata.Color.RED",
        "pdata.Config.retries",
    )
    for expected in expected_signatures:
        assert expected in signatures
    assert not any(" = " in signature for signature in signatures)


def test_lambda_value_keeps_its_defaults(make_sphinx_project) -> None:
    files = {"lam.pyx": "F = lambda x=1, *, k=2: x  #: A lambda.\n"}
    page = "API\n===\n\n.. autocython:: lam\n   :members:\n"

    _, page_html, _ = _build(make_sphinx_project, page, files=files)

    assert cython_signatures(page_html) == ["lam.F = lambda x=1, *, k=2: x"]
    assert "A lambda." in _text(page_html)


def test_meta_hide_value(make_sphinx_project) -> None:
    files = {"hv.pyx": 'SECRET = "x"\n"""Hidden.\n\n:meta hide-value:\n"""\n'}
    page = "API\n===\n\n.. autocython:: hv\n   :members:\n"

    _, page_html, _ = _build(make_sphinx_project, page, files=files)

    assert cython_signatures(page_html) == ["hv.SECRET"]
    assert ":meta" not in _text(page_html)


def test_annotation_replaces_type_and_value(make_sphinx_project) -> None:
    page = (
        "API\n===\n\n.. cython:autodata:: pdata.RATIO\n   :annotation: = 1.0\n\n"
        ".. cython:autodata:: pdata.LIMIT\n   :annotation:\n"
    )

    _, page_html, _ = _build(make_sphinx_project, page)

    assert cython_signatures(page_html) == ["pdata.RATIO = 1.0", "pdata.LIMIT"]


def test_typehints_none_keeps_the_value(make_sphinx_project) -> None:
    _, page_html, _ = _build(
        make_sphinx_project, MODULE_PAGE, conf_extra='cython_typehints = "none"\n'
    )

    signatures = cython_signatures(page_html)
    assert "pdata.RATIO = 0.5" in signatures
    assert "pdata.Config.name" in signatures


EVENT_RECORDER = """
import json
import pathlib

EVENT_LOG = pathlib.Path(__file__).parent / "events.jsonl"


def record(event, **data):
    with EVENT_LOG.open("a", encoding="utf-8") as log:
        log.write(json.dumps({"event": event, **data}) + "\\n")


def on_signature(app, what, name, obj, options, signature):
    record("cython-process-signature", what=what, name=name, signature=signature)


def on_skip(app, what, name, obj, skip, options):
    record("cython-skip-member", what=what, name=name)


def setup(app):
    app.connect("cython-process-signature", on_signature)
    app.connect("cython-skip-member", on_skip)
"""


def _events(project: Path, event: str) -> list[dict[str, object]]:
    log = project / "events.jsonl"
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    return [record for record in records if record["event"] == event]


def test_python_data_events(make_sphinx_project) -> None:
    project, _, _ = _build(make_sphinx_project, MODULE_PAGE, conf_extra=EVENT_RECORDER)

    signatures = {
        record["name"]: record for record in _events(project, "cython-process-signature")
    }
    assert signatures["pdata.LIMIT"]["what"] == "data"
    assert signatures["pdata.LIMIT"]["signature"] == "pdata.LIMIT = 10"
    assert signatures["pdata.Config.retries"]["what"] == "attribute"
    skips = _events(project, "cython-skip-member")
    assert {"what": "class", "name": "retries", "event": "cython-skip-member"} in skips


def _rows(page_html: str) -> list[tuple[str, ...]]:
    rows = []
    for table in re.findall(r'<table class="autosummary[^"]*">(.*?)</table>', page_html, re.S):
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S):
            cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
            rows.append(tuple(_text(cell).strip() for cell in cells))
    return rows


def test_autosummary_lists_python_data(make_sphinx_project) -> None:
    page = "API\n===\n\n.. cython:autosummary::\n\n   pdata.LIMIT\n   pdata.Config\n"

    _, page_html, _ = _build(make_sphinx_project, page)

    rows = _rows(page_html)
    assert [row[1] for row in rows] == ["The limit.", "Settings."]
    assert rows[0][0].startswith("pdata.LIMIT")
    assert rows[1][0].startswith("pdata.Config")


def test_malformed_signature_is_not_reported(make_sphinx_project) -> None:
    _, _, output = _build(make_sphinx_project, MODULE_PAGE)

    assert "Malformed Cython" not in output
