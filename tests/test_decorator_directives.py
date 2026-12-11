"""The cython decorator object type, cython:decorator and cython:autodecorator."""

from __future__ import annotations

import json
from pathlib import Path

from support import (
    assert_sphinx_success,
    build_sphinx,
    cython_reference_types,
    cython_signatures,
    read_inventory,
)

from cython_sphinx_plugin.services.cython_documentation_service import (
    document_cython_object,
)
from cython_sphinx_plugin.services.source_resolver import resolve_search_paths

DECO_PYX = (
    '"""Decorators."""\n'
    "\n"
    "\n"
    "def register(func):\n"
    '    """Register a function."""\n'
    "    return func\n"
    "\n"
    "\n"
    "def retry(times, delay=0.5):\n"
    '    """Retry a function."""\n'
    "    def wrap(func):\n"
    "        return func\n"
    "    return wrap\n"
    "\n"
    "\n"
    "cpdef object tagged(object func):\n"
    '    """Tag a function."""\n'
    "    return func\n"
    "\n"
    "\n"
    "cdef object hidden(object func):\n"
    "    return func\n"
    "\n"
    "\n"
    "class K:\n"
    '    """K."""\n'
    "\n"
    "    def method(self, func):\n"
    '        """A method."""\n'
)


# --- Service ------------------------------------------------------------------


def _document(tmp_path: Path, target: str):
    (tmp_path / "deco.pyx").write_text(DECO_PYX, encoding="utf-8")
    search_paths = resolve_search_paths(
        [str(tmp_path)], [], project_root=tmp_path, default_source_dir=tmp_path
    )
    return document_cython_object(target, search_paths, object_kind="decorator")


def _mismatch_messages(result) -> list[str]:
    return [issue.message for issue in result.issues if issue.code == "object-kind-mismatch"]


def test_decorator_kind_accepts_def_and_cpdef_functions(tmp_path: Path) -> None:
    for target in ("deco.register", "deco.tagged"):
        result = _document(tmp_path, target)

        assert not _mismatch_messages(result), result.issues
        targets = [entry for entry in result.entries if entry.is_target]
        assert [entry.declaration.qualified_name for entry in targets] == [target]


def test_decorator_kind_rejects_cdef_functions_and_methods(tmp_path: Path) -> None:
    hidden = _mismatch_messages(_document(tmp_path, "deco.hidden"))
    method = _mismatch_messages(_document(tmp_path, "deco.K.method"))

    assert any("is not a decorator (found: cdef function)" in text for text in hidden), hidden
    assert any("is not a decorator (found: method)" in text for text in method), method


# --- Sphinx builds ----------------------------------------------------------------


def _build(
    make_sphinx_project,
    body: str,
    *,
    warning_is_error: bool = True,
    conf_extra: str = "",
    signature_style: str | None = None,
):
    project = make_sphinx_project(
        cython_files={"deco.pyx": DECO_PYX},
        pages={"index.rst": f"API\n===\n\n{body}"},
        conf_extra=conf_extra,
        cython_signature_style=signature_style,
    )
    result = build_sphinx(project, warning_is_error=warning_is_error)
    if warning_is_error:
        assert_sphinx_success(result)
    page_html = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    return project, page_html, result


def _inventory(project: Path) -> dict[str, str]:
    return read_inventory(project / "_build" / "html-1" / "objects.inv")


def _warnings(result) -> list[str]:
    return [
        line for line in (result.stdout + result.stderr).splitlines() if "WARNING" in line
    ]


def test_autodecorator_renders_a_one_parameter_decorator(make_sphinx_project) -> None:
    project, page_html, _ = _build(
        make_sphinx_project, ".. cython:autodecorator:: deco.register\n"
    )

    assert cython_signatures(page_html) == ["@deco.register"]
    assert _inventory(project)["deco.register"] == "cython:decorator"
    assert "Register a function." in page_html


def test_autodecorator_keeps_the_parameters_of_a_decorator_factory(
    make_sphinx_project,
) -> None:
    _, page_html, _ = _build(make_sphinx_project, ".. cython:autodecorator:: deco.retry\n")

    assert cython_signatures(page_html) == ["@deco.retry(times, delay=0.5)"]


def test_autodecorator_accepts_cpdef(make_sphinx_project) -> None:
    _, page_html, _ = _build(make_sphinx_project, ".. cython:autodecorator:: deco.tagged\n")

    assert cython_signatures(page_html) == ["@deco.tagged"]


def test_autodecorator_rejects_cdef_functions(make_sphinx_project) -> None:
    _, page_html, result = _build(
        make_sphinx_project,
        ".. cython:autodecorator:: deco.hidden\n",
        warning_is_error=False,
    )

    warnings = _warnings(result)
    assert any("is not a decorator (found: cdef function)" in line for line in warnings)
    assert cython_signatures(page_html) == []


def test_hand_written_decorator_directive(make_sphinx_project) -> None:
    project, page_html, _ = _build(
        make_sphinx_project,
        ".. cython:decorator:: mod.wrapped\n\n"
        ".. cython:decorator:: mod.factory(name)\n\n"
        ".. cython:decorator:: @mod.at\n",
    )

    assert cython_signatures(page_html) == ["@mod.wrapped", "@mod.factory(name)", "@mod.at"]
    inventory = _inventory(project)
    for name in ("mod.wrapped", "mod.factory", "mod.at"):
        assert inventory[name] == "cython:decorator", name


def test_deco_and_obj_roles_resolve(make_sphinx_project) -> None:
    _, page_html, _ = _build(
        make_sphinx_project,
        ".. cython:autodecorator:: deco.register\n\n"
        "See :cython:deco:`deco.register` and :cython:obj:`deco.register`.\n",
    )

    assert "decorator" in cython_reference_types(page_html)


def test_autocython_lists_decorators_as_functions(make_sphinx_project) -> None:
    _, page_html, _ = _build(make_sphinx_project, ".. autocython:: deco\n   :members:\n")

    signatures = cython_signatures(page_html)
    assert "def deco.register(func)" in signatures
    assert not any(signature.startswith("@") for signature in signatures), signatures


def test_short_style_decorator(make_sphinx_project) -> None:
    _, page_html, _ = _build(
        make_sphinx_project,
        ".. cython:autodecorator:: deco.register\n",
        signature_style="short",
    )

    assert cython_signatures(page_html) == ["@register"]


EVENT_RECORDER = """
import json
import pathlib

EVENT_LOG = pathlib.Path(__file__).parent / "events.jsonl"


def record(event, **data):
    with EVENT_LOG.open("a", encoding="utf-8") as log:
        log.write(json.dumps({"event": event, **data}) + "\\n")


def on_signature(app, what, name, obj, options, signature):
    record("cython-process-signature", what=what, name=name, signature=signature)


def on_docstring(app, what, name, obj, options, lines):
    record("cython-process-docstring", what=what, name=name)


def setup(app):
    app.connect("cython-process-signature", on_signature)
    app.connect("cython-process-docstring", on_docstring)
"""


def test_autodecorator_events(make_sphinx_project) -> None:
    project, _, _ = _build(
        make_sphinx_project,
        ".. cython:autodecorator:: deco.retry\n",
        conf_extra=EVENT_RECORDER,
    )

    log = project / "events.jsonl"
    records = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    signature = next(r for r in records if r["event"] == "cython-process-signature")
    docstring = next(r for r in records if r["event"] == "cython-process-docstring")
    assert signature["what"] == "decorator"
    assert signature["signature"] == "def deco.retry(times, delay=0.5)"
    assert docstring["what"] == "decorator"
