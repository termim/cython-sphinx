"""cython:autosummary tables and stub pages with cython_module_aliases."""

from __future__ import annotations

import re
from pathlib import Path

from support import assert_sphinx_success, build_sphinx, cython_signatures

# No ``pkg/__init__.*``: ``pkg`` must not be a source module itself.
IMPL_PXD = "cdef class Base:\n    pass\ncdef class Connection(Base):\n    cpdef close(self)\n"
IMPL_PYX = (
    '"""The pkg implementation."""\n'
    "cdef class Base:\n"
    '    """A base."""\n'
    "cdef class Connection(Base):\n"
    '    """A connection."""\n'
    "    cpdef close(self):\n"
    '        """Close it."""\n'
    "def connect(Connection other=None):\n"
    '    """Connect."""\n'
    "    return Connection()\n"
)
EXCEPTIONS_PYX = '"""The pkg exceptions."""\nclass Error(Exception):\n    """An error."""\n'

CYTHON_FILES = {
    "pkg/_impl.pxd": IMPL_PXD,
    "pkg/_impl.pyx": IMPL_PYX,
    "pkg/exceptions.pyx": EXCEPTIONS_PYX,
}
BOTH_ALIASES = '{"pkg._impl": "pkg", "pkg.exceptions": "pkg"}'
DOCUMENT_BOTH = (
    ".. autocython:: pkg._impl\n   :members:\n\n"
    ".. autocython:: pkg.exceptions\n   :members:\n\n"
)

_LINK = re.compile(r'<a class="reference internal" href="([^"]*)"[^>]*>(.*?)</a>', re.DOTALL)
_SIGNATURE_ID = re.compile(
    r'<dt class="sig sig-object cython"[^>]*\bid="([^"]+)"[^>]*>(.*?)</dt>', re.DOTALL
)


def _table(names: list[str], options: str = "") -> str:
    return ".. cython:autosummary::\n" + options + "\n" + "".join(f"   {n}\n" for n in names)


def _project(make_sphinx_project, body: str, aliases: str = BOTH_ALIASES) -> Path:
    return make_sphinx_project(
        cython_files=CYTHON_FILES,
        pages={"index.rst": "API\n===\n\n" + body},
        conf_extra=f"cython_module_aliases = {aliases}\n",
    )


def _read(project: Path, page: str = "index.html") -> str:
    return (project / "_build" / "html-1" / page).read_text(encoding="utf-8")


def _stub(project: Path, name: str) -> Path:
    return project / "docs" / "generated" / f"{name}.rst"


def _text(fragment: str) -> str:
    return re.sub(r"<[^>]+>", "", fragment).strip()


def _rows(html: str) -> dict[str, str]:
    """Map the name shown in each autosummary row to its link."""
    rows: dict[str, str] = {}
    for table in re.findall(r'<table class="autosummary[^"]*">(.*?)</table>', html, re.S):
        for href, inner in _LINK.findall(table):
            rows[_text(inner).split("(")[0]] = href
    return rows


def _anchor(html: str, name: str) -> str:
    for anchor, signature in _SIGNATURE_ID.findall(html):
        text = _text(signature).rstrip("¶ ")
        if text.split("(")[0].split()[-1] == name:
            return anchor
    raise AssertionError(f"No signature for {name}")


def test_table_lists_public_names_from_public_input(make_sphinx_project) -> None:
    body = DOCUMENT_BOTH + ".. cython:currentmodule:: pkg\n\n" + _table(
        ["connect", "Connection", "Error"]
    )
    project = _project(make_sphinx_project, body)
    assert_sphinx_success(build_sphinx(project))

    html = _read(project)
    rows = _rows(html)
    assert set(rows) == {"connect", "Connection", "Error"}
    for shown, name in (
        ("connect", "pkg.connect"),
        ("Connection", "pkg.Connection"),
        ("Error", "pkg.Error"),
    ):
        assert rows[shown] == f"#{_anchor(html, name)}"


def test_table_accepts_source_names(make_sphinx_project) -> None:
    body = DOCUMENT_BOTH + _table(["pkg._impl.connect", "pkg.exceptions.Error"])
    project = _project(make_sphinx_project, body)
    assert_sphinx_success(build_sphinx(project))

    html = _read(project)
    rows = _rows(html)
    assert set(rows) == {"pkg.connect", "pkg.Error"}
    assert rows["pkg.connect"] == f"#{_anchor(html, 'pkg.connect')}"
    assert rows["pkg.Error"] == f"#{_anchor(html, 'pkg.Error')}"


def test_stub_pages_use_public_names(make_sphinx_project) -> None:
    body = _table(["pkg.connect", "pkg.Connection", "pkg._impl"], "   :toctree: generated\n")
    project = _project(make_sphinx_project, body)
    assert_sphinx_success(build_sphinx(project))

    for name in ("pkg.connect", "pkg.Connection", "pkg"):
        assert _stub(project, name).is_file(), name
    assert not _stub(project, "pkg._impl").exists()
    assert ".. cython:automodule:: pkg._impl" in _stub(project, "pkg").read_text(
        encoding="utf-8"
    )
    assert "def pkg.connect(Connection other=None)" in cython_signatures(
        _read(project, "generated/pkg.connect.html")
    )
    assert "cdef class pkg.Connection" in cython_signatures(
        _read(project, "generated/pkg.Connection.html")
    )
    module_rows = _rows(_read(project, "generated/pkg.html"))
    assert module_rows["connect"].startswith("pkg.connect.html#")
    assert module_rows["Connection"].startswith("pkg.Connection.html#")


def test_class_stub_lists_methods(make_sphinx_project) -> None:
    body = _table(["pkg.Connection"], "   :toctree: generated\n")
    project = _project(make_sphinx_project, body)
    assert_sphinx_success(build_sphinx(project))

    stub = _stub(project, "pkg.Connection").read_text(encoding="utf-8")
    assert ".. cython:currentmodule:: pkg" in stub
    assert "   ~Connection.close" in stub
    page = _read(project, "generated/pkg.Connection.html")
    assert "cdef class pkg.Connection" in cython_signatures(page)
    table = re.search(r'<table class="autosummary[^"]*">(.*?)</table>', page, re.S)
    assert table is not None
    assert "close" in _text(table.group(1))
    assert "Close it." in table.group(1)


def test_shared_public_module_writes_one_stub(make_sphinx_project) -> None:
    body = _table(["pkg._impl", "pkg.exceptions"], "   :toctree: generated\n")
    project = _project(make_sphinx_project, body)
    result = build_sphinx(project, warning_is_error=False)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    stubs = sorted(path.name for path in (project / "docs" / "generated").iterdir())
    assert stubs == ["pkg.rst"]
    assert ".. cython:automodule:: pkg._impl" in _stub(project, "pkg").read_text(
        encoding="utf-8"
    )
    warning = (
        "pkg._impl and pkg.exceptions are both documented as pkg; "
        "the stub page"
    )
    assert output.count(warning) == 1


def test_unaliased_tables_are_unchanged(make_sphinx_project) -> None:
    body = _table(["pkg._impl.connect"], "   :toctree: generated\n")
    project = _project(make_sphinx_project, body, aliases="{}")
    assert_sphinx_success(build_sphinx(project))

    assert _stub(project, "pkg._impl.connect").is_file()
    assert set(_rows(_read(project))) == {"pkg._impl.connect"}
    assert "def pkg._impl.connect(Connection other=None)" in cython_signatures(
        _read(project, "generated/pkg._impl.connect.html")
    )
