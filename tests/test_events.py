"""Sphinx builds for the ``cython-*`` events and the ``autodoc-*`` event bridge."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from support import assert_sphinx_success, build_sphinx, cython_signatures

SAMPLE_PYX = (
    '"""Module documentation."""\n'  # 1
    "\n"  # 2
    "def public_doc():\n"  # 3
    '    """Public."""\n'  # 4
    "\n"  # 5
    "def _private_doc():\n"  # 6
    '    """Private but documented."""\n'  # 7
    "\n"  # 8
    "def hide_me():\n"  # 9
    '    """Hidden by the cython handler."""\n'  # 10
    "\n"  # 11
    "def autodoc_hides():\n"  # 12
    '    """Hidden by the autodoc handler."""\n'  # 13
    "\n"  # 14
    "cpdef int sig_target(int x):\n"  # 15
    '    """Signature target."""\n'  # 16
    "    return x\n"  # 17
    "\n"  # 18
    "def _meta_shown():\n"  # 19
    '    """Shown through its metadata.\n'  # 20
    "\n"  # 21
    "    :meta public:\n"  # 22
    '    """\n'  # 23
    "\n"  # 24
    "class Shape:\n"  # 25
    '    """A shape."""\n'  # 26
    "    def area(self):\n"  # 27
    '        """Area."""\n'  # 28
    "\n"  # 29
    "cdef class Box:\n"  # 30
    '    """A box."""\n'  # 31
    "    cdef public int size\n"  # 32
)

RECORDER = """
import json
import pathlib

EVENT_LOG = pathlib.Path(__file__).parent / "events.jsonl"


def record(event, **data):
    with EVENT_LOG.open("a", encoding="utf-8") as log:
        log.write(json.dumps({"event": event, **data}) + "\\n")


def cython_docstring(app, what, name, obj, options, lines):
    record(
        "cython-process-docstring",
        what=what,
        name=name,
        obj=repr(obj),
        domain=getattr(options, "domain", None),
    )
    lines.extend(["", "Added by the cython handler."])


def autodoc_docstring(app, what, name, obj, options, lines):
    if getattr(options, "domain", None) != "cython":
        return
    record(
        "autodoc-process-docstring",
        name=name,
        saw_cython="Added by the cython handler." in lines,
    )
    lines.extend(["", "Added by the autodoc handler."])


def cython_skip(app, what, name, obj, skip, options):
    record("cython-skip-member", what=what, name=name, skip=skip, obj=repr(obj))
    if name in ("_private_doc", "size"):
        return False
    if name == "hide_me":
        return True
    return None


def autodoc_skip(app, what, name, obj, skip, options):
    if getattr(options, "domain", None) != "cython":
        return None
    record("autodoc-skip-member", name=name)
    return True if name == "autodoc_hides" else None


def cython_signature(app, what, name, obj, options, signature):
    record("cython-process-signature", what=what, name=name, signature=signature)
    if name.endswith(".sig_target"):
        return signature.replace("int x", "int changed")
    return None
"""

CONNECT_ALL = """

def setup(app):
    app.connect("cython-process-docstring", cython_docstring)
    app.connect("autodoc-process-docstring", autodoc_docstring)
    app.connect("cython-skip-member", cython_skip)
    app.connect("autodoc-skip-member", autodoc_skip)
    app.connect("cython-process-signature", cython_signature)
"""

CONNECT_CYTHON_ONLY = """

def setup(app):
    app.connect("cython-process-docstring", cython_docstring)
    app.connect("cython-skip-member", cython_skip)
    app.connect("cython-process-signature", cython_signature)
"""

MODULE_PAGE = "API\n===\n\n.. autocython:: sample\n   :members:\n"


def _build(make_sphinx_project, *, conf_extra: str, page: str = MODULE_PAGE, **kwargs):
    project = make_sphinx_project(
        cython_files={"sample.pyx": SAMPLE_PYX},
        pages={"index.rst": page},
        conf_extra=conf_extra,
        **kwargs,
    )
    result = build_sphinx(project, warning_is_error=False)
    return project, result


def _events(project: Path, event: str) -> list[dict[str, object]]:
    log = project / "events.jsonl"
    if not log.exists():
        return []
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    return [record for record in records if record["event"] == event]


def _html(project: Path) -> str:
    return (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")


def _signature_names(project: Path) -> set[str]:
    return {
        re.sub(r"\(.*", "", signature).split()[-1]
        for signature in cython_signatures(_html(project))
    }


def test_cython_events_receive_autodoc_style_arguments(make_sphinx_project) -> None:
    project, result = _build(make_sphinx_project, conf_extra=RECORDER + CONNECT_ALL)
    assert_sphinx_success(result)

    docstrings = {
        record["name"]: record for record in _events(project, "cython-process-docstring")
    }
    assert {name: record["what"] for name, record in docstrings.items()} == {
        "sample": "module",
        "sample.public_doc": "function",
        "sample._private_doc": "function",
        "sample.sig_target": "function",
        "sample._meta_shown": "function",
        "sample.Shape": "class",
        "sample.Shape.area": "method",
        "sample.Box": "class",
        "sample.Box.size": "attribute",
    }
    assert {record["obj"] for record in docstrings.values()} == {"None"}
    assert {record["domain"] for record in docstrings.values()} == {"cython"}

    skips = {
        record["name"]: record for record in _events(project, "cython-skip-member")
    }
    assert skips["public_doc"]["what"] == "module"
    assert skips["area"]["what"] == "class"
    assert skips["_private_doc"]["skip"] is True
    assert skips["public_doc"]["skip"] is False
    assert {record["obj"] for record in skips.values()} == {"None"}
    assert "sample" not in skips


def test_skip_member_handlers_decide_in_order(make_sphinx_project) -> None:
    project, result = _build(make_sphinx_project, conf_extra=RECORDER + CONNECT_ALL)
    assert_sphinx_success(result)

    names = _signature_names(project)
    assert {"sample._private_doc", "sample.Box.size", "sample.public_doc"} <= names
    assert not {"sample.hide_me", "sample.autodoc_hides"} & names
    autodoc_names = {record["name"] for record in _events(project, "autodoc-skip-member")}
    assert "autodoc_hides" in autodoc_names
    # autodoc-skip-member runs only when the cython handlers had no opinion.
    assert not {"_private_doc", "hide_me", "size"} & autodoc_names


def test_docstring_handlers_run_cython_first_then_autodoc(make_sphinx_project) -> None:
    project, result = _build(make_sphinx_project, conf_extra=RECORDER + CONNECT_ALL)
    assert_sphinx_success(result)

    page = _html(project)
    assert "Added by the cython handler." in page
    assert "Added by the autodoc handler." in page
    autodoc_records = _events(project, "autodoc-process-docstring")
    assert autodoc_records
    assert all(record["saw_cython"] for record in autodoc_records)


def test_signature_handler_rewrites_the_rendered_signature(make_sphinx_project) -> None:
    project, result = _build(make_sphinx_project, conf_extra=RECORDER + CONNECT_ALL)
    assert_sphinx_success(result)

    signatures = cython_signatures(_html(project))
    assert any("sample.sig_target(int changed)" in item for item in signatures)
    received = {
        record["name"]: record["signature"]
        for record in _events(project, "cython-process-signature")
    }
    assert "sample.sig_target(int x)" in received["sample.sig_target"]


def test_disabling_the_bridge_stops_the_autodoc_events(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        conf_extra=RECORDER + CONNECT_ALL + "\ncython_autodoc_events = False\n",
    )
    assert_sphinx_success(result)

    assert _events(project, "autodoc-process-docstring") == []
    assert _events(project, "autodoc-skip-member") == []
    assert "sample.autodoc_hides" in _signature_names(project)
    assert "Added by the autodoc handler." not in _html(project)
    assert "Added by the cython handler." in _html(project)


def test_build_without_autodoc_still_emits_the_cython_events(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        conf_extra=RECORDER + CONNECT_CYTHON_ONLY,
        load_autodoc=False,
    )
    assert_sphinx_success(result)

    assert _events(project, "cython-process-docstring")
    assert "sample.hide_me" not in _signature_names(project)


def test_a_failing_handler_fails_the_build(make_sphinx_project) -> None:
    failing = (
        "\n\ndef broken(app, what, name, obj, options, lines):\n"
        "    raise RuntimeError('handler failure')\n\n\n"
        "def setup(app):\n"
        "    app.connect('cython-process-docstring', broken)\n"
    )
    _, result = _build(make_sphinx_project, conf_extra=failing)

    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "threw an exception" in output
    assert "cython-process-docstring" in output


def test_changed_line_count_maps_warnings_to_the_docstring_start(
    make_sphinx_project,
) -> None:
    source = (
        "def bad():\n"  # 1
        '    """Bad.\n'  # 2
        "\n"  # 3
        "    *unclosed emphasis\n"  # 4
        '    """\n'  # 5
    )
    grow = (
        "\n\ndef grow(app, what, name, obj, options, lines):\n"
        "    lines[:0] = ['Inserted.', '']\n\n\n"
        "def setup(app):\n"
        "    app.connect('cython-process-docstring', grow)\n"
    )
    project = make_sphinx_project(
        cython_files={"bad.pyx": source},
        pages={"index.rst": "API\n===\n\n.. autocython:: bad\n   :members:\n"},
        conf_extra=grow,
    )
    result = build_sphinx(project, warning_is_error=False)
    warnings = [
        line
        for line in (result.stdout + result.stderr).splitlines()
        if "WARNING: Inline emphasis start-string" in line
    ]

    assert result.returncode == 0
    assert warnings
    assert all("bad.pyx:2: WARNING" in line for line in warnings), warnings


def test_meta_fields_are_not_rendered(make_sphinx_project) -> None:
    project, result = _build(make_sphinx_project, conf_extra="")
    assert_sphinx_success(result)

    page = _html(project)
    assert "sample._meta_shown" in _signature_names(project)
    assert "Shown through its metadata." in page
    assert ":meta" not in page
    assert not re.search(r"meta\s+public", page, re.IGNORECASE)


def test_skip_member_is_not_emitted_for_an_explicit_target(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        conf_extra=RECORDER + CONNECT_ALL,
        page="API\n===\n\n.. cython:autofunction:: sample.hide_me\n",
    )
    assert_sphinx_success(result)

    assert _signature_names(project) == {"sample.hide_me"}
    assert _events(project, "cython-skip-member") == []
    assert [record["name"] for record in _events(project, "cython-process-docstring")] == [
        "sample.hide_me"
    ]


GOOGLE_PYX = (
    "def scale(value):\n"
    '    """Scale a value.\n'
    "\n"
    "    Args:\n"
    "        value: The value to scale.\n"
    "\n"
    "    Returns:\n"
    "        The scaled value.\n"
    '    """\n'
    "\n"
    "def _undocumented_private():\n"
    "    pass\n"
)


def _napoleon_build(make_sphinx_project, conf_extra: str = ""):
    project = make_sphinx_project(
        cython_files={"google.pyx": GOOGLE_PYX},
        pages={"index.rst": "API\n===\n\n.. autocython:: google\n   :members:\n"},
        extensions=["sphinx.ext.napoleon"],
        conf_extra=conf_extra,
    )
    result = build_sphinx(project, warning_is_error=False)
    assert_sphinx_success(result)
    return project


def test_napoleon_converts_google_style_cython_docstrings(make_sphinx_project) -> None:
    project = _napoleon_build(make_sphinx_project)

    page = _html(project)
    assert "Args:" not in page
    assert 'class="field-list' in page
    assert "The value to scale." in page
    assert "google._undocumented_private" not in _signature_names(project)


def test_napoleon_include_private_with_doc_follows_none_docstring(
    make_sphinx_project,
) -> None:
    # obj is None, so napoleon reads None.__doc__ to decide whether the member is
    # documented (Requirements Reconciliation item 7 of plan 0003). Python 3.13 gave
    # NoneType a docstring; before that None.__doc__ is None and the member stays hidden.
    project = _napoleon_build(
        make_sphinx_project, "napoleon_include_private_with_doc = True\n"
    )

    shown = "google._undocumented_private" in _signature_names(project)
    assert shown is (sys.version_info >= (3, 13))
