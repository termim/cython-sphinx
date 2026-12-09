"""Sphinx builds: ``annotation``, ``no-value``, ``ignore-module-all``, ``imported-members``."""

from __future__ import annotations

import json

import pytest

from support import assert_sphinx_success, build_sphinx, cython_signatures, read_inventory

OPTS_PXD = """\
#: The ratio.
cdef public double ratio

#: A point.
cdef struct Pt:
    #: X.
    double x

#: Colours.
cdef enum Colour:
    #: Red.
    RED = 1
    #: Green.
    GREEN = 2

#: Flags.
cdef enum Flag:
    #: Secret.
    #:
    #: :meta hide-value:
    SECRET = 7
"""
OPTS_PYX = '''\
"""Options module."""
from geo cimport Shape

__all__ = ["shown", "Shape"]


def shown():
    """Shown."""


def hidden():
    """Hidden."""
'''
GEO_PXD = "cdef class Shape:\n    cpdef double area(self)\n"
GEO_PYX = '''\
cdef class Shape:
    """A shape."""

    cpdef double area(self):
        """The area."""
        return 0.0

    @property
    def size(self):
        """The size."""
        return 1
'''
SOURCES = {
    "opts.pxd": OPTS_PXD,
    "opts.pyx": OPTS_PYX,
    "geo.pxd": GEO_PXD,
    "geo.pyx": GEO_PYX,
}

RECORD_OPTIONS = """
import json as _json
import pathlib as _pathlib

_RECORDS = _pathlib.Path(__file__).parent / "options.jsonl"


def _write(record):
    with _RECORDS.open("a", encoding="utf-8") as stream:
        stream.write(_json.dumps(record) + "\\n")


def _skip(app, what, name, obj, skip, options):
    _write(
        ["skip", name, options.imported_members, options.ignore_module_all,
         options.no_value]
    )
    return False if name == "hidden" else None


def _signature(app, what, name, obj, options, signature):
    _write(["signature", name, options.annotation])
    return None


def setup(app):
    app.connect("cython-skip-member", _skip)
    app.connect("cython-process-signature", _signature)
"""


def _build(
    make_sphinx_project,
    body: str,
    *,
    conf_extra: str = "",
    warning_is_error: bool = True,
    extra_files: dict[str, str] | None = None,
):
    project = make_sphinx_project(
        cython_files={**SOURCES, **(extra_files or {})},
        pages={"index.rst": f"API\n===\n\n{body}"},
        conf_extra=conf_extra,
    )
    result = build_sphinx(project, warning_is_error=warning_is_error)
    if warning_is_error:
        assert_sphinx_success(result)
    page_path = project / "_build" / "html-1" / "index.html"
    page = page_path.read_text(encoding="utf-8") if page_path.exists() else ""
    return project, result, page


def _names(signatures: list[str]) -> set[str]:
    """Return the qualified names (``opts.shown``) that appear in the signatures."""
    names: set[str] = set()
    for signature in signatures:
        for word in signature.replace("(", " ").split():
            if word.startswith(("opts.", "geo.")):
                names.add(word)
    return names


def _records(project) -> list[list[object]]:
    path = project / "options.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


MODULE = ".. autocython:: opts\n   :members:\n"


def test_automodule_honours_all(make_sphinx_project) -> None:
    _, _, page = _build(make_sphinx_project, MODULE)
    signatures = cython_signatures(page)
    names = _names(signatures)

    assert {"opts.shown", "opts.Shape", "opts.ratio", "opts.Pt", "opts.Colour"} <= names
    assert "opts.hidden" not in names
    assert "cdef class opts.Shape" in signatures


def test_ignore_module_all(make_sphinx_project) -> None:
    _, _, page = _build(make_sphinx_project, MODULE + "   :ignore-module-all:\n")
    names = _names(cython_signatures(page))

    assert "opts.hidden" in names
    assert "opts.Shape" not in names


def test_imported_members(make_sphinx_project) -> None:
    project, _, page = _build(
        make_sphinx_project,
        MODULE + "   :ignore-module-all:\n   :imported-members:\n",
    )
    names = _names(cython_signatures(page))

    assert {"opts.Shape", "opts.Shape.area"} <= names
    inventory = read_inventory(project / "_build" / "html-1" / "objects.inv")
    assert inventory["opts.Shape"] == "cython:type"


def test_imported_members_default_option(make_sphinx_project) -> None:
    defaults = (
        'autodoc_default_options = {"imported-members": True, "ignore-module-all": True}\n'
    )
    _, _, page = _build(make_sphinx_project, MODULE, conf_extra=defaults)

    assert {"opts.Shape", "opts.Shape.area", "opts.hidden"} <= _names(
        cython_signatures(page)
    )

    _, _, page = _build(
        make_sphinx_project, ".. cython:autoclass:: geo.Shape\n", conf_extra=defaults
    )
    assert "cdef class geo.Shape" in cython_signatures(page)


def test_no_imported_members_cancels_a_default(make_sphinx_project) -> None:
    _, _, page = _build(
        make_sphinx_project,
        MODULE + "   :no-imported-members:\n   :ignore-module-all:\n",
        conf_extra='autodoc_default_options = {"imported-members": True}\n',
    )

    assert "opts.Shape" not in _names(cython_signatures(page))


def test_no_value_on_automodule(make_sphinx_project) -> None:
    _, _, page = _build(make_sphinx_project, MODULE + "   :no-value:\n")
    signatures = cython_signatures(page)

    assert "opts.Colour.RED" in signatures
    assert "opts.Colour.GREEN" in signatures
    assert not [signature for signature in signatures if " = " in signature]


def test_meta_hide_value(make_sphinx_project) -> None:
    _, _, page = _build(make_sphinx_project, MODULE)
    signatures = cython_signatures(page)

    assert "opts.Flag.SECRET" in signatures
    assert "opts.Colour.RED = 1" in signatures


def test_autoattribute_no_value(make_sphinx_project) -> None:
    _, _, page = _build(
        make_sphinx_project, ".. cython:autoattribute:: opts.Colour.RED\n   :no-value:\n"
    )

    assert cython_signatures(page) == ["opts.Colour.RED"]


def test_autodata_annotation(make_sphinx_project) -> None:
    _, _, page = _build(
        make_sphinx_project, ".. cython:autodata:: opts.ratio\n   :annotation: = 0.5\n"
    )

    assert cython_signatures(page) == ["cdef public opts.ratio = 0.5"]


def test_autodata_bare_annotation(make_sphinx_project) -> None:
    _, _, page = _build(
        make_sphinx_project, ".. cython:autodata:: opts.ratio\n   :annotation:\n"
    )

    assert cython_signatures(page) == ["cdef public opts.ratio"]


def test_autoattribute_annotation_on_a_field(make_sphinx_project) -> None:
    _, _, page = _build(
        make_sphinx_project, ".. cython:autoattribute:: opts.Pt.x\n   :annotation: = 0\n"
    )

    assert cython_signatures(page) == ["opts.Pt.x = 0"]


def test_autotype_no_value_and_ignored_annotation(make_sphinx_project) -> None:
    _, _, page = _build(
        make_sphinx_project,
        ".. cython:autotype:: opts.Colour\n   :no-value:\n   :annotation: x\n",
    )

    assert cython_signatures(page) == [
        "cdef enum opts.Colour",
        "opts.Colour.RED",
        "opts.Colour.GREEN",
    ]


@pytest.mark.parametrize(
    ("directive", "option"),
    [
        (".. cython:autoproperty:: geo.Shape.size", ":no-value:"),
        (".. cython:autoclass:: geo.Shape", ":ignore-module-all:"),
        (".. autocython:: opts", ":annotation: x"),
    ],
)
def test_unknown_options_are_errors(make_sphinx_project, directive: str, option: str) -> None:
    _, result, _ = _build(
        make_sphinx_project, f"{directive}\n   {option}\n", warning_is_error=False
    )
    output = result.stdout + result.stderr
    name = option.strip(":").split(":")[0]

    assert "unknown option" in output
    assert name in output


def test_event_options_expose_new_attributes(make_sphinx_project) -> None:
    project, _, _ = _build(
        make_sphinx_project,
        MODULE + "   :imported-members:\n   :ignore-module-all:\n",
        conf_extra=RECORD_OPTIONS,
    )
    skips = [record[2:] for record in _records(project) if record[0] == "skip"]
    assert skips
    assert all(values == [True, True, None] for values in skips)
    (project / "options.jsonl").unlink()

    project, _, _ = _build(
        make_sphinx_project,
        ".. cython:autodata:: opts.ratio\n   :annotation: = 0.5\n",
        conf_extra=RECORD_OPTIONS,
    )
    annotations = [
        record[2]
        for record in _records(project)
        if record[0] == "signature" and record[1] == "opts.ratio"
    ]
    assert annotations == ["= 0.5"]


def test_not_in_all_members_reach_skip_member(make_sphinx_project) -> None:
    _, _, page = _build(make_sphinx_project, MODULE, conf_extra=RECORD_OPTIONS)

    assert "opts.hidden" in _names(cython_signatures(page))


def test_unsupported_all_warns_at_the_source(make_sphinx_project) -> None:
    _, result, _ = _build(
        make_sphinx_project,
        ".. autocython:: bad\n   :members:\n",
        warning_is_error=False,
        extra_files={
            "bad.pyx": '__all__ = ["a"]\n__all__ += ["b"]\n\n\ndef a():\n    """A."""\n'
        },
    )
    output = result.stdout + result.stderr
    warnings = [
        line for line in output.splitlines() if "Ignoring __all__ of module bad" in line
    ]

    assert len(warnings) == 1
    assert "bad.pyx:" in warnings[0]
