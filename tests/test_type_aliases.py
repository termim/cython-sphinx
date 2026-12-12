"""cython_type_aliases and autodoc_type_aliases for Python annotations."""

from __future__ import annotations

from support import assert_sphinx_success, build_sphinx, cython_signatures

# The names are imported so that Cython does not warn about unknown annotation types.
TA_PYX = (
    '"""Aliases."""\n'
    "from geometry_types import Scalar, Vector\n"
    "\n"
    "def norm(v: Vector, scale: float = 1.0) -> Scalar:\n"
    '    """Norm."""\n'
    "    return 0.0\n"
    "\n"
    "def pairs(items: list[Vector]) -> dict[str, Vector]:\n"
    '    """Pairs."""\n'
    "    return {}\n"
    "\n"
    "cpdef double c_norm(double Vector):\n"
    '    """C parameter named like an alias."""\n'
    "    return Vector\n"
    "\n"
    "def c_typed(int Vector):\n"
    '    """C-typed def parameter."""\n'
    "    return Vector\n"
    "\n"
    "ORIGIN: Vector = None  #: Origin.\n"
)

PICK_PYX = (
    "from typing import overload\n"
    "from geometry_types import Vector\n"
    "\n"
    "@overload\n"
    "def pick(Vector: Vector = Vector): ...\n"
    "def pick(Vector=None):\n"
    '    """Pick."""\n'
    "    return Vector\n"
)

ALIASES = {"Vector": "geometry.Vector", "Scalar": "float"}


def _declarations(parse_module, source: str = TA_PYX) -> dict[str, object]:
    result = parse_module({"ta.pyx": source}, module_name="ta")
    return {d.qualified_name: d for d in result.declarations}


def _aliased(declaration, aliases):
    from cython_sphinx_plugin.services.type_aliases import apply_type_aliases

    return apply_type_aliases(declaration, aliases)


# --- Service -----------------------------------------------------------------------


def test_aliases_replace_whole_names_in_annotations(parse_module) -> None:
    declarations = _declarations(parse_module)

    norm = _aliased(declarations["ta.norm"], ALIASES)
    assert norm.signature == "def norm(v: geometry.Vector, scale: float=1.0) -> float"
    assert norm.parameters[0].type_spelling == "geometry.Vector"
    assert norm.return_type == "float"
    assert norm.untyped_signature == declarations["ta.norm"].untyped_signature
    pairs = _aliased(declarations["ta.pairs"], ALIASES)
    assert pairs.signature == (
        "def pairs(items: list[geometry.Vector]) -> dict[str, geometry.Vector]"
    )


def test_c_declarations_are_not_aliased(parse_module) -> None:
    c_norm = _declarations(parse_module)["ta.c_norm"]

    assert _aliased(c_norm, ALIASES) is c_norm
    c_typed = _declarations(parse_module)["ta.c_typed"]
    # A C type in a ``def`` is not an annotation, even when its name is an alias key.
    assert _aliased(c_typed, {"int": "Integer"}) is c_typed


def test_data_annotations_are_aliased(parse_module) -> None:
    origin = _aliased(_declarations(parse_module)["ta.ORIGIN"], ALIASES)

    assert origin.signature == "ORIGIN: geometry.Vector = None"
    assert origin.type_spelling == "geometry.Vector"


def test_names_only_match_whole_identifiers(parse_module) -> None:
    norm = _declarations(parse_module)["ta.norm"]
    assert _aliased(norm, {"Vec": "X"}) is norm

    pick = _declarations(parse_module, PICK_PYX)["ta.pick"]
    aliased = _aliased(pick, {"Vector": "geometry.Vector"})
    assert [o.signature for o in aliased.overloads] == [
        "def pick(Vector: geometry.Vector=Vector)"
    ]


def test_no_aliases_returns_the_same_object(parse_module) -> None:
    norm = _declarations(parse_module)["ta.norm"]

    assert _aliased(norm, {}) is norm


# --- Sphinx ------------------------------------------------------------------------


def _build(make_sphinx_project, conf_extra: str, *, warning_is_error: bool = True):
    project = make_sphinx_project(
        cython_files={"ta.pyx": TA_PYX},
        pages={"index.rst": "API\n===\n\n.. autocython:: ta\n   :members:\n"},
        conf_extra=conf_extra,
    )
    result = build_sphinx(project, warning_is_error=warning_is_error)
    if warning_is_error:
        assert_sphinx_success(result)
    html = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    return html, result.stdout + result.stderr


NORM_ALIASED = "def ta.norm(v: geometry.Vector, scale: float=1.0) -> Scalar"


def test_cython_type_aliases_in_signatures(make_sphinx_project) -> None:
    html, _ = _build(
        make_sphinx_project, 'cython_type_aliases = {"Vector": "geometry.Vector"}\n'
    )

    assert NORM_ALIASED in cython_signatures(html)


def test_autodoc_type_aliases_are_inherited(make_sphinx_project) -> None:
    html, _ = _build(
        make_sphinx_project, 'autodoc_type_aliases = {"Vector": "geometry.Vector"}\n'
    )

    assert NORM_ALIASED in cython_signatures(html)


def test_cython_type_aliases_override_autodoc(make_sphinx_project) -> None:
    html, _ = _build(
        make_sphinx_project,
        'autodoc_type_aliases = {"Vector": "autodoc.Vector"}\n'
        'cython_type_aliases = {"Vector": "geometry.Vector"}\n',
    )

    assert NORM_ALIASED in cython_signatures(html)


def test_aliases_in_description_type_fields(make_sphinx_project) -> None:
    html, _ = _build(
        make_sphinx_project,
        'cython_type_aliases = {"Vector": "geometry.Vector"}\n'
        'cython_typehints = "description"\n',
    )

    assert "def ta.norm(v, scale=1.0)" in cython_signatures(html)
    assert "<strong>v</strong> (<em>geometry.Vector</em>)" in html


def test_invalid_type_aliases_warn(make_sphinx_project) -> None:
    html, output = _build(
        make_sphinx_project, 'cython_type_aliases = {"Vector": 3}\n', warning_is_error=False
    )

    assert "cython_type_aliases must map names to strings" in output
    assert "def ta.norm(v: Vector, scale: float=1.0) -> Scalar" in cython_signatures(html)
