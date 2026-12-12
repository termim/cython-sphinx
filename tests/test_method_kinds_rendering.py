"""Sphinx builds showing method kinds and final markers on Cython signatures."""

from __future__ import annotations

import json
import re
from pathlib import Path

from support import assert_sphinx_success, build_sphinx, cython_signatures

KINDS_PYX = (
    '"""Method kinds."""\n'
    "import abc\n"
    "import typing\n"
    "cimport cython\n"
    "\n"
    "\n"
    "class P(abc.ABC):\n"
    '    """P."""\n'
    "\n"
    "    @staticmethod\n"
    "    def s(x):\n"
    '        """S."""\n'
    "\n"
    "    @classmethod\n"
    "    def c(cls, y):\n"
    '        """C."""\n'
    "\n"
    "    @abc.abstractmethod\n"
    "    def a(self):\n"
    '        """A."""\n'
    "\n"
    "    @typing.final\n"
    "    def f(self):\n"
    '        """F."""\n'
    "\n"
    "    @classmethod\n"
    "    @abc.abstractmethod\n"
    "    def ca(cls):\n"
    '        """CA."""\n'
    "\n"
    "    async def co(self):\n"
    '        """CO."""\n'
    "\n"
    "    @property\n"
    "    @abc.abstractmethod\n"
    "    def x(self):\n"
    '        """X."""\n'
    "\n"
    "\n"
    "@typing.final\n"
    "class Q:\n"
    '    """Q."""\n'
    "\n"
    "\n"
    "cdef class E:\n"
    '    """E."""\n'
    "\n"
    "    @staticmethod\n"
    "    def es(int v):\n"
    '        """ES."""\n'
    "\n"
    "    @cython.final\n"
    "    cdef int fin(self):\n"
    '        """FIN."""\n'
    "        return 1\n"
    "\n"
    "\n"
    "@cython.final\n"
    "cdef class G:\n"
    '    """G."""\n'
    "\n"
    "    cpdef int m(self):\n"
    '        """M."""\n'
    "        return 1\n"
)

MODULE_PAGE = (
    "API\n===\n\n.. autocython:: kinds\n   :members:\n   :undoc-members:\n"
    "   :member-order: bysource\n"
)


def _build(
    make_sphinx_project,
    page: str,
    *,
    conf_extra: str = "",
    warning_is_error: bool = True,
    signature_style: str | None = None,
) -> tuple[Path, str, str]:
    """Build one page; return the project, the page HTML, and the build output."""
    project = make_sphinx_project(
        cython_files={"kinds.pyx": KINDS_PYX},
        pages={"index.rst": page},
        conf_extra=conf_extra,
        cython_signature_style=signature_style,
    )
    result = build_sphinx(project, warning_is_error=warning_is_error)
    if warning_is_error:
        assert_sphinx_success(result)
    page_html = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    return project, page_html, result.stdout + result.stderr


def _starting_with(signatures: list[str], prefix: str) -> list[str]:
    return [signature for signature in signatures if signature.startswith(prefix)]


def test_autocython_shows_method_kinds(make_sphinx_project) -> None:
    _, page_html, _ = _build(make_sphinx_project, MODULE_PAGE)

    signatures = cython_signatures(page_html)
    for expected in (
        "static def kinds.P.s(x)",
        # Methods leave out ``self`` and ``cls``; static methods keep their parameters.
        "classmethod def kinds.P.c(y)",
        "abstractmethod def kinds.P.a()",
        "final def kinds.P.f()",
        "abstractmethod classmethod def kinds.P.ca()",
        "async def kinds.P.co()",
        "cpdef int kinds.G.m()",
        "abstract property kinds.P.x",
        "static def kinds.E.es(int v)",
    ):
        assert expected in signatures, (expected, signatures)
    for prefix in (
        "final class kinds.Q",
        "final cdef class kinds.G",
        "final cdef int kinds.E.fin(",
        "cpdef int kinds.G.m(",
        "cdef class kinds.E",
    ):
        assert len(_starting_with(signatures, prefix)) == 1, (prefix, signatures)


def test_single_object_directives_show_markers(make_sphinx_project) -> None:
    page = (
        "API\n===\n\n.. cython:automethod:: kinds.P.ca\n\n"
        ".. cython:autoproperty:: kinds.P.x\n\n"
        ".. cython:autoclass:: kinds.G\n   :members:\n"
    )

    _, page_html, _ = _build(make_sphinx_project, page)

    signatures = cython_signatures(page_html)
    assert "abstractmethod classmethod def kinds.P.ca()" in signatures
    assert "abstract property kinds.P.x" in signatures
    assert len(_starting_with(signatures, "final cdef class kinds.G")) == 1, signatures
    assert len(_starting_with(signatures, "cpdef int kinds.G.m(")) == 1, signatures


def test_short_signature_style_keeps_markers(make_sphinx_project) -> None:
    _, page_html, _ = _build(
        make_sphinx_project,
        "API\n===\n\n.. cython:automethod:: kinds.P.s\n",
        signature_style="short",
    )

    assert cython_signatures(page_html) == ["static def P.s(x)"]


HAND_WRITTEN_PAGE = (
    "API\n===\n\n"
    ".. cython:function:: def mod.K.m(self)\n"
    "{options}"
    "\n"
    ".. cython:class:: class mod.K\n"
    "   :final:\n"
    "\n"
    ".. cython:property:: property mod.K.p\n"
    "   :abstractmethod:\n"
)


def test_hand_written_marker_options(make_sphinx_project) -> None:
    page = HAND_WRITTEN_PAGE.format(options="   :staticmethod:\n   :final:\n")

    _, page_html, _ = _build(make_sphinx_project, page)

    assert cython_signatures(page_html) == [
        "final static def mod.K.m(self)",
        "final class mod.K",
        "abstract property mod.K.p",
    ]


def test_inapplicable_marker_option_warns(make_sphinx_project) -> None:
    _, page_html, output = _build(
        make_sphinx_project,
        "API\n===\n\n.. cython:data:: cdef int mod.x\n   :final:\n",
        warning_is_error=False,
    )

    assert (
        "The :final: option does not apply to a Cython data object; it is ignored."
        in output
    )
    assert cython_signatures(page_html) == ["cdef int mod.x"]


SIGNATURE_RECORDER = """
import json
import pathlib

EVENT_LOG = pathlib.Path(__file__).parent / "events.jsonl"


def record_signature(app, what, name, obj, options, signature):
    with EVENT_LOG.open("a", encoding="utf-8") as log:
        log.write(json.dumps({"name": name, "signature": signature}) + "\\n")


def setup(app):
    app.connect("cython-process-signature", record_signature)
"""


def test_signature_events_see_no_markers(make_sphinx_project) -> None:
    project, _, _ = _build(make_sphinx_project, MODULE_PAGE, conf_extra=SIGNATURE_RECORDER)

    log = project / "events.jsonl"
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    signatures = {record["name"]: record["signature"] for record in records}
    assert signatures["kinds.P.s"] == "def kinds.P.s(x)"


def test_anchors_do_not_change_with_markers(make_sphinx_project) -> None:
    anchors = []
    for options in ("   :staticmethod:\n", ""):
        _, page_html, _ = _build(
            make_sphinx_project, HAND_WRITTEN_PAGE.format(options=options)
        )
        anchors.append(re.findall(r'id="(cython-function-[0-9a-f]+)"', page_html))

    assert anchors[0] == anchors[1]
    assert anchors[0]
