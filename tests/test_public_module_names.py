"""cython_module_aliases: modules documented under their public names."""

from __future__ import annotations

import json
import re
from pathlib import Path

from support import (
    assert_sphinx_success,
    build_sphinx,
    cython_signature_links,
    cython_signatures,
    read_inventory,
)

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
EXCEPTIONS_PYX = 'class Error(Exception):\n    """An error."""\n'
USER_PYX = (
    "from pkg._impl cimport Connection\n\ndef use(Connection c):\n"
    '    """Use it."""\n'
)

CYTHON_FILES = {
    "pkg/_impl.pxd": IMPL_PXD,
    "pkg/_impl.pyx": IMPL_PYX,
    "pkg/exceptions.pyx": EXCEPTIONS_PYX,
    "user.pyx": USER_PYX,
}

ALIASES = '{"pkg._impl": "pkg"}'
BOTH_ALIASES = '{"pkg._impl": "pkg", "pkg.exceptions": "pkg"}'
MODULE = ".. autocython:: pkg._impl\n   :members:\n   :show-inheritance:\n"
REFS = (
    "\n"
    "- :cython:func:`pkg._impl.connect`\n"
    "- :cython:type:`pkg._impl.Connection`\n"
    "- :cython:mod:`pkg._impl`\n"
)

RECORDER = """
import json
import pathlib

EVENT_LOG = pathlib.Path(__file__).parent / "events.jsonl"


def record(event, **data):
    with EVENT_LOG.open("a", encoding="utf-8") as log:
        log.write(json.dumps({"event": event, **data}) + "\\n")


def on_signature(app, what, name, obj, options, signature):
    record("cython-process-signature", what=what, name=name)


def on_docstring(app, what, name, obj, options, lines):
    record("cython-process-docstring", what=what, name=name)


def setup(app):
    app.connect("cython-process-signature", on_signature)
    app.connect("cython-process-docstring", on_docstring)
"""

_LINK = re.compile(r'<a class="reference internal" href="([^"]*)"[^>]*>(.*?)</a>', re.DOTALL)
_SIGNATURE_ID = re.compile(
    r'<dt class="sig sig-object cython"[^>]*\bid="([^"]+)"[^>]*>(.*?)</dt>', re.DOTALL
)


def _build(
    make_sphinx_project,
    body: str,
    *,
    aliases: str = ALIASES,
    extra: str = "",
    warning_is_error: bool = True,
    workers: int = 1,
) -> tuple[Path, str, str]:
    project = make_sphinx_project(
        cython_files=CYTHON_FILES,
        pages={"index.rst": "API\n===\n\n" + body},
        conf_extra=f"cython_module_aliases = {aliases}\n{extra}",
    )
    result = build_sphinx(project, workers=workers, warning_is_error=warning_is_error)
    if warning_is_error:
        assert_sphinx_success(result)
    page = project / "_build" / f"html-{workers}" / "index.html"
    html = page.read_text(encoding="utf-8") if page.exists() else ""
    return project, html, result.stdout + result.stderr


def _text(fragment: str) -> str:
    return re.sub(r"<[^>]+>", "", fragment).strip()


def _reference_links(html: str) -> dict[str, str]:
    """Map the text of each reference outside signatures to its ``href``."""
    body = re.sub(r'<dt class="sig sig-object cython".*?</dt>', "", html, flags=re.S)
    return {
        _text(inner).removesuffix("()"): href
        for href, inner in _LINK.findall(body)
        if "headerlink" not in inner
    }


def _anchor(html: str, name: str) -> str:
    for anchor, signature in _SIGNATURE_ID.findall(html):
        text = _text(signature).rstrip("¶ ")
        if text.split("(")[0].split()[-1] == name:
            return anchor
    raise AssertionError(f"No signature for {name}")


def test_module_is_documented_under_its_public_name(make_sphinx_project) -> None:
    _, html, _ = _build(make_sphinx_project, MODULE)

    signatures = cython_signatures(html)
    assert "cdef class pkg.Connection" in signatures
    assert "cpdef pkg.Connection.close()" in signatures
    assert "def pkg.connect(Connection other=None)" in signatures
    assert not any("_impl" in signature for signature in signatures)


def test_private_names_still_resolve(make_sphinx_project) -> None:
    _, html, _ = _build(make_sphinx_project, MODULE + REFS)

    links = _reference_links(html)
    assert links["pkg._impl.connect"] == f"#{_anchor(html, 'pkg.connect')}"
    assert links["pkg._impl.Connection"] == f"#{_anchor(html, 'pkg.Connection')}"
    assert links["pkg._impl"].startswith("#cython-module-")


def test_inventory_lists_public_names_and_aliases(make_sphinx_project) -> None:
    project, _, _ = _build(make_sphinx_project, MODULE)

    inventory = read_inventory(project / "_build" / "html-1" / "objects.inv")
    for name in ("pkg.connect", "pkg._impl.connect", "pkg.Connection.close"):
        assert inventory[name] == "cython:function"
    assert inventory["pkg"] == "cython:module"
    assert inventory["pkg._impl"] == "cython:module"


def test_bases_line_uses_the_public_name(make_sphinx_project) -> None:
    _, html, _ = _build(make_sphinx_project, MODULE)

    anchor = _anchor(html, "pkg.Connection")
    bases = re.search(
        rf'<dt[^>]*id="{anchor}".*?</dt>\s*<dd>\s*<p>Bases: (.*?)</p>', html, re.S
    )
    assert bases is not None
    assert _text(bases.group(1)) == "pkg.Base"
    assert f'href="#{_anchor(html, "pkg.Base")}"' in bases.group(1)


def test_type_links_in_signatures_use_public_targets(make_sphinx_project) -> None:
    _, html, _ = _build(
        make_sphinx_project, MODULE + "\n.. autocython:: user\n   :members:\n"
    )

    links = cython_signature_links(html)
    assert ("Connection", "pkg.Connection") in links[
        "def pkg.connect(Connection other=None)"
    ]
    use = links["def user.use(Connection c)"]
    assert [text for text, _ in use] == ["Connection"]
    connection = _anchor(html, "pkg.Connection")
    signature = next(
        fragment
        for fragment in re.findall(r'<dt class="sig sig-object cython".*?</dt>', html, re.S)
        if "user.use" in _text(fragment)
    )
    assert f'href="#{connection}"' in signature


def test_events_receive_public_names(make_sphinx_project) -> None:
    project, _, _ = _build(make_sphinx_project, MODULE, extra=RECORDER)

    records = [
        json.loads(line)
        for line in (project / "events.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    signatures = {r["name"] for r in records if r["event"] == "cython-process-signature"}
    docstrings = {
        (r["what"], r["name"]) for r in records if r["event"] == "cython-process-docstring"
    }
    assert "pkg.connect" in signatures
    assert "pkg.Connection.close" in signatures
    assert not any("_impl" in name for name in signatures)
    assert ("module", "pkg") in docstrings


def test_source_links_keep_the_source_page(make_sphinx_project) -> None:
    project, html, _ = _build(
        make_sphinx_project, MODULE, extra="cython_viewcode = True\n"
    )

    assert 'href="_cython_modules/pkg/_impl.pyx.html#pkg.connect"' in html
    source_page = project / "_build" / "html-1" / "_cython_modules" / "pkg" / "_impl.pyx.html"
    assert 'id="pkg.connect"' in source_page.read_text(encoding="utf-8")


def test_two_modules_share_one_public_module(make_sphinx_project) -> None:
    body = MODULE + "\n.. autocython:: pkg.exceptions\n   :members:\n" + (
        "\n:cython:exc:`pkg.exceptions.Error`\n"
    )
    project, html, output = _build(make_sphinx_project, body, aliases=BOTH_ALIASES)

    signatures = cython_signatures(html)
    assert "def pkg.connect(Connection other=None)" in signatures
    assert any(signature.endswith("pkg.Error") for signature in signatures)
    assert "Duplicate Cython target" not in output
    links = _reference_links(html)
    assert links["pkg.exceptions.Error"] == f"#{_anchor(html, 'pkg.Error')}"
    inventory = read_inventory(project / "_build" / "html-1" / "objects.inv")
    assert inventory["pkg.exceptions"] == "cython:module"


def test_object_directives_accept_public_names(make_sphinx_project) -> None:
    body = (
        ".. cython:autofunction:: pkg.connect\n"
        "\n"
        ".. cython:autoclass:: Connection\n"
        "   :module: pkg\n"
    )
    _, html, _ = _build(make_sphinx_project, body)

    signatures = cython_signatures(html)
    assert "def pkg.connect(Connection other=None)" in signatures
    assert "cdef class pkg.Connection" in signatures


def test_object_directives_accept_source_names(make_sphinx_project) -> None:
    _, html, _ = _build(make_sphinx_project, ".. cython:autofunction:: pkg._impl.connect\n")

    assert cython_signatures(html) == ["def pkg.connect(Connection other=None)"]


def test_ambiguous_public_object_picks_the_declaring_module(make_sphinx_project) -> None:
    _, html, _ = _build(
        make_sphinx_project,
        ".. cython:autoexception:: pkg.Error\n",
        aliases=BOTH_ALIASES,
    )

    signatures = cython_signatures(html)
    assert len(signatures) == 1
    assert signatures[0].endswith("pkg.Error")
    assert "An error." in html


def test_public_module_name_in_autocython_gives_a_hint(make_sphinx_project) -> None:
    _, _, output = _build(
        make_sphinx_project, ".. autocython:: pkg\n", warning_is_error=False
    )

    assert "No .pxd or .pyx source found for 'pkg'" in output
    assert (
        "pkg is the public name of pkg._impl in cython_module_aliases; "
        "document the source module instead." in output
    )


def test_without_aliases_nothing_changes(make_sphinx_project) -> None:
    project, html, _ = _build(make_sphinx_project, MODULE, aliases="{}")

    signatures = cython_signatures(html)
    assert "def pkg._impl.connect(Connection other=None)" in signatures
    inventory = read_inventory(project / "_build" / "html-1" / "objects.inv")
    assert "pkg._impl.connect" in inventory
    assert "pkg.connect" not in inventory
    assert "pkg" not in inventory


def test_parallel_build_matches_serial(make_sphinx_project) -> None:
    project, serial, _ = _build(make_sphinx_project, MODULE + REFS)
    result = build_sphinx(project, workers=2)
    assert_sphinx_success(result)
    parallel = (project / "_build" / "html-2" / "index.html").read_text(encoding="utf-8")

    assert cython_signatures(parallel) == cython_signatures(serial)
    assert _reference_links(parallel) == _reference_links(serial)


def test_short_signature_style(make_sphinx_project) -> None:
    _, html, _ = _build(
        make_sphinx_project, MODULE + REFS, extra='cython_signature_style = "short"\n'
    )

    signatures = cython_signatures(html)
    assert "def connect(Connection other=None)" in signatures
    assert "cpdef Connection.close()" in signatures
    links = _reference_links(html)
    assert links["pkg._impl.connect"].startswith("#cython-function-")


def test_module_alias_survives_a_rebuild_of_the_owning_page(make_sphinx_project) -> None:
    pages = {
        "index.rst": "API\n===\n\n.. toctree::\n\n   core\n   errors\n   refs\n",
        "core.rst": "Core\n====\n\n.. autocython:: pkg._impl\n   :members:\n",
        "errors.rst": "Errors\n======\n\n.. autocython:: pkg.exceptions\n   :members:\n",
        "refs.rst": "Refs\n====\n\n:cython:mod:`pkg.exceptions`\n",
    }
    project = make_sphinx_project(
        cython_files=CYTHON_FILES,
        pages=pages,
        conf_extra=f"cython_module_aliases = {BOTH_ALIASES}\n",
    )
    assert_sphinx_success(build_sphinx(project))
    # Pages are read in name order: core owns ``pkg``. Re-read it and the references,
    # but not the page whose ``:canonical:`` registered ``pkg.exceptions``.
    docs = project / "docs"
    (docs / "core.rst").write_text(pages["core.rst"] + "\nEdited.\n", encoding="utf-8")
    (docs / "refs.rst").write_text(pages["refs.rst"] + "\n", encoding="utf-8")

    result = build_sphinx(project)

    assert_sphinx_success(result)
    inventory = read_inventory(project / "_build" / "html-1" / "objects.inv")
    assert inventory["pkg.exceptions"] == "cython:module"
    refs = (project / "_build" / "html-1" / "refs.html").read_text(encoding="utf-8")
    assert 'href="core.html#cython-module-' in refs


def test_module_alias_goes_with_the_page_that_wrote_it(make_sphinx_project) -> None:
    pages = {
        "index.rst": "API\n===\n\n.. toctree::\n\n   core\n   errors\n   refs\n",
        "core.rst": "Core\n====\n\n.. autocython:: pkg._impl\n   :members:\n",
        "errors.rst": "Errors\n======\n\n.. autocython:: pkg.exceptions\n   :members:\n",
        "refs.rst": "Refs\n====\n\n:cython:mod:`pkg.exceptions`\n",
    }
    project = make_sphinx_project(
        cython_files=CYTHON_FILES,
        pages=pages,
        conf_extra=f"cython_module_aliases = {BOTH_ALIASES}\n",
    )
    assert_sphinx_success(build_sphinx(project))
    # The page that registered ``pkg.exceptions`` no longer documents that module.
    docs = project / "docs"
    (docs / "errors.rst").write_text("Errors\n======\n\nNothing here.\n", encoding="utf-8")
    (docs / "refs.rst").write_text(pages["refs.rst"] + "\n", encoding="utf-8")

    result = build_sphinx(project, warning_is_error=False)

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    inventory = read_inventory(project / "_build" / "html-1" / "objects.inv")
    assert "pkg.exceptions" not in inventory
    assert inventory["pkg"] == "cython:module"
    assert "Unresolved Cython mod cross-reference to 'pkg.exceptions'" in output
