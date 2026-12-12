"""The autodoc-process-signature and autodoc-process-bases bridges."""

from __future__ import annotations

import json
import re
from pathlib import Path

from support import assert_sphinx_success, build_sphinx, cython_signatures

BRIDGE_PYX = (
    '"""Bridges."""\n'
    "\n"
    "class Base:\n"
    '    """Base."""\n'
    "\n"
    "class Child(Base):\n"
    '    """Child."""\n'
    "\n"
    "def scale(x: float, factor: float = 2.0) -> float:\n"
    '    """Scale."""\n'
    "    return x * factor\n"
    "\n"
    "cpdef int count(int n):\n"
    '    """Count."""\n'
    "    return n\n"
    "\n"
    "X = 1  #: X.\n"
)

PAGE = "API\n===\n\n.. autocython:: bridges\n   :members:\n   :show-inheritance:\n"

RECORDER = """
import json
import pathlib

EVENT_LOG = pathlib.Path(__file__).parent / "events.jsonl"


def record(event, **data):
    with EVENT_LOG.open("a", encoding="utf-8") as log:
        log.write(json.dumps({"event": event, **data}) + "\\n")


def cython_signature(app, what, name, obj, options, signature):
    record("cython-process-signature", name=name, signature=signature)


def cython_bases(app, name, obj, options, bases):
    record("cython-process-bases", name=name, bases=list(bases))
"""

AUTODOC_HANDLERS = """

def autodoc_signature(app, what, name, obj, options, args, retann):
    record(
        "autodoc-process-signature",
        what=what,
        name=name,
        obj=repr(obj),
        args=args,
        retann=retann,
        domain=getattr(options, "domain", None),
    )
    if name == "bridges.scale":
        return ("(x: float, factor: float = 3.0)", "float")
    if name == "bridges.count":
        return ("(int m)", "")
    return None


def autodoc_bases(app, name, obj, options, bases):
    record("autodoc-process-bases", name=name, bases=list(bases))
    if name == "bridges.Child":
        bases.append("object")
"""

CONNECT_ALL = """

def setup(app):
    app.connect("cython-process-signature", cython_signature)
    app.connect("cython-process-bases", cython_bases)
    app.connect("autodoc-process-signature", autodoc_signature)
    app.connect("autodoc-process-bases", autodoc_bases)
"""

CONNECT_CYTHON_ONLY = """

def setup(app):
    app.connect("cython-process-signature", cython_signature)
    app.connect("cython-process-bases", cython_bases)
"""


def _build(make_sphinx_project, conf_extra: str, **kwargs) -> tuple[Path, str]:
    project = make_sphinx_project(
        cython_files={"bridges.pyx": BRIDGE_PYX},
        pages={"index.rst": PAGE},
        conf_extra=conf_extra,
        **kwargs,
    )
    result = build_sphinx(project)
    assert_sphinx_success(result)
    html = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    return project, html


def _records(project: Path) -> list[dict[str, object]]:
    log = project / "events.jsonl"
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def _of(records, event: str, name: str) -> list[dict[str, object]]:
    return [r for r in records if r["event"] == event and r["name"] == name]


def test_autodoc_signature_receives_autodoc_arguments(make_sphinx_project) -> None:
    project, _ = _build(make_sphinx_project, RECORDER + AUTODOC_HANDLERS + CONNECT_ALL)
    records = _records(project)

    scale = _of(records, "autodoc-process-signature", "bridges.scale")[0]
    assert scale["what"] == "function"
    assert scale["obj"] == "None"
    assert scale["args"] == "(x: float, factor: float=2.0)"
    assert scale["retann"] == "float"
    assert scale["domain"] == "cython"
    count = _of(records, "autodoc-process-signature", "bridges.count")[0]
    assert (count["args"], count["retann"]) == ("(int n)", "")
    data = _of(records, "autodoc-process-signature", "bridges.X")[0]
    assert (data["args"], data["retann"]) == (None, "")


def test_autodoc_signature_result_changes_the_signature(make_sphinx_project) -> None:
    _, html = _build(make_sphinx_project, RECORDER + AUTODOC_HANDLERS + CONNECT_ALL)

    signatures = cython_signatures(html)
    assert "def bridges.scale(x: float, factor: float = 3.0) -> float" in signatures
    assert any(s.startswith("cpdef int bridges.count(int m)") for s in signatures), signatures


def test_cython_signature_runs_first(make_sphinx_project) -> None:
    project, _ = _build(make_sphinx_project, RECORDER + AUTODOC_HANDLERS + CONNECT_ALL)
    records = _records(project)

    order = [
        r["event"]
        for r in records
        if r["name"] == "bridges.scale" and r["event"].endswith("process-signature")
    ]
    assert order == ["cython-process-signature", "autodoc-process-signature"]


def test_autodoc_bases_receives_names_and_edits_them(make_sphinx_project) -> None:
    project, html = _build(make_sphinx_project, RECORDER + AUTODOC_HANDLERS + CONNECT_ALL)
    records = _records(project)

    cython_seen = _of(records, "cython-process-bases", "bridges.Child")[0]["bases"]
    autodoc_seen = _of(records, "autodoc-process-bases", "bridges.Child")[0]["bases"]
    assert autodoc_seen == cython_seen
    assert all(isinstance(base, str) for base in autodoc_seen)
    assert any(base.endswith("Base") for base in autodoc_seen), autodoc_seen
    bases_lines = re.findall(r"<p>Bases: (.*?)</p>", html, re.S)
    assert any("object" in line and "Base" in line for line in bases_lines), bases_lines


def test_bridges_off(make_sphinx_project) -> None:
    project, _ = _build(
        make_sphinx_project,
        RECORDER + AUTODOC_HANDLERS + CONNECT_ALL + "\ncython_autodoc_events = False\n",
    )
    events = {r["event"] for r in _records(project)}

    assert "autodoc-process-signature" not in events
    assert "autodoc-process-bases" not in events


def test_bridges_without_autodoc(make_sphinx_project) -> None:
    _, html = _build(
        make_sphinx_project, RECORDER + CONNECT_CYTHON_ONLY, load_autodoc=False
    )

    assert "def bridges.scale(x: float, factor: float=2.0) -> float" in cython_signatures(
        html
    )
