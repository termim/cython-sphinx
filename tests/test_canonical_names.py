"""The ``:canonical:`` option: a second name that resolves to the documented object."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from support import assert_sphinx_success, build_sphinx, read_inventory

TOCTREE = ".. toctree::\n\n   refs\n\n"

INDEX_RST = (
    "API\n"
    "===\n"
    "\n"
    + TOCTREE
    + ".. cython:module:: pkg\n"
    "   :canonical: pkg._impl\n"
    "\n"
    ".. cython:class:: cdef class pkg.Connection\n"
    "   :canonical: pkg._impl.Connection\n"
    "\n"
    "   .. cython:function:: def pkg.Connection.close()\n"
    "      :canonical: pkg._impl.Connection.close\n"
    "\n"
    ".. cython:function:: def pkg.connect(dsn)\n"
    "   :canonical: pkg._impl.connect\n"
)

REFS_RST = (
    "Refs\n"
    "====\n"
    "\n"
    "- :cython:func:`pkg._impl.connect`\n"
    "- :cython:class:`pkg._impl.Connection`\n"
    "- :cython:func:`connect`\n"
    "- :cython:class:`Connection`\n"
    "- :cython:mod:`pkg._impl`\n"
    "- :cython:mod:`pkg`\n"
    "- :cython:func:`pkg._impl.Connection.close`\n"
    "- :cython:func:`pkg.Connection.close`\n"
    "- :any:`pkg._impl.connect`\n"
)

_SIGNATURE_ID = re.compile(
    r'<dt class="sig sig-object cython"[^>]*\bid="([^"]+)"[^>]*>(.*?)</dt>', re.DOTALL
)
_LINK = re.compile(r'<a class="reference internal" href="([^"]*)"[^>]*>(.*?)</a>', re.DOTALL)


def _text(fragment: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def _project(make_sphinx_project, index: str = INDEX_RST, **pages: str) -> Path:
    return make_sphinx_project(pages={"index.rst": index, "refs.rst": REFS_RST, **pages})


def _output(project: Path, output_name: str = "html-1") -> Path:
    return project / "_build" / output_name


def _anchors(page: Path) -> dict[str, str]:
    """Map each Cython signature's name to its anchor."""
    anchors: dict[str, str] = {}
    for anchor, signature in _SIGNATURE_ID.findall(page.read_text(encoding="utf-8")):
        text = _text(signature).rstrip("¶ ")
        name = text.split("(")[0].split()[-1]
        anchors[name] = anchor
    return anchors


def _links(page: Path) -> dict[str, set[str]]:
    """Map the text of each internal reference (without ``()``) to its targets."""
    links: dict[str, set[str]] = {}
    body = page.read_text(encoding="utf-8")
    for href, inner in _LINK.findall(body):
        links.setdefault(_text(inner).removesuffix("()"), set()).add(href)
    return links


def _assert_resolved(project: Path, output_name: str = "html-1") -> None:
    anchors = _anchors(_output(project, output_name) / "index.html")
    links = _links(_output(project, output_name) / "refs.html")
    connect = f"index.html#{anchors['pkg.connect']}"
    connection = f"index.html#{anchors['pkg.Connection']}"
    close = f"index.html#{anchors['pkg.Connection.close']}"

    assert links["pkg._impl.connect"] == {connect}
    assert links["connect"] == {connect}
    assert links["pkg._impl.Connection"] == {connection}
    assert links["Connection"] == {connection}
    assert links["pkg._impl.Connection.close"] == {close}
    assert links["pkg.Connection.close"] == {close}
    assert links["pkg._impl"] == links["pkg"]
    assert len(links["pkg"]) == 1


def test_canonical_names_resolve_to_the_documented_object(make_sphinx_project) -> None:
    project = _project(make_sphinx_project)
    assert_sphinx_success(build_sphinx(project))

    _assert_resolved(project)


def test_short_name_is_not_ambiguous_with_its_alias(make_sphinx_project) -> None:
    project = _project(make_sphinx_project)
    result = build_sphinx(project)

    assert_sphinx_success(result)
    assert "Ambiguous Cython" not in result.stdout + result.stderr


def test_module_index_lists_only_the_documented_module(make_sphinx_project) -> None:
    project = _project(make_sphinx_project)
    assert_sphinx_success(build_sphinx(project))

    index = (_output(project) / "cython-modindex.html").read_text(encoding="utf-8")
    assert ">pkg<" in index
    assert "pkg._impl" not in index


def test_inventory_keeps_aliases(make_sphinx_project) -> None:
    project = _project(make_sphinx_project)
    assert_sphinx_success(build_sphinx(project))

    inventory = read_inventory(_output(project) / "objects.inv")
    assert inventory["pkg.connect"] == "cython:function"
    assert inventory["pkg._impl.connect"] == "cython:function"
    assert inventory["pkg"] == "cython:module"
    assert inventory["pkg._impl"] == "cython:module"


def test_search_index_skips_aliases(make_sphinx_project) -> None:
    project = _project(make_sphinx_project)
    assert_sphinx_success(build_sphinx(project))

    text = (_output(project) / "searchindex.js").read_text(encoding="utf-8")
    data = json.loads(text[text.index("(") + 1 : text.rindex(")")])
    objects = data["objects"]
    names = {
        f"{prefix}.{entry[4]}" if prefix else entry[4]
        for prefix, entries in objects.items()
        for entry in entries
    }
    assert "pkg.connect" in names
    assert not any("_impl" in name for name in names)


def test_documented_name_wins_over_an_earlier_alias(make_sphinx_project) -> None:
    index = (
        "API\n===\n\n.. toctree::\n\n   other\n   real\n   refs\n\n"
        ".. cython:module:: placeholder\n"
    )
    project = make_sphinx_project(
        pages={
            "index.rst": index,
            "other.rst": (
                "Other\n=====\n\n.. cython:function:: def other.f()\n"
                "   :canonical: pkg.g\n"
            ),
            "real.rst": "Real\n====\n\n.. cython:function:: def pkg.g()\n",
            "refs.rst": "Refs\n====\n\n:cython:func:`pkg.g`\n",
        }
    )
    result = build_sphinx(project)

    assert_sphinx_success(result)
    assert "Duplicate Cython target" not in result.stdout + result.stderr
    anchors = _anchors(_output(project) / "real.html")
    assert _links(_output(project) / "refs.html")["pkg.g"] == {
        f"real.html#{anchors['pkg.g']}"
    }


def test_canonical_targets_survive_a_parallel_build(make_sphinx_project) -> None:
    project = _project(make_sphinx_project)
    assert_sphinx_success(build_sphinx(project, workers=2))

    _assert_resolved(project, "html-2")


def test_rebuild_after_removing_a_canonical_option_drops_the_alias(
    make_sphinx_project,
) -> None:
    project = _project(make_sphinx_project)
    assert_sphinx_success(build_sphinx(project))
    plain = "".join(
        line + "\n" for line in INDEX_RST.splitlines() if ":canonical:" not in line
    )
    (project / "docs" / "index.rst").write_text(plain, encoding="utf-8")
    # Sphinx rewrites only changed pages: change refs.rst so its links are resolved again.
    (project / "docs" / "refs.rst").write_text(REFS_RST + "\n", encoding="utf-8")

    result = build_sphinx(project, warning_is_error=False)

    assert result.returncode == 0, result.stdout + result.stderr
    links = _links(_output(project) / "refs.html")
    assert "pkg._impl.connect" not in links
    assert "pkg._impl" not in links
    assert "Unresolved Cython func cross-reference to 'pkg._impl.connect'" in (
        result.stdout + result.stderr
    )


def test_invalid_canonical_name_warns(make_sphinx_project) -> None:
    index = (
        "API\n===\n\n"
        ".. cython:function:: def pkg.f()\n   :canonical: pkg.1bad\n\n"
        ".. cython:module:: pkg\n   :canonical: pkg-impl\n"
    )
    project = make_sphinx_project(pages={"index.rst": index})
    result = build_sphinx(project, warning_is_error=False)
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    assert "Invalid Cython canonical name 'pkg.1bad'." in output
    assert "Invalid Cython canonical name 'pkg-impl'." in output
    inventory = read_inventory(_output(project) / "objects.inv")
    assert "pkg.f" in inventory
    cython_names = {name for name, role in inventory.items() if role.startswith("cython:")}
    assert cython_names == {"pkg", "pkg.f"}


def test_general_index_skips_aliases(make_sphinx_project) -> None:
    project = _project(make_sphinx_project)
    assert_sphinx_success(build_sphinx(project))

    index = (_output(project) / "genindex.html").read_text(encoding="utf-8")
    assert "pkg.connect" in index
    assert "pkg.Connection" in index
    assert "_impl" not in index
