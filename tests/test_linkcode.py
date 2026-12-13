"""sphinx.ext.linkcode for Cython objects: module, name and source location."""

from __future__ import annotations

import html
import pickle
import re
import urllib.parse
from pathlib import Path
from unittest.mock import Mock

from docutils import nodes
from sphinx import addnodes

from support import assert_sphinx_success, build_sphinx

GEO_PYX = '''"""Geometry."""

cdef struct Point:
    double x
    double y

def norm(p,
         scale=1.0):
    """Norm."""
    return scale

cdef class Box:
    """Box."""

    cpdef double area(self):
        """Area."""
        return 0.0
'''
GEO_PXD = (
    "#: A pair.\n"
    "cdef struct Pair:\n"
    "    int a  #: A.\n"
    "    int b  #: B.\n"
    "\n"
    "cdef class Box:\n"
    "    cpdef double area(self)\n"
)
GEO_FILES = {"pkg/geo.pyx": GEO_PYX, "pkg/geo.pxd": GEO_PXD}
IMPL_PYX = (
    "cdef class Base:\n"
    "    def run(self): pass\n"
    "cdef class Connection(Base):\n"
    '    """A connection."""\n'
    "    def close(self): pass\n"
    "def connect(dsn):\n"
    "    return Connection()\n"
)
AUTOCYTHON = "Test\n====\n\n.. autocython:: pkg.geo\n   :members:\n"
LINKCODE = ["sphinx.ext.linkcode"]
RESOLVER = '''
def linkcode_resolve(domain, info):
    import urllib.parse

    return "https://example.invalid/?" + urllib.parse.urlencode({"domain": domain, **info})
'''
_HREF = re.compile(r'href="https://example\.invalid/\?([^"]*)"')


def _infos(project: Path, page: str = "index", output: str = "html-1") -> list[dict[str, str]]:
    text = (project / "_build" / output / f"{page}.html").read_text(encoding="utf-8")
    infos = []
    for query in _HREF.findall(text):
        values = urllib.parse.parse_qs(html.unescape(query), keep_blank_values=True)
        infos.append({key: value[0] for key, value in values.items()})
    return infos


def _by_fullname(infos: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    return {info["fullname"]: info for info in infos}


def _geo_project(make_sphinx_project, *, page: str = AUTOCYTHON, **options) -> Path:
    options.setdefault("extensions", LINKCODE)
    return make_sphinx_project(
        cython_files=GEO_FILES,
        pages={"index.rst": page},
        conf_extra=RESOLVER + options.pop("conf_extra", ""),
        **options,
    )


def _built_infos(project: Path) -> dict[str, dict[str, str]]:
    assert_sphinx_success(build_sphinx(project))
    return _by_fullname(_infos(project))


def test_generated_objects_pass_module_name_and_location(make_sphinx_project) -> None:
    project = _geo_project(make_sphinx_project)
    assert_sphinx_success(build_sphinx(project))
    infos = _infos(project)

    assert infos
    assert {info["domain"] for info in infos} == {"cython"}
    by_name = _by_fullname(infos)
    norm = by_name["norm"]
    assert norm["module"] == "pkg.geo"
    assert norm["source_file"] == "pkg/geo.pyx"
    assert norm["source_path"].endswith("/cython/pkg/geo.pyx")
    assert (norm["lineno"], norm["end_lineno"]) == ("7", "10")
    assert by_name["Box.area"]["lineno"] == "15"
    pair = by_name["Pair"]
    assert pair["module"] == "pkg.geo"
    assert pair["source_file"] == "pkg/geo.pxd"


def test_locations_match_source_records(make_sphinx_project) -> None:
    project = _geo_project(make_sphinx_project, conf_extra="cython_viewcode = True\n")
    by_name = _built_infos(project)
    pickled = project / "_build" / "doctrees-html-1" / "environment.pickle"
    with pickled.open("rb") as stream:
        environment = pickle.load(stream)

    records = environment.domaindata["cython"]["sources"].values()
    assert records
    for record in records:
        info = by_name[record.qualified_name.removeprefix("pkg.geo.")]
        assert (int(info["lineno"]), int(info["end_lineno"])) == record.lines
        assert info["source_path"] == record.path


def test_linkcode_without_source_pages(make_sphinx_project) -> None:
    project = _geo_project(make_sphinx_project)
    by_name = _built_infos(project)

    assert by_name["norm"]["source_file"] == "pkg/geo.pyx"
    assert by_name["norm"]["lineno"] == "7"
    page = (project / "_build" / "html-1" / "index.html").read_text(encoding="utf-8")
    assert "_cython_modules/" not in page
    assert not (project / "_build" / "html-1" / "_cython_modules").exists()


def test_no_linkcode_no_location_options(make_sphinx_project) -> None:
    project = _geo_project(make_sphinx_project, extensions=[])
    assert_sphinx_success(build_sphinx(project))
    doctree = project / "_build" / "doctrees-html-1" / "index.doctree"
    with doctree.open("rb") as stream:
        document: nodes.document = pickle.load(stream)

    signatures = list(document.findall(addnodes.desc_signature))
    assert signatures
    for signature in signatures:
        assert "lineno" not in signature.attributes
        assert "source_path" not in signature.attributes


def test_hand_written_directive_has_no_location(make_sphinx_project) -> None:
    page = (
        "Test\n====\n\n.. cython:module:: m\n\n"
        ".. cython:function:: def m.f(x)\n\n"
        ".. cython:function:: def other.g()\n"
    )
    by_name = _built_infos(_geo_project(make_sphinx_project, page=page))

    assert by_name["f"]["module"] == "m"
    assert by_name["f"]["source_file"] == ""
    assert by_name["f"]["lineno"] == ""
    assert by_name["other.g"]["module"] == "m"


def test_no_index_object_gets_a_link(make_sphinx_project) -> None:
    page = (
        "Test\n====\n\n.. cython:module:: m\n\n"
        ".. cython:function:: def m.h()\n   :no-index:\n"
    )
    by_name = _built_infos(_geo_project(make_sphinx_project, page=page))

    assert by_name["h"]["module"] == "m"


def test_single_object_directive_gets_a_link(make_sphinx_project) -> None:
    page = "Test\n====\n\n.. cython:autofunction:: pkg.geo.norm\n"
    by_name = _built_infos(_geo_project(make_sphinx_project, page=page))

    norm = by_name["pkg.geo.norm"]
    assert norm["module"] == ""
    assert norm["source_file"] == "pkg/geo.pyx"
    assert (norm["lineno"], norm["end_lineno"]) == ("7", "10")


def test_public_module_name_keeps_source_file(make_sphinx_project) -> None:
    project = make_sphinx_project(
        cython_files={"pkg/_impl.pyx": IMPL_PYX},
        pages={
            "index.rst": (
                "Test\n====\n\n.. autocython:: pkg._impl\n   :members:\n   :undoc-members:\n"
            )
        },
        extensions=LINKCODE,
        conf_extra=RESOLVER + 'cython_module_aliases = {"pkg._impl": "pkg"}\n',
    )
    by_name = _built_infos(project)

    assert by_name["connect"]["module"] == "pkg"
    assert by_name["connect"]["source_file"] == "pkg/_impl.pyx"


def test_cython_keys_registered() -> None:
    from sphinx.ext.linkcode import _DOMAIN_KEYS

    from cython_sphinx_plugin.sphinx.linkcode import LINKCODE_KEYS, register_linkcode

    register_linkcode(Mock())

    assert LINKCODE_KEYS == (
        "module",
        "fullname",
        "source_file",
        "source_path",
        "lineno",
        "end_lineno",
    )
    assert _DOMAIN_KEYS["cython"] == list(LINKCODE_KEYS)


def test_source_relative_name(tmp_path: Path) -> None:
    from cython_sphinx_plugin.sphinx.source_links import source_relative_name

    first = tmp_path / "first"
    second = tmp_path / "second"
    nested = first / "pkg" / "geo.pyx"

    assert source_relative_name(nested, (first,)) == "pkg/geo.pyx"
    assert source_relative_name(tmp_path / "other.pyx", (first, second)) is None
    assert source_relative_name(nested, (first, tmp_path)) == "pkg/geo.pyx"
    assert source_relative_name(nested, (tmp_path, first)) == "first/pkg/geo.pyx"


def test_parallel_build_has_the_same_links(make_sphinx_project) -> None:
    project = _geo_project(make_sphinx_project)
    serial = _built_infos(project)
    assert "norm" in serial
    assert_sphinx_success(build_sphinx(project, workers=2, output_name="parallel"))

    assert _by_fullname(_infos(project, output="parallel")) == serial
