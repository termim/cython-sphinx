"""Sphinx builds for autodoc-style directive options, default options, and content."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from support import assert_sphinx_success, build_sphinx, cython_signatures

OPTIONS_PYX = (
    '"""Options module.\n'
    "\n"
    'Second paragraph."""\n'
    "\n"
    "def zulu():\n"
    '    """Zulu."""\n'
    "\n"
    "def alpha():\n"
    '    """Alpha."""\n'
    "\n"
    "def undocumented():\n"
    "    pass\n"
    "\n"
    "def _private_one():\n"
    '    """Private one."""\n'
    "\n"
    "def _private_two():\n"
    '    """Private two."""\n'
    "\n"
    "class Shape:\n"
    '    """Shape."""\n'
    "    def __init__(self):\n"
    '        """Create a shape."""\n'
    "    def area(self):\n"
    '        """Area."""\n'
)

DOCUMENTED = ["options.Shape", "options.Shape.area", "options.alpha", "options.zulu"]
BYSOURCE = ["options.zulu", "options.alpha", "options.Shape", "options.Shape.area"]


def _page(directive: str = ".. autocython:: options", options: str = "") -> str:
    return f"API\n===\n\n{directive}\n{options}"


def _build(
    make_sphinx_project,
    page: str,
    *,
    conf_extra: str = "",
    files: dict[str, str] | None = None,
    page_name: str = "index.rst",
    warning_is_error: bool = True,
    **kwargs,
):
    project = make_sphinx_project(
        cython_files=files or {"options.pyx": OPTIONS_PYX},
        pages={page_name: page},
        conf_extra=conf_extra,
        **kwargs,
    )
    result = build_sphinx(project, warning_is_error=warning_is_error)
    return project, result


def _html(project: Path) -> str:
    return (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")


def _names(project: Path) -> list[str]:
    return [
        re.sub(r"\(.*", "", signature).split()[-1]
        for signature in cython_signatures(_html(project))
    ]


def _warnings(result, text: str) -> list[str]:
    return [
        line
        for line in (result.stdout + result.stderr).splitlines()
        if "WARNING" in line and text in line
    ]


# --- autocython options --------------------------------------------------------------


def test_without_members_only_the_module_docstring_is_rendered(
    make_sphinx_project,
) -> None:
    project, result = _build(make_sphinx_project, _page())
    assert_sphinx_success(result)

    assert _names(project) == []
    page = _html(project)
    assert "Options module." in page
    assert "Second paragraph." in page


def test_members_renders_documented_public_members_alphabetically(
    make_sphinx_project,
) -> None:
    project, result = _build(make_sphinx_project, _page(options="   :members:\n"))
    assert_sphinx_success(result)

    assert _names(project) == DOCUMENTED
    page = _html(project)
    assert page.index("Options module.") < page.index("options.Shape")


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        (
            "   :undoc-members:\n",
            [*DOCUMENTED[:3], "options.undocumented", "options.zulu"],
        ),
        (
            "   :private-members: _private_one\n",
            ["options.Shape", "options.Shape.area", "options._private_one", *DOCUMENTED[2:]],
        ),
        (
            "   :private-members:\n",
            [
                "options.Shape",
                "options.Shape.area",
                "options._private_one",
                "options._private_two",
                *DOCUMENTED[2:],
            ],
        ),
        (
            "   :special-members:\n",
            ["options.Shape", "options.Shape.__init__", *DOCUMENTED[1:]],
        ),
        (
            "   :special-members: __init__\n",
            ["options.Shape", "options.Shape.__init__", *DOCUMENTED[1:]],
        ),
        ("   :exclude-members: alpha, area\n", ["options.Shape", "options.zulu"]),
        ("   :member-order: bysource\n", BYSOURCE),
        ("   :member-order: groupwise\n", DOCUMENTED),
    ],
    ids=[
        "undoc",
        "private-list",
        "private-all",
        "special-all",
        "special-list",
        "exclude",
        "bysource",
        "groupwise",
    ],
)
def test_member_options_select_like_autodoc(
    make_sphinx_project, options: str, expected: list[str]
) -> None:
    project, result = _build(
        make_sphinx_project, _page(options="   :members:\n" + options)
    )
    assert_sphinx_success(result)

    assert _names(project) == expected


def test_invalid_member_order_is_reported_at_the_directive(make_sphinx_project) -> None:
    _, result = _build(
        make_sphinx_project,
        _page(options="   :members:\n   :member-order: random\n"),
        warning_is_error=False,
    )

    output = result.stdout + result.stderr
    assert re.search(r"index\.rst:\d+: (ERROR|WARNING).*member-order", output), output


def test_no_index_renders_without_targets(make_sphinx_project) -> None:
    page = _page(options="   :members: alpha\n   :no-index:\n")
    page += "\nSee :cython:func:`options.alpha`.\n"
    project, result = _build(make_sphinx_project, page, warning_is_error=False)

    assert result.returncode == 0
    assert _names(project) == ["options.alpha"]
    assert not re.search(r'<dt class="sig sig-object cython"[^>]*\bid=', _html(project))
    assert _warnings(result, "options.alpha")


def test_module_content_follows_the_module_docstring(make_sphinx_project) -> None:
    page = _page(options="   :members: alpha\n\n   Extra module text.\n")
    project, result = _build(make_sphinx_project, page)
    assert_sphinx_success(result)

    html = _html(project)
    assert (
        html.index("Second paragraph.")
        < html.index("Extra module text.")
        < html.index("options.alpha")
    )


def test_class_content_is_inside_the_class(make_sphinx_project) -> None:
    page = _page(
        ".. cython:autoclass:: options.Shape",
        "   :members:\n\n   Extra class text.\n",
    )
    project, result = _build(make_sphinx_project, page)
    assert_sphinx_success(result)

    html = _html(project)
    class_body = html.split('<dt class="sig sig-object cython"', 2)[1]
    assert class_body.index("<p>Shape.</p>") < class_body.index("Extra class text.")


def test_function_content_is_inside_the_function(make_sphinx_project) -> None:
    page = _page(".. cython:autofunction:: options.alpha", "\n   Extra function text.\n")
    project, result = _build(make_sphinx_project, page)
    assert_sphinx_success(result)

    html = _html(project)
    assert html.index("Alpha.") < html.index("Extra function text.")
    assert "Extra function text." in html.split("</dl>")[0]


def test_directive_content_is_restructuredtext_in_a_myst_page(
    make_sphinx_project,
) -> None:
    pytest.importorskip("myst_parser")
    page = (
        "# API\n\n"
        "```{autocython} options\n"
        ":members: alpha\n\n"
        ".. note::\n\n"
        "   Note written in reStructuredText.\n"
        "```\n"
    )
    project, result = _build(
        make_sphinx_project, page, page_name="index.md", extensions=["myst_parser"]
    )
    assert_sphinx_success(result)

    html = _html(project)
    assert re.search(r'class="admonition note"', html)
    assert "Note written in reStructuredText." in html
    assert ".. note::" not in html


# --- Default options -----------------------------------------------------------------


def test_cython_default_members_apply_and_no_members_negates_them(
    make_sphinx_project,
) -> None:
    page = _page() + "\n.. autocython:: other\n   :no-members:\n"
    project, result = _build(
        make_sphinx_project,
        page,
        conf_extra="cython_default_options = {'members': True}\n",
        files={"options.pyx": OPTIONS_PYX, "other.pyx": 'def other():\n    """O."""\n'},
    )
    assert_sphinx_success(result)

    assert _names(project) == DOCUMENTED


def test_plus_extends_a_string_default(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        _page(options="   :members: +zulu\n"),
        conf_extra="cython_default_options = {'members': 'alpha'}\n",
    )
    assert_sphinx_success(result)

    assert _names(project) == ["options.alpha", "options.zulu"]


def test_autodoc_default_options_are_inherited(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        _page(),
        conf_extra="autodoc_default_options = {'members': True}\n",
    )
    assert_sphinx_success(result)

    assert _names(project) == DOCUMENTED


def test_inheritance_can_be_switched_off(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        _page(),
        conf_extra=(
            "autodoc_default_options = {'members': True}\n"
            "cython_inherit_autodoc_defaults = False\n"
        ),
    )
    assert_sphinx_success(result)

    assert _names(project) == []


def test_directive_members_override_a_true_default(make_sphinx_project) -> None:
    # Regression for precedence row 4: Sphinx's code would render every member here.
    project, result = _build(
        make_sphinx_project,
        _page(options="   :members: alpha\n"),
        conf_extra="autodoc_default_options = {'members': True}\n",
    )
    assert_sphinx_success(result)

    assert _names(project) == ["options.alpha"]


def test_cython_layer_removes_an_inherited_default(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        _page(),
        conf_extra=(
            "autodoc_default_options = {'members': True}\n"
            "cython_default_options = {'members': None}\n"
        ),
    )
    assert_sphinx_success(result)

    assert _names(project) == []


def test_extern_members_default_works_without_autodoc(make_sphinx_project) -> None:
    files = {
        "ext.pxd": 'cdef extern from "math.h":\n    double cos(double x)\n',
        "ext.pyx": 'def tau():\n    """Two pi."""\n',
    }
    project, result = _build(
        make_sphinx_project,
        _page(".. autocython:: ext", "   :members:\n   :undoc-members:\n"),
        conf_extra="cython_default_options = {'extern-members': True}\n",
        files=files,
        load_autodoc=False,
    )
    assert_sphinx_success(result)

    assert _names(project) == ["ext.cos", "ext.tau"]


def test_invalid_cython_default_options_warn_once_at_conf_py(
    make_sphinx_project,
) -> None:
    page = _page(options="   :members:\n") + "\n.. autocython:: options\n   :members:\n"
    project, result = _build(
        make_sphinx_project,
        page,
        conf_extra="cython_default_options = {'bogus': True, 'undoc-members': 3}\n",
        warning_is_error=False,
    )

    assert result.returncode == 0
    bogus = _warnings(result, "'bogus'")
    invalid = _warnings(result, "'undoc-members'")
    assert len(bogus) == 1, bogus
    assert len(invalid) == 1, invalid
    assert all("conf.py" in line for line in (*bogus, *invalid))
    assert _names(project)[:4] == DOCUMENTED


@pytest.mark.parametrize(
    ("directive", "options", "expected"),
    [
        (".. cython:autoclass:: options.Shape", "", ["options.Shape", "options.Shape.area"]),
        (".. cython:autoclass:: options.Shape", "   :no-members:\n", ["options.Shape"]),
        (
            ".. cython:autoclass:: options.Shape",
            "   :members: area\n",
            ["options.Shape", "options.Shape.area"],
        ),
        (".. cython:autofunction:: options.alpha", "", ["options.alpha"]),
        (".. cython:automethod:: options.Shape.area", "", ["options.Shape.area"]),
    ],
    ids=["autoclass", "autoclass-no-members", "autoclass-named", "autofunction", "automethod"],
)
def test_single_object_directives_take_only_the_defaults_they_accept(
    make_sphinx_project, directive: str, options: str, expected: list[str]
) -> None:
    project, result = _build(
        make_sphinx_project,
        _page(directive, options),
        conf_extra="autodoc_default_options = {'members': True, 'undoc-members': True}\n",
    )
    assert_sphinx_success(result)

    assert _names(project) == expected


def test_index_defaults_apply_to_single_object_directives(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        _page(".. cython:autofunction:: options.alpha"),
        conf_extra="cython_default_options = {'no-index': True}\n",
    )
    assert_sphinx_success(result)

    assert _names(project) == ["options.alpha"]
    assert not re.search(r'<dt class="sig sig-object cython"[^>]*\bid=', _html(project))


def test_noindex_is_an_alias_of_no_index(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project, _page(options="   :members: alpha\n   :noindex:\n")
    )
    assert_sphinx_success(result)

    assert _names(project) == ["options.alpha"]
    assert not re.search(r'<dt class="sig sig-object cython"[^>]*\bid=', _html(project))


BOX_PYX = (
    "class Box:\n"
    '    """Box."""\n'
    "    def zoom(self):\n"
    '        """Zoom."""\n'
    "    def alpha(self):\n"
    '        """Alpha."""\n'
)


@pytest.mark.parametrize(
    ("conf_extra", "expected"),
    [
        ("", ["box.Box", "box.Box.alpha", "box.Box.zoom"]),
        (
            "autodoc_default_options = {'member-order': 'bysource'}\n",
            ["box.Box", "box.Box.zoom", "box.Box.alpha"],
        ),
    ],
    ids=["alphabetical", "bysource-default"],
)
def test_autoclass_takes_the_member_order_default(
    make_sphinx_project, conf_extra: str, expected: list[str]
) -> None:
    project, result = _build(
        make_sphinx_project,
        _page(".. cython:autoclass:: box.Box", "   :members:\n"),
        conf_extra=conf_extra,
        files={"box.pyx": BOX_PYX},
    )
    assert_sphinx_success(result)

    assert _names(project) == expected


# --- Member order fallback -----------------------------------------------------------


def test_autodoc_member_order_is_the_fallback(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project,
        _page(options="   :members:\n"),
        conf_extra="autodoc_member_order = 'bysource'\n",
    )
    assert_sphinx_success(result)

    assert _names(project) == BYSOURCE


# --- Empty results -------------------------------------------------------------------


def test_module_without_docstring_or_members_renders_nothing_silently(
    make_sphinx_project,
) -> None:
    project, result = _build(
        make_sphinx_project,
        _page(".. autocython:: bare"),
        files={"bare.pyx": "def f():\n    pass\n"},
    )
    assert_sphinx_success(result)

    assert _names(project) == []


def test_members_with_nothing_renderable_warns_once(make_sphinx_project) -> None:
    _, result = _build(
        make_sphinx_project,
        _page(".. autocython:: bare", "   :members:\n"),
        files={"bare.pyx": "def f():\n    pass\n"},
        warning_is_error=False,
    )

    assert result.returncode == 0
    assert len(_warnings(result, "No eligible Cython declarations found")) == 1
