"""Sphinx builds: type hints in signatures and descriptions."""

from __future__ import annotations

import html
import json
import re
import zlib
from pathlib import Path

from support import assert_sphinx_success, build_sphinx, cython_signatures

HINTS_PXD = (
    "cpdef double scale(double value, double factor)\n"
    "cdef class Circle:\n"
    "    cdef public double radius\n"
    "cdef int counter\n"
)
HINTS_PYX = '''\
cpdef double scale(double value, double factor):
    """Scale a value.

    :param value: The value.
    """
    return value * factor

cdef class Circle:
    """A circle."""
    def __init__(self, double radius=1.0):
        self.radius = radius

def greet(name: str, *args: int, **kw: str) -> str:
    """Greet someone.

    :returns: The greeting.
    """
    return name

def nothing(x: int) -> None:
    """Do nothing."""

def documented_type(x: int) -> int:
    """Keep my type.

    :type x: MyInt
    """
    return x

def from_docstring(x: int) -> int:
    """from_docstring(x: float) -> float

    A docstring signature.
    """
    return x

def grouped(value):
    """Group my fields.

    :param value: The value.
    :type value: double
    :returns: Twice.
    :rtype: double
    """
    return value

def napo(x: int) -> int:
    """Napoleon style.

    Args:
        x: The x.
    """
    return x
'''
PAGE = "API\n===\n\n.. autocython:: hints\n   :members:\n   :undoc-members:\n"

RECORD_SIGNATURES = """
import json as _json
import pathlib as _pathlib

_SIGNATURES = _pathlib.Path(__file__).parent / "signatures.jsonl"


def _record_signature(app, what, name, obj, options, signature):
    with _SIGNATURES.open("a", encoding="utf-8") as stream:
        stream.write(_json.dumps([name, signature]) + "\\n")


def setup(app):
    app.connect("cython-process-signature", _record_signature)
"""


def _build(
    make_sphinx_project,
    conf_extra: str = "",
    *,
    workers: int = 1,
    warning_is_error: bool = True,
    extensions: tuple[str, ...] = (),
):
    project = make_sphinx_project(
        cython_files={"hints.pxd": HINTS_PXD, "hints.pyx": HINTS_PYX},
        pages={"index.rst": PAGE},
        conf_extra=conf_extra,
        extensions=extensions,
    )
    result = build_sphinx(project, workers=workers, warning_is_error=warning_is_error)
    if warning_is_error:
        assert_sphinx_success(result)
    page = (project / "_build" / f"html-{workers}" / "index.html").read_text(
        encoding="utf-8"
    )
    return project, result, page


def _text(markup: str) -> str:
    """Remove tags without inserting spaces, then collapse whitespace."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", markup)))


def _sections(page: str) -> dict[str, str]:
    """Map each object name (``hints.scale``) to the text of its signature and body.

    A class section ends where its first nested member starts.
    """
    chunks = re.split(r'(?=<dt class="sig sig-object cython")', page)
    sections: dict[str, str] = {}
    for chunk in chunks[1:]:
        signature = cython_signatures(chunk)[0]
        match = re.search(r"hints\.[\w.]+", signature)
        if match:
            sections.setdefault(match.group(0), _text(chunk))
    return sections


def _return_type(text: str, spelling: str) -> bool:
    return re.search(rf"Return type:\s*{re.escape(spelling)}", text) is not None


def _starts(signatures: list[str], prefix: str) -> bool:
    return any(signature.startswith(prefix) for signature in signatures)


def _inventory_uris(path: Path) -> dict[str, str]:
    """Map object names to URIs from a Sphinx version 2 objects.inv."""
    raw = path.read_bytes().split(b"\n", 4)
    uris: dict[str, str] = {}
    for line in zlib.decompress(raw[4]).decode("utf-8").splitlines():
        name, _role, _priority, uri, *_ = line.split(" ", 4)
        uris[name] = uri
    return uris


def test_param_fields_are_grouped(make_sphinx_project) -> None:
    _, _, page = _build(make_sphinx_project)
    text = _sections(page)["hints.grouped"]

    assert "Parameters:" in text
    assert "value (double) – The value." in text
    assert "Returns:" in text
    assert _return_type(text, "double")
    assert "Param value" not in text
    assert "Type value" not in text


def test_signature_mode_is_unchanged(make_sphinx_project) -> None:
    _, _, page = _build(make_sphinx_project)
    signatures = cython_signatures(page)

    assert _starts(signatures, "cpdef double hints.scale(double value, double factor)")
    assert "def hints.greet(name: str, *args: int, **kw: str) -> str" in signatures
    assert not _return_type(_sections(page)["hints.scale"], "")


def test_description_mode_moves_types_into_fields(make_sphinx_project) -> None:
    _, _, page = _build(make_sphinx_project, 'cython_typehints = "description"\n')
    signatures = cython_signatures(page)
    sections = _sections(page)

    assert _starts(signatures, "cpdef hints.scale(value, factor)")
    assert "def hints.greet(name, *args, **kw)" in signatures
    assert "cdef class hints.Circle(radius=1.0)" in signatures
    assert "cdef int hints.counter" in signatures
    scale = sections["hints.scale"]
    assert "value (double)" in scale
    assert "factor (double)" in scale
    assert _return_type(scale, "double")
    greet = sections["hints.greet"]
    for field in ("name (str)", "args (int)", "kw (str)"):
        assert field in greet
    assert _return_type(greet, "str")
    assert _return_type(sections["hints.nothing"], "None")
    circle = sections["hints.Circle"]
    assert "radius (double)" in circle
    assert not _return_type(circle, "")


def test_description_keeps_existing_type_fields(make_sphinx_project) -> None:
    _, _, page = _build(make_sphinx_project, 'cython_typehints = "description"\n')
    text = _sections(page)["hints.documented_type"]

    assert "x (MyInt)" in text
    assert "x (int)" not in text


def test_docstring_signatures_are_not_stripped(make_sphinx_project) -> None:
    _, _, page = _build(make_sphinx_project, 'cython_typehints = "description"\n')

    assert "def hints.from_docstring(x: float) -> float" in cython_signatures(page)
    assert "x (int)" in _sections(page)["hints.from_docstring"]


def test_none_mode_strips_everything(make_sphinx_project) -> None:
    _, _, page = _build(make_sphinx_project, 'cython_typehints = "none"\n')
    signatures = cython_signatures(page)
    # ``grouped`` writes its own ``:type:`` and ``:rtype:`` fields.
    text = " ".join(
        section for name, section in _sections(page).items() if name != "hints.grouped"
    )

    assert _starts(signatures, "cpdef hints.scale(value, factor)")
    assert "cdef hints.counter" in signatures
    assert "hints.Circle.radius" in signatures
    assert not _return_type(text, "")
    assert "(double)" not in text


def test_both_mode_keeps_signatures_and_adds_fields(make_sphinx_project) -> None:
    _, _, page = _build(make_sphinx_project, 'cython_typehints = "both"\n')

    assert _starts(
        cython_signatures(page), "cpdef double hints.scale(double value, double factor)"
    )
    assert "value (double)" in _sections(page)["hints.scale"]


def test_documented_target(make_sphinx_project) -> None:
    _, _, page = _build(
        make_sphinx_project,
        'cython_typehints = "description"\n'
        'cython_typehints_description_target = "documented"\n',
    )
    sections = _sections(page)
    scale = sections["hints.scale"]

    assert "value (double)" in scale
    assert "factor" not in scale.split("Scale a value.", 1)[1]
    assert not _return_type(scale, "double")
    assert _return_type(sections["hints.greet"], "str")


def test_documented_params_target(make_sphinx_project) -> None:
    _, _, page = _build(
        make_sphinx_project,
        'cython_typehints = "description"\n'
        'cython_typehints_description_target = "documented_params"\n',
    )
    sections = _sections(page)
    scale = sections["hints.scale"]

    assert "value (double)" in scale
    assert "factor" not in scale.split("Scale a value.", 1)[1]
    assert _return_type(scale, "double")
    assert not _return_type(sections["hints.nothing"], "None")


def test_autodoc_typehints_is_the_fallback(make_sphinx_project, tmp_path) -> None:
    _, _, page = _build(make_sphinx_project, 'autodoc_typehints = "description"\n')

    assert _starts(cython_signatures(page), "cpdef hints.scale(value, factor)")
    assert "value (double)" in _sections(page)["hints.scale"]


def test_autodoc_typehints_fallback_can_be_disabled(make_sphinx_project) -> None:
    _, _, page = _build(
        make_sphinx_project,
        'autodoc_typehints = "description"\ncython_inherit_autodoc_defaults = False\n',
    )

    assert _starts(
        cython_signatures(page), "cpdef double hints.scale(double value, double factor)"
    )


def test_invalid_typehints_value_warns(make_sphinx_project) -> None:
    _, result, page = _build(
        make_sphinx_project, 'cython_typehints = "fields"\n', warning_is_error=False
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0
    assert re.search(r"conf\.py:\d+: WARNING: .*cython_typehints", output)
    assert _starts(
        cython_signatures(page), "cpdef double hints.scale(double value, double factor)"
    )


def test_anchors_do_not_change(make_sphinx_project) -> None:
    project, _, _ = _build(make_sphinx_project)
    typed = _inventory_uris(project / "_build" / "html-1" / "objects.inv")
    (project / "conf.py").write_text(
        (project / "conf.py").read_text(encoding="utf-8")
        + 'cython_typehints = "description"\n',
        encoding="utf-8",
    )
    result = build_sphinx(project, output_name="html-description")
    assert_sphinx_success(result)
    described = _inventory_uris(project / "_build" / "html-description" / "objects.inv")

    assert {name: uri for name, uri in typed.items() if name.startswith("hints")} == {
        name: uri for name, uri in described.items() if name.startswith("hints")
    }
    assert "hints.scale" in typed


def test_napoleon_parameters_get_types(make_sphinx_project) -> None:
    _, _, page = _build(
        make_sphinx_project,
        'cython_typehints = "description"\n'
        'cython_typehints_description_target = "documented"\n',
        extensions=("sphinx.ext.napoleon",),
    )

    assert "x (int)" in _sections(page)["hints.napo"]


def test_process_signature_sees_the_displayed_signature(make_sphinx_project) -> None:
    project, _, _ = _build(
        make_sphinx_project, 'cython_typehints = "description"\n' + RECORD_SIGNATURES
    )
    records = [
        json.loads(line)
        for line in (project / "signatures.jsonl").read_text(encoding="utf-8").splitlines()
    ]

    scale = [signature for name, signature in records if name == "hints.scale"]
    assert scale
    assert all(signature.startswith("cpdef hints.scale(value, factor)") for signature in scale)


def test_parallel_build_merges_hints(make_sphinx_project) -> None:
    _, _, page = _build(
        make_sphinx_project, 'cython_typehints = "description"\n', workers=2
    )

    assert "value (double)" in _sections(page)["hints.scale"]
