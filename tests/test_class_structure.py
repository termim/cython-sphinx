"""Sphinx builds for M2: nested members, inheritance, and class content."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

import pytest

from support import assert_sphinx_success, build_sphinx

ZOO_PYX = (
    "cdef class Base:\n"
    '    """Base class."""\n'
    "    def __init__(self, width, height=1):\n"
    '        """Create a base."""\n'
    "    def area(self):\n"
    '        """Base area."""\n'
    "    def described(self, x):\n"
    '        """described(self, x: int) -> int\n'
    "\n"
    '        Described."""\n'
    "    def overloaded(self, x, y=None):\n"
    '        """overloaded(self, x)\n'
    "        overloaded(self, x, y)\n"
    "\n"
    '        Several signatures."""\n'
    "\n"
    "cdef class Derived(Base):\n"
    "    def area(self):\n"
    "        pass\n"
    "    def extra(self):\n"
    '        """Extra."""\n'
    "\n"
    "class Plain(Exception):\n"
    '    """Plain."""\n'
    "\n"
    "class Bare:\n"
    '    """Bare."""\n'
)
ZOO = {"zoo.pyx": ZOO_PYX}


@dataclass
class _Object:
    """One rendered Cython object: its signatures, anchor, parent, and body text."""

    name: str = ""
    parent: str | None = None
    anchor: str = ""
    signatures: list[str] = field(default_factory=list)
    body: str = ""


class _CythonTree(HTMLParser):
    """Collect rendered Cython objects and how they nest."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.objects: list[_Object] = []
        self._stack: list[tuple[_Object, int]] = []
        self._depth = 0
        self._signature: list[str] | None = None
        self._in_headerlink = False
        self._body_depth: list[int] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if tag == "dl":
            self._depth += 1
            if "cython" in classes:
                parent = self._stack[-1][0].name if self._stack else None
                item = _Object(parent=parent)
                self.objects.append(item)
                self._stack.append((item, self._depth))
        elif tag == "dt" and "sig-object" in classes and "cython" in classes:
            self._signature = []
            if self._stack and not self._stack[-1][0].anchor:
                self._stack[-1][0].anchor = attributes.get("id") or ""
        elif tag == "a" and "headerlink" in classes:
            self._in_headerlink = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "dl":
            if self._stack and self._stack[-1][1] == self._depth:
                self._stack.pop()
            self._depth -= 1
        elif tag == "dt" and self._signature is not None and self._stack:
            text = " ".join("".join(self._signature).split())
            item = self._stack[-1][0]
            item.signatures.append(text)
            if not item.name:
                item.name = re.sub(r"\(.*", "", text).split()[-1]
            self._signature = None
        elif tag == "a":
            self._in_headerlink = False

    def handle_data(self, data: str) -> None:
        if self._in_headerlink:
            return
        if self._signature is not None:
            self._signature.append(data)
        for item, _ in self._stack:
            item.body += data


def _tree(project: Path, page: str = "index.html") -> dict[str, _Object]:
    parser = _CythonTree()
    parser.feed((project / "_build" / "html-1" / page).read_text(encoding="utf-8"))
    return {item.name: item for item in parser.objects}


def _page(directive: str, options: str = "", content: str = "") -> str:
    text = f"API\n===\n\n{directive}\n{options}"
    if content:
        text += "\n" + content
    return text


def _build(
    make_sphinx_project,
    page: str,
    *,
    conf_extra: str = "",
    files: dict[str, str] | None = None,
    include_files: dict[str, str] | None = None,
    page_name: str = "index.rst",
    warning_is_error: bool = True,
    **kwargs,
):
    project = make_sphinx_project(
        cython_files=files or ZOO,
        include_files=include_files,
        pages={page_name: page},
        conf_extra=conf_extra,
        **kwargs,
    )
    return project, build_sphinx(project, warning_is_error=warning_is_error)


def _output(result) -> str:
    return result.stdout + result.stderr


def _warnings(result, text: str) -> list[str]:
    return [
        line for line in _output(result).splitlines() if "WARNING" in line and text in line
    ]


# --- Nesting -------------------------------------------------------------------------


@pytest.mark.parametrize("page_name", ["index.rst", "index.md"])
def test_autocython_nests_members_inside_their_class(
    make_sphinx_project, page_name: str
) -> None:
    if page_name.endswith(".md"):
        pytest.importorskip("myst_parser")
        page = "# API\n\n```{autocython} zoo\n:members:\n:undoc-members:\n```\n"
        extensions = ["myst_parser"]
    else:
        page = _page(".. autocython:: zoo", "   :members:\n   :undoc-members:\n")
        extensions = []
    project, result = _build(
        make_sphinx_project, page, page_name=page_name, extensions=extensions
    )
    assert_sphinx_success(result)

    tree = _tree(project)
    assert tree["zoo.Base.area"].parent == "zoo.Base"
    assert tree["zoo.Derived.extra"].parent == "zoo.Derived"
    assert tree["zoo.Base"].parent is None
    assert tree["zoo.Bare"].parent is None


def test_autoclass_nests_members_after_its_docstring_and_content(
    make_sphinx_project,
) -> None:
    page = _page(
        ".. cython:autoclass:: zoo.Base",
        "   :members:\n",
        "   Directive text.\n",
    )
    project, result = _build(make_sphinx_project, page)
    assert_sphinx_success(result)

    tree = _tree(project)
    assert tree["zoo.Base.area"].parent == "zoo.Base"
    body = tree["zoo.Base"].body
    assert body.index("Base class.") < body.index("Directive text.")
    assert body.index("Directive text.") < body.index("zoo.Base.area")


def test_automethod_stays_top_level_with_the_nested_anchor(make_sphinx_project) -> None:
    nested_project, nested = _build(
        make_sphinx_project, _page(".. autocython:: zoo", "   :members:\n")
    )
    assert_sphinx_success(nested)
    nested_anchor = _tree(nested_project)["zoo.Base.area"].anchor

    project, result = _build(
        make_sphinx_project, _page(".. cython:automethod:: zoo.Base.area")
    )
    assert_sphinx_success(result)

    method = _tree(project)["zoo.Base.area"]
    assert method.parent is None
    assert method.anchor == nested_anchor


# --- Bases line and inheritance ------------------------------------------------------


_BASES_HANDLER = """
def _bases(app, name, obj, options, bases):
    if name == "zoo.Bare":
        bases[:] = [f"Mixin{int(obj is None)}{int(bool(options.show_inheritance))}"]


def setup(app):
    app.connect("cython-process-bases", _bases)
"""


def _bases_html(html: str, anchor: str) -> str:
    """Return the HTML of the Bases paragraph that opens the body of ``anchor``."""
    match = re.search(
        rf'<dt[^>]*id="{anchor}".*?</dt>\s*<dd>\s*<p>Bases: (.*?)</p>', html, re.S
    )
    assert match, f"No Bases line for {anchor}"
    return match.group(1)


def test_show_inheritance_renders_bases_through_the_event(make_sphinx_project) -> None:
    page = _page(
        ".. autocython:: zoo",
        "   :members: Base, Derived, Plain, Bare\n   :show-inheritance:\n",
    )
    project, result = _build(make_sphinx_project, page, conf_extra=_BASES_HANDLER)
    assert_sphinx_success(result)

    html = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    tree = _tree(project)
    derived = _bases_html(html, tree["zoo.Derived"].anchor)
    assert 'class="reference internal"' in derived
    assert f'href="#{tree["zoo.Base"].anchor}"' in derived
    assert "py-class" in _bases_html(html, tree["zoo.Plain"].anchor)
    assert "Exception" in _bases_html(html, tree["zoo.Plain"].anchor)
    assert "Mixin11" in _bases_html(html, tree["zoo.Bare"].anchor)
    body = tree["zoo.Derived"].body
    assert body.index("Bases:") < body.index("zoo.Derived.extra")


def test_show_inheritance_from_autodoc_default_options(make_sphinx_project) -> None:
    page = _page(".. autocython:: zoo", "   :members: Bare\n")
    project, result = _build(
        make_sphinx_project,
        page,
        conf_extra="autodoc_default_options = {'show-inheritance': True}\n",
    )
    assert_sphinx_success(result)

    assert "Bases: object" in _tree(project)["zoo.Bare"].body


def test_inherited_members_render_under_the_subclass(make_sphinx_project) -> None:
    page = _page(
        ".. cython:autoclass:: zoo.Derived",
        "   :members:\n   :inherited-members:\n",
    )
    project, result = _build(make_sphinx_project, page)
    assert_sphinx_success(result)

    tree = _tree(project)
    assert tree["zoo.Derived.described"].parent == "zoo.Derived"
    assert "Described." in tree["zoo.Derived.described"].body
    assert "Base area." in tree["zoo.Derived.area"].body


def test_unresolved_base_warns_once_with_inherited_members(make_sphinx_project) -> None:
    # A builtin base such as Exception has no Cython members and never warns.
    files = {
        "zoo.pyx": (
            "import collections\n"
            "\n"
            "class Plain(collections.OrderedDict, Exception):\n"
            '    """Plain."""\n'
        )
    }
    page = _page(".. autocython:: zoo", "   :members: Plain\n   :inherited-members:\n")
    _, result = _build(make_sphinx_project, page, files=files, warning_is_error=False)

    warnings = _warnings(result, "zoo.Plain")
    assert len(warnings) == 1, _output(result)
    assert "collections.OrderedDict" in warnings[0]
    assert "Exception" not in warnings[0]
    assert "index.rst" in warnings[0]


def test_docstring_inheritance_can_be_disabled(make_sphinx_project) -> None:
    page = _page(".. cython:autoclass:: zoo.Derived", "   :members:\n   :undoc-members:\n")
    project, result = _build(
        make_sphinx_project, page, conf_extra="cython_inherit_docstrings = False\n"
    )
    assert_sphinx_success(result)

    assert "Base area." not in _tree(project)["zoo.Derived.area"].body


def test_markup_error_in_an_inherited_docstring_is_located_in_the_base(
    make_sphinx_project,
) -> None:
    files = {
        "circle.pyx": (
            "from geometry cimport Shape\n"
            "\n"
            "cdef class Circle(Shape):\n"
            "    def outline(self):\n"
            "        pass\n"
        )
    }
    include = {
        "geometry.pxd": "cdef class Shape:\n    pass\n",
        "geometry.pyx": (
            "cdef class Shape:\n"
            '    """Shape."""\n'
            "\n"
            "    def outline(self):\n"
            '        """Bad `markup."""\n'
        ),
    }
    page = _page(".. autocython:: circle", "   :members:\n")
    project, result = _build(
        make_sphinx_project,
        page,
        files=files,
        include_files=include,
        warning_is_error=False,
    )

    warnings = _warnings(result, "start-string without end-string")
    assert warnings, _output(result)
    expected = f"{(project / 'include' / 'geometry.pyx').resolve()}:5"
    assert all(expected in line for line in warnings), warnings


# --- Class signature and class docstring ---------------------------------------------


def test_mixed_class_signature_shows_constructor_parameters(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project, _page(".. cython:autoclass:: zoo.Base")
    )
    assert_sphinx_success(result)

    assert _tree(project)["zoo.Base"].signatures == ["cdef class zoo.Base(width, height=1)"]


@pytest.mark.parametrize(
    "conf_extra",
    ["cython_class_signature = 'separated'\n", "autodoc_class_signature = 'separated'\n"],
)
def test_separated_class_signature_renders_the_constructor_as_a_member(
    make_sphinx_project, conf_extra: str
) -> None:
    mixed_project, mixed = _build(
        make_sphinx_project, _page(".. cython:autoclass:: zoo.Base")
    )
    assert_sphinx_success(mixed)
    mixed_anchor = _tree(mixed_project)["zoo.Base"].anchor

    page = _page(".. cython:autoclass:: zoo.Base", "   :members:\n")
    project, result = _build(make_sphinx_project, page, conf_extra=conf_extra)
    assert_sphinx_success(result)

    tree = _tree(project)
    assert tree["zoo.Base"].signatures == ["cdef class zoo.Base"]
    assert tree["zoo.Base.__init__"].parent == "zoo.Base"
    assert tree["zoo.Base"].anchor == mixed_anchor


def test_class_doc_from_init_and_class_content_both(make_sphinx_project) -> None:
    page = _page(".. cython:autoclass:: zoo.Base", "   :class-doc-from: init\n")
    project, result = _build(make_sphinx_project, page)
    assert_sphinx_success(result)
    body = _tree(project)["zoo.Base"].body
    assert "Create a base." in body
    assert "Base class." not in body

    page = _page(".. autocython:: zoo", "   :members: Base\n")
    project, result = _build(
        make_sphinx_project, page, conf_extra="cython_class_content = 'both'\n"
    )
    assert_sphinx_success(result)
    body = _tree(project)["zoo.Base"].body
    assert body.index("Base class.") < body.index("Create a base.")


def test_class_doc_from_is_rejected_on_autocython(make_sphinx_project) -> None:
    page = _page(".. autocython:: zoo", "   :members: Base\n   :class-doc-from: init\n")
    _, result = _build(make_sphinx_project, page, warning_is_error=False)

    assert 'unknown option: "class-doc-from"' in _output(result)


@pytest.mark.parametrize(
    "name", ["cython_class_signature", "cython_class_content", "cython_docstring_signature"]
)
def test_invalid_class_config_values_warn_at_conf_py(make_sphinx_project, name: str) -> None:
    project, result = _build(
        make_sphinx_project,
        _page(".. cython:autoclass:: zoo.Bare"),
        conf_extra=f"{name} = 'bogus'\n",
        warning_is_error=False,
    )

    warnings = _warnings(result, name)
    assert len(warnings) == 1, _output(result)
    assert f"{project / 'conf.py'}:" in warnings[0]


# --- Docstring signatures ------------------------------------------------------------


def test_docstring_signatures_replace_the_declared_signature(make_sphinx_project) -> None:
    page = _page(
        ".. cython:autoclass:: zoo.Base",
        "   :members: described, overloaded\n",
        "   See :cython:func:`zoo.Base.overloaded`.\n",
    )
    project, result = _build(make_sphinx_project, page)
    assert_sphinx_success(result)

    tree = _tree(project)
    described = tree["zoo.Base.described"]
    assert described.signatures == ["def zoo.Base.described(self, x: int) -> int"]
    assert "described(self" not in described.body.replace(described.signatures[0], "")
    overloaded = tree["zoo.Base.overloaded"]
    assert overloaded.signatures == [
        "def zoo.Base.overloaded(self, x)",
        "def zoo.Base.overloaded(self, x, y)",
    ]
    html = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    assert f'class="reference internal" href="#{overloaded.anchor}"' in html

    off_project, off = _build(
        make_sphinx_project, page, conf_extra="cython_docstring_signature = False\n"
    )
    assert_sphinx_success(off)
    off_tree = _tree(off_project)
    assert off_tree["zoo.Base.described"].signatures == ["def zoo.Base.described(self, x)"]
    assert "described(self, x: int) -> int" in off_tree["zoo.Base.described"].body
    assert off_tree["zoo.Base.described"].anchor == described.anchor
    assert off_tree["zoo.Base.overloaded"].anchor == overloaded.anchor


# --- Review fixes --------------------------------------------------------------------

PRIVATE_BASE_PYX = (
    "class _Base:\n"
    '    """Private base."""\n'
    "\n"
    "class Pub(_Base):\n"
    '    """Public class."""\n'
)


def test_bases_line_shows_an_undocumented_base_as_text_without_a_warning(
    make_sphinx_project,
) -> None:
    page = _page(".. autocython:: zoo", "   :members:\n   :show-inheritance:\n")
    project, result = _build(
        make_sphinx_project, page, files={"zoo.pyx": PRIVATE_BASE_PYX}
    )
    assert_sphinx_success(result)

    html = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    bases = _bases_html(html, _tree(project)["zoo.Pub"].anchor)
    assert "zoo._Base" in bases
    assert "href" not in bases


def test_unresolved_base_warns_only_for_rendered_classes(make_sphinx_project) -> None:
    files = {
        "zoo.pyx": (
            "import collections\n"
            "\n"
            "class Shown(collections.OrderedDict):\n"
            '    """Documented."""\n'
            "\n"
            "class Hidden(collections.Counter):\n"
            "    pass\n"
            "\n"
            "class _Private(collections.deque):\n"
            '    """Private but documented."""\n'
            "\n"
            "class Skipped(collections.ChainMap):\n"
            '    """Skipped by a handler."""\n'
        )
    }
    conf = (
        "def _skip(app, what, name, obj, skip, options):\n"
        "    return True if name == 'Skipped' else None\n"
        "\n"
        "def setup(app):\n"
        "    app.connect('cython-skip-member', _skip)\n"
    )
    page = _page(".. autocython:: zoo", "   :members:\n   :inherited-members:\n")
    _, result = _build(
        make_sphinx_project, page, files=files, conf_extra=conf, warning_is_error=False
    )

    warnings = _warnings(result, "Cannot document the members inherited")
    assert len(warnings) == 1, _output(result)
    assert "zoo.Shown" in warnings[0]


BOX_PYX = (
    "cdef class Box:\n"
    '    """Box(width, height=1)\n'
    "\n"
    '    A box."""\n'
    "    def __init__(self, w, h):\n"
    "        pass\n"
)


def test_class_docstring_signature_replaces_the_constructor_parameters(
    make_sphinx_project,
) -> None:
    project, result = _build(
        make_sphinx_project,
        _page(".. cython:autoclass:: zoo.Box"),
        files={"zoo.pyx": BOX_PYX},
    )
    assert_sphinx_success(result)

    box = _tree(project)["zoo.Box"]
    assert box.signatures == ["cdef class zoo.Box(width, height=1)"]
    # The body text includes the signature; the docstring line itself is gone.
    assert box.body.count("Box(width") == 1
    assert "A box." in box.body


def test_separated_class_signature_keeps_the_class_docstring_signature_line(
    make_sphinx_project,
) -> None:
    project, result = _build(
        make_sphinx_project,
        _page(".. cython:autoclass:: zoo.Box"),
        files={"zoo.pyx": BOX_PYX},
        conf_extra="cython_class_signature = 'separated'\n",
    )
    assert_sphinx_success(result)

    box = _tree(project)["zoo.Box"]
    assert box.signatures == ["cdef class zoo.Box"]
    assert "Box(width, height=1)" in box.body


def test_markup_error_in_an_inherited_constructor_docstring_is_located_in_the_base(
    make_sphinx_project,
) -> None:
    files = {
        "circle.pyx": (
            "from geometry cimport Shape\n"
            "\n"
            "cdef class Circle(Shape):\n"
            '    """Circle."""\n'
            "    def __init__(self):\n"
            "        pass\n"
        )
    }
    include = {
        "geometry.pxd": "cdef class Shape:\n    pass\n",
        "geometry.pyx": (
            "cdef class Shape:\n"
            '    """Shape."""\n'
            "\n"
            "    def __init__(self):\n"
            '        """Bad `markup."""\n'
        ),
    }
    page = _page(".. cython:autoclass:: circle.Circle", "   :class-doc-from: init\n")
    project, result = _build(
        make_sphinx_project,
        page,
        files=files,
        include_files=include,
        warning_is_error=False,
    )

    warnings = _warnings(result, "start-string without end-string")
    assert warnings, _output(result)
    expected = f"{(project / 'include' / 'geometry.pyx').resolve()}:5"
    assert all(expected in line for line in warnings), warnings


def test_automethod_documents_an_inherited_method(make_sphinx_project) -> None:
    project, result = _build(
        make_sphinx_project, _page(".. cython:automethod:: zoo.Derived.described")
    )
    assert_sphinx_success(result)

    assert "Described." in _tree(project)["zoo.Derived.described"].body


def test_undocumented_base_warns_in_nitpicky_mode_like_py_class(make_sphinx_project) -> None:
    page = _page(".. autocython:: zoo", "   :members:\n   :show-inheritance:\n")
    _, result = _build(
        make_sphinx_project,
        page,
        files={"zoo.pyx": PRIVATE_BASE_PYX},
        conf_extra="nitpicky = True\n",
        warning_is_error=False,
    )

    warnings = _warnings(result, "zoo._Base")
    assert len(warnings) == 1, _output(result)
    assert "cython:base" in warnings[0]


def test_bases_line_links_a_documented_base_in_a_myst_page(make_sphinx_project) -> None:
    pytest.importorskip("myst_parser")
    page = "# API\n\n```{autocython} zoo\n:members: Base, Derived\n:show-inheritance:\n```\n"
    project, result = _build(
        make_sphinx_project, page, page_name="index.md", extensions=["myst_parser"]
    )
    assert_sphinx_success(result)

    tree = _tree(project)
    html = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    derived = _bases_html(html, tree["zoo.Derived"].anchor)
    assert f'class="reference internal" href="#{tree["zoo.Base"].anchor}"' in derived


def test_class_doc_from_both_locates_an_inherited_constructor_docstring_in_the_base(
    make_sphinx_project,
) -> None:
    files = {
        "circle.pyx": (
            "from geometry cimport Shape\n"
            "\n"
            "cdef class Circle(Shape):\n"
            '    """Circle."""\n'
            "    def __init__(self):\n"
            "        pass\n"
        )
    }
    include = {
        "geometry.pxd": "cdef class Shape:\n    pass\n",
        "geometry.pyx": (
            "cdef class Shape:\n"
            '    """Shape."""\n'
            "\n"
            "    def __init__(self):\n"
            '        """Bad `markup."""\n'
        ),
    }
    page = _page(".. cython:autoclass:: circle.Circle", "   :class-doc-from: both\n")
    project, result = _build(
        make_sphinx_project,
        page,
        files=files,
        include_files=include,
        warning_is_error=False,
    )

    warnings = _warnings(result, "start-string without end-string")
    assert warnings, _output(result)
    expected = f"{(project / 'include' / 'geometry.pyx').resolve()}:5"
    assert all(expected in line for line in warnings), warnings


# --- Cython internals ----------------------------------------------------------------

DEFAULTS_PYX = (
    '"""Defaults."""\n'
    "\n"
    "def f(x=[], *, y={}):\n"
    '    """F."""\n'
    "\n"
    "cdef class Box:\n"
    '    """Box."""\n'
    "    def m(self, a=[]):\n"
    '        """M."""\n'
)
DEFAULTS_PXD = 'cdef class Box:\n    pass\n'


@pytest.mark.parametrize(
    "files",
    [
        {"defaults.pyx": DEFAULTS_PYX},
        {"defaults.pyx": DEFAULTS_PYX, "defaults.pxd": DEFAULTS_PXD},
    ],
    ids=["pyx", "pxd-and-pyx"],
)
def test_cython_defaults_classes_are_not_rendered(make_sphinx_project, files) -> None:
    page = _page(
        ".. autocython:: defaults",
        "   :members:\n   :private-members:\n   :undoc-members:\n",
    )

    project, result = _build(make_sphinx_project, page, files=files)

    assert result.returncode == 0, _output(result)
    objects = _tree(project)
    assert {"defaults.f", "defaults.Box", "defaults.Box.m"} <= set(objects)
    html = project / "_build" / "html-1"
    for name in ("index.html", "genindex.html"):
        assert "__pyx_defaults" not in (html / name).read_text(encoding="utf-8"), name
