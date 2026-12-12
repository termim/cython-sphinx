"""typing.overload signatures and PEP 484 type comments."""

from __future__ import annotations

from pathlib import Path

from support import assert_sphinx_success, build_sphinx, cython_signatures, read_inventory

OV_PYX = (
    '"""Overloads."""\n'
    "from typing import overload\n"
    "import typing\n"
    "\n"
    "\n"
    "@overload\n"
    "def pick(x: int) -> int: ...\n"
    "@overload\n"
    "def pick(x: str) -> str: ...\n"
    "def pick(x):\n"
    '    """Pick."""\n'
    "    return x\n"
    "\n"
    "\n"
    "class Box:\n"
    '    """Box."""\n'
    "\n"
    "    @typing.overload\n"
    "    def get(self, key: int) -> int: ...\n"
    "    @typing.overload\n"
    "    def get(self, key: str) -> str: ...\n"
    "    def get(self, key):\n"
    '        """Get."""\n'
    "        return key\n"
    "\n"
    "\n"
    "def add(a, b):  # type: (int, int) -> int\n"
    '    """Add."""\n'
    "    return a + b\n"
    "\n"
    "\n"
    "def join(sep, *parts):\n"
    "    # type: (str, *str) -> str\n"
    '    """Join."""\n'
    "    return sep.join(parts)\n"
    "\n"
    "\n"
    "class Meter:\n"
    '    """Meter."""\n'
    "\n"
    "    def read(self, unit):\n"
    "        # type: (str) -> float\n"
    '        """Read."""\n'
    "        return 0.0\n"
    "\n"
    "\n"
    "def keep(a: int, b):  # type: (str, str) -> str\n"
    '    """Annotated: the comment is ignored."""\n'
    "    return a\n"
)


# --- Reader ------------------------------------------------------------------------


def _comments(tmp_path: Path, source: str):
    from cython_sphinx_plugin.cython_core.type_comments import read_type_comments

    path = tmp_path / "m.pyx"
    path.write_text(source, encoding="utf-8")
    return read_type_comments(path)


def test_reader_finds_same_line_and_next_line_comments(tmp_path: Path) -> None:
    comments = _comments(tmp_path, OV_PYX)

    add = comments.for_function("add", 1)
    assert (add.argument_types, add.return_type) == (("int", "int"), "int")
    join = comments.for_function("join", 1)
    assert (join.argument_types, join.return_type) == (("str", "str"), "str")


def test_reader_ignores_malformed_and_missing(tmp_path: Path) -> None:
    comments = _comments(
        tmp_path,
        "def f(a):  # type: (int\n    pass\n"
        "def g(a):\n    pass\n"
        "def h(a):  # type: ignore\n    pass\n",
    )

    for name in ("f", "g", "h"):
        assert comments.for_function(name, 1) is None, name


# --- Parser ------------------------------------------------------------------------


def _by_name(parse_module) -> dict[str, list]:
    result = parse_module({"ov.pyx": OV_PYX}, module_name="ov")
    found: dict[str, list] = {}
    for declaration in result.declarations:
        found.setdefault(declaration.qualified_name, []).append(declaration)
    return found


def test_overloaded_function_is_one_declaration(parse_module) -> None:
    picks = _by_name(parse_module)["ov.pick"]

    assert len(picks) == 1, picks
    pick = picks[0]
    assert pick.docstring == "Pick."
    assert [o.signature for o in pick.overloads] == [
        "def pick(x: int) -> int",
        "def pick(x: str) -> str",
    ]
    assert [o.untyped_signature for o in pick.overloads] == ["def pick(x)", "def pick(x)"]
    first = pick.overloads[0]
    assert (first.parameters[0].name, first.parameters[0].type_spelling) == ("x", "int")
    assert first.parameters[0].annotated
    assert first.return_type == "int"


def test_overloaded_method_is_one_declaration(parse_module) -> None:
    gets = _by_name(parse_module)["ov.Box.get"]

    assert len(gets) == 1, gets
    assert len(gets[0].overloads) == 2
    assert gets[0].overloads[0].signature == "def get(self, key: int) -> int"


def test_type_comment_annotates_a_def(parse_module) -> None:
    declarations = _by_name(parse_module)

    assert declarations["ov.add"][0].signature == "def add(a: int, b: int) -> int"
    assert declarations["ov.join"][0].signature == "def join(sep: str, *parts: str) -> str"


def test_type_comment_skips_self(parse_module) -> None:
    read = _by_name(parse_module)["ov.Meter.read"][0]

    assert read.signature == "def read(self, unit: str) -> float"


def test_annotations_win_over_a_type_comment(parse_module) -> None:
    assert _by_name(parse_module)["ov.keep"][0].signature == "def keep(a: int, b)"


# --- Rendering -----------------------------------------------------------------------


def _build(make_sphinx_project, conf_extra: str = ""):
    project = make_sphinx_project(
        cython_files={"ov.pyx": OV_PYX},
        pages={"index.rst": "API\n===\n\n.. autocython:: ov\n   :members:\n"},
        conf_extra=conf_extra,
    )
    result = build_sphinx(project)
    assert_sphinx_success(result)
    html = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    return project, html


def test_overload_signature_lines(make_sphinx_project) -> None:
    project, html = _build(make_sphinx_project)

    signatures = cython_signatures(html)
    assert "def ov.pick(x: int) -> int" in signatures
    assert "def ov.pick(x: str) -> str" in signatures
    assert "def ov.pick(x)" not in signatures
    inventory = read_inventory(project / "_build" / "html-1" / "objects.inv")
    assert inventory["ov.pick"] == "cython:function"


def test_typehints_none_shows_the_implementation(make_sphinx_project) -> None:
    _, html = _build(make_sphinx_project, 'cython_typehints = "none"\n')

    signatures = cython_signatures(html)
    assert "def ov.pick(x)" in signatures
    assert not any(s.startswith("def ov.pick(x: ") for s in signatures), signatures
