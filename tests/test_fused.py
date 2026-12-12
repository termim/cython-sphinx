"""Fused functions are documented once; fused types are documented."""

from __future__ import annotations

import pytest

from support import assert_sphinx_success, build_sphinx, cython_signatures

FUSED_PYX = (
    '"""Fused."""\n'
    "\n"
    "#: Numbers this module accepts.\n"
    "ctypedef fused num:\n"
    "    int\n"
    "    double\n"
    "\n"
    "cpdef num twice(num x):\n"
    '    """Twice."""\n'
    "    return x * 2\n"
    "\n"
    "def thrice(num x):\n"
    '    """Thrice."""\n'
    "    return x * 3\n"
    "\n"
    "cdef num half(num x):\n"
    "    return x\n"
    "\n"
    "cdef class E:\n"
    '    """E."""\n'
    "\n"
    "    cpdef num scale(self, num x):\n"
    '        """Scale."""\n'
    "        return x\n"
)


def _declarations(parse_module, files: dict[str, str]):
    result = parse_module(files, module_name="f")
    return result.declarations


def _by_name(declarations) -> dict[str, object]:
    return {item.qualified_name: item for item in declarations}


def test_one_declaration_per_fused_function(parse_module) -> None:
    declarations = _declarations(parse_module, {"f.pyx": FUSED_PYX})

    functions = [d.qualified_name for d in declarations if d.kind == "function"]
    assert functions == ["f.twice", "f.thrice", "f.half", "f.E.scale"]
    assert not any("__pyx" in d.qualified_name for d in declarations)
    assert not any("[" in (d.signature or "") for d in declarations)


def test_fused_function_keeps_generic_signature_and_docstring(parse_module) -> None:
    declarations = _by_name(_declarations(parse_module, {"f.pyx": FUSED_PYX}))

    twice = declarations["f.twice"]
    assert twice.signature.startswith("cpdef num twice(num x)")
    assert twice.docstring == "Twice."
    thrice = declarations["f.thrice"]
    assert (thrice.signature, thrice.docstring) == ("def thrice(num x)", "Thrice.")
    scale = declarations["f.E.scale"]
    assert scale.signature.startswith("cpdef num scale(E self, num x)")
    assert scale.docstring == "Scale."


def test_fused_type_is_a_ctypedef(parse_module) -> None:
    declarations = _by_name(_declarations(parse_module, {"f.pyx": FUSED_PYX}))

    num = declarations["f.num"]
    assert num.kind == "ctypedef"
    assert num.signature == "ctypedef fused num"
    assert num.value == "int, double"
    assert num.docstring == "Numbers this module accepts."


def test_fused_functions_with_a_pxd(parse_module) -> None:
    files = {
        "f.pxd": "ctypedef fused num:\n    int\n    double\n\ncpdef num twice(num x)\n",
        "f.pyx": 'cpdef num twice(num x):\n    """Twice."""\n    return x * 2\n',
    }

    declarations = _declarations(parse_module, files)

    twice = [d for d in declarations if d.qualified_name == "f.twice"]
    assert len(twice) == 1, twice
    assert twice[0].docstring == "Twice."
    assert "f.num" in _by_name(declarations)


def test_fused_rendering(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"f.pyx": FUSED_PYX},
        pages={
            "index.rst": "API\n===\n\n.. autocython:: f\n   :members:\n   :undoc-members:\n"
        },
    )
    result = build_sphinx(project)
    assert_sphinx_success(result)
    html = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")

    signatures = cython_signatures(html)
    assert [s for s in signatures if "f.twice" in s][0].startswith("cpdef num f.twice(num x)")
    assert len([s for s in signatures if "f.twice" in s]) == 1, signatures
    assert "ctypedef fused f.num (int, double)" in signatures
    assert not any("__pyx" in s for s in signatures), signatures


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("twice[int]", True),
        ("scale[double]", True),
        ("__pyx_fuse_0twice", True),
        ("__pyx_fuse_1scale", True),
        ("twice", False),
        ("__pyx_twice", False),
    ],
)
def test_fused_specialization_names_on_every_supported_cython(
    name: str, expected: bool
) -> None:
    from cython_sphinx_plugin.cython_core.parser import _is_fused_specialization

    assert _is_fused_specialization(name) is expected
