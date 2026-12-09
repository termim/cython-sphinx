"""Class signatures, class docstrings, and docstring signatures (pure helpers)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from cython_sphinx_plugin.cython_core.model import Declaration
from cython_sphinx_plugin.services.class_content import (
    class_docstring,
    constructor_parameters,
    separated_special_members,
    split_docstring_signatures,
    split_top_level,
)
from cython_sphinx_plugin.services.cython_documentation_service import ALL

SOURCE = Path("/src/sample.pyx")


def _class(kind: str = "extension_type", docstring: str | None = "Class doc.") -> Declaration:
    keyword = "cdef class" if kind == "extension_type" else "class"
    return Declaration(
        qualified_name="sample.Box",
        kind=kind,  # type: ignore[arg-type]
        signature=f"{keyword} Box",
        type_spelling=None,
        docstring=docstring,
        visibility="public",
        source_path=SOURCE,
        line=1,
    )


def _method(name: str, parameters: str, docstring: str | None = None, line: int = 2):
    return Declaration(
        qualified_name=f"sample.Box.{name}",
        kind="function",
        signature=f"def {name}({parameters})",
        type_spelling=None,
        docstring=docstring,
        visibility="public",
        source_path=SOURCE,
        line=line,
        member_parent="sample.Box",
        signature_key=("python",),
    )


# --- Constructor parameters --------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "methods", "expected"),
    [
        ("extension_type", [("__init__", "self, w, h"), ("__cinit__", "self, *a")], "w, h"),
        ("extension_type", [("__cinit__", "self, *args, **kwargs")], "*args, **kwargs"),
        ("python_class", [("__new__", "cls, a"), ("__init__", "self, a, b")], "a"),
        ("python_class", [("__init__", "self, a, b")], "a, b"),
        ("python_class", [("__new__", "cls, a")], "a"),
        ("python_class", [], None),
        ("extension_type", [("area", "self")], None),
        ("python_class", [("__init__", "self")], ""),
    ],
)
def test_constructor_choice_per_class_kind(kind, methods, expected) -> None:
    members = [_method(name, parameters) for name, parameters in methods]

    assert constructor_parameters(_class(kind), members) == expected


@pytest.mark.parametrize("kind", ["python_class", "exception"])
def test_exception_constructor_is_chosen_like_a_python_class(kind: str) -> None:
    members = [_method("__init__", "self, code")]

    assert constructor_parameters(_class(kind), members) == "code"


def test_cdef_class_exception_constructor_is_chosen_like_an_extension_type() -> None:
    exception = replace(_class("exception"), signature="cdef class Box")
    members = [_method("__cinit__", "self, code")]

    assert constructor_parameters(exception, members) == "code"
    assert constructor_parameters(_class("exception"), members) is None


def test_constructor_parameters_drop_self_and_the_return_annotation() -> None:
    init = Declaration(
        qualified_name="sample.Box.__init__",
        kind="function",
        signature="def __init__(self, width, height=(1, 'a,b'), d={'k': [1, 2]}) -> None",
        type_spelling=None,
        docstring=None,
        visibility="public",
        source_path=SOURCE,
        line=2,
        member_parent="sample.Box",
    )

    assert constructor_parameters(_class(), [init]) == (
        "width, height=(1, 'a,b'), d={'k': [1, 2]}"
    )


def test_top_level_split_respects_brackets_and_quotes() -> None:
    assert split_top_level("a, b=(1, 2), c='x,)', d=[1, {2: 3}], *e, **f") == [
        "a",
        "b=(1, 2)",
        "c='x,)'",
        "d=[1, {2: 3}]",
        "*e",
        "**f",
    ]
    assert split_top_level("") == []


# --- Class docstring ---------------------------------------------------------------


def _texts(parts) -> list[str]:
    return [part.text for part in parts]


def test_class_content_class_uses_the_class_docstring() -> None:
    members = [_method("__init__", "self", "Init doc.")]

    parts = class_docstring(_class(), members, "class")

    assert _texts(parts) == ["Class doc."]
    assert parts[0].source.qualified_name == "sample.Box"


def test_class_content_init_uses_the_init_docstring() -> None:
    members = [_method("__init__", "self", "Init doc.", line=5)]

    parts = class_docstring(_class(), members, "init")

    assert _texts(parts) == ["Init doc."]
    assert parts[0].source.line == 5


def test_class_content_both_appends_the_init_docstring() -> None:
    members = [_method("__init__", "self", "Init doc.")]

    assert _texts(class_docstring(_class(), members, "both")) == ["Class doc.", "Init doc."]


@pytest.mark.parametrize(
    ("kind", "fallback"),
    [("python_class", "__new__"), ("extension_type", "__cinit__")],
)
def test_blank_init_docstring_falls_back(kind: str, fallback: str) -> None:
    members = [
        _method("__init__", "self", "   "),
        _method(fallback, "self", f"{fallback} doc."),
    ]

    assert _texts(class_docstring(_class(kind), members, "init")) == [f"{fallback} doc."]


def test_both_without_any_constructor_docstring_is_the_class_docstring() -> None:
    assert _texts(class_docstring(_class(), [], "both")) == ["Class doc."]


def test_no_docstring_at_all_gives_no_parts() -> None:
    assert class_docstring(_class(docstring=None), [], "both") == ()


# --- Docstring signatures ----------------------------------------------------------


def test_matching_signature_line_is_removed_and_returned() -> None:
    signatures, rest = split_docstring_signatures(
        "area(self) -> double\n\nReturn the area.", "area"
    )

    assert signatures == ("(self) -> double",)
    assert rest == "Return the area."


def test_overloaded_signature_lines_are_all_returned() -> None:
    signatures, rest = split_docstring_signatures(
        "scale(x)\nscale(x, y=1)\nScale it.", "scale"
    )

    assert signatures == ("(x)", "(x, y=1)")
    assert rest == "Scale it."


def test_dotted_signature_line_matches_on_the_last_component() -> None:
    signatures, rest = split_docstring_signatures(
        "Shape.area(self) -> double\nArea.", "area"
    )

    assert signatures == ("(self) -> double",)
    assert rest == "Area."


@pytest.mark.parametrize(
    "docstring",
    [
        "other(self)\nArea.",
        "Return the area.",
        "area\nNo parentheses.",
    ],
)
def test_non_matching_first_line_keeps_the_docstring(docstring: str) -> None:
    assert split_docstring_signatures(docstring, "area") == ((), docstring)


def test_docstring_with_only_a_signature_leaves_no_text() -> None:
    assert split_docstring_signatures("area(self)", "area") == (("(self)",), None)


def test_missing_docstring_has_no_signatures() -> None:
    assert split_docstring_signatures(None, "area") == ((), None)


# --- Separated class signature -----------------------------------------------------


@pytest.mark.parametrize(
    ("selection", "expected"),
    [
        (None, ("__init__", "__new__", "__cinit__")),
        (ALL, ALL),
        (("__call__",), ("__call__", "__init__", "__new__", "__cinit__")),
        (("__init__",), ("__init__", "__new__", "__cinit__")),
    ],
)
def test_separated_adds_the_constructors_to_special_members(selection, expected) -> None:
    assert separated_special_members(selection) == expected


# --- Review fixes --------------------------------------------------------------------


def test_class_content_init_without_a_constructor_docstring_uses_the_class_docstring() -> (
    None
):
    """autodoc keeps the class docstring when no constructor has one."""
    members = [_method("__init__", "self, w")]

    parts = class_docstring(_class(), members, "init")

    assert _texts(parts) == ["Class doc."]
    assert parts[0].source.qualified_name == "sample.Box"


@pytest.mark.parametrize(
    ("parameters", "expected"),
    [
        ("self, cls", "cls"),
        ("Box self, double x", "double x"),
        ("self", ""),
        ("*args, **kwargs", "*args, **kwargs"),
    ],
)
def test_constructor_parameters_drop_only_the_receiver(parameters, expected) -> None:
    members = [_method("__init__", parameters)]

    assert constructor_parameters(_class(), members) == expected


def test_class_docstring_signature_accepts_the_class_and_constructor_names() -> None:
    docstring = "Box(width, height=1) -> None\n__init__(self, w)\n\nA box."

    signatures, rest = split_docstring_signatures(
        docstring, ("Box", "__init__"), is_class=True
    )

    assert signatures == ("(width, height=1)", "(self, w)")
    assert rest == "A box."
