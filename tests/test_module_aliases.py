"""cython_module_aliases: the alias map and the documentation rename."""

from __future__ import annotations

from types import SimpleNamespace

from support import assert_sphinx_success, build_sphinx

from cython_sphinx_plugin.services.cython_documentation_service import ALL, MemberOptions
from cython_sphinx_plugin.services.module_aliases import (
    apply_module_aliases,
    public_name,
    source_modules,
)

A = {"pkg._impl": "pkg"}

IMPL_PYX = (
    "cdef class Base:\n"
    "    def run(self): pass\n"
    "cdef class Connection(Base):\n"
    '    """A connection."""\n'
    "    def close(self): pass\n"
    "def connect(dsn):\n"
    "    return Connection()\n"
)

OPTIONS = MemberOptions(
    members=ALL,
    undoc_members=True,
    inherited_members=frozenset({"object"}),
    show_inheritance=True,
)


# --- The map -----------------------------------------------------------------------


def test_public_name_maps_the_module_and_its_members() -> None:
    assert public_name("pkg._impl", A) == "pkg"
    assert public_name("pkg._impl.Connection.close", A) == "pkg.Connection.close"


def test_public_name_matches_whole_components() -> None:
    assert public_name("pkg._implx.f", A) == "pkg._implx.f"
    assert public_name("other.f", A) == "other.f"


def test_longest_key_wins() -> None:
    aliases = {"pkg": "p", "pkg._impl": "pkg"}

    assert public_name("pkg._impl.f", aliases) == "pkg.f"
    assert public_name("pkg.g", aliases) == "p.g"


def test_mapping_is_one_step() -> None:
    assert public_name("a._x.f", {"a._x": "a.b", "a.b": "c"}) == "a.b.f"


def test_source_modules_reverses_the_map_in_config_order() -> None:
    aliases = {"pkg._impl": "pkg", "pkg.exceptions": "pkg"}

    assert source_modules("pkg", aliases) == ("pkg._impl", "pkg.exceptions")
    assert source_modules("pkg.sub", aliases) == ("pkg._impl.sub", "pkg.exceptions.sub")
    assert source_modules("other", aliases) == ()


# --- The rename --------------------------------------------------------------------


def _document(document_module):
    return document_module(
        {"pkg/_impl.pyx": IMPL_PYX}, module_name="pkg._impl", options=OPTIONS
    )


def test_rename_changes_module_and_declaration_names(document_module) -> None:
    renamed = apply_module_aliases(_document(document_module), A)

    assert renamed.module_name == "pkg"
    assert renamed.source_module_name == "pkg._impl"
    names = {declaration.qualified_name for declaration in renamed.declarations}
    assert {"pkg.Base", "pkg.Connection", "pkg.Connection.close", "pkg.connect"} <= names
    assert all(name.startswith("pkg.") and "_impl" not in name for name in names)
    for declaration in renamed.declarations:
        if declaration.member_parent is not None:
            assert declaration.member_parent.startswith("pkg.")
            assert "_impl" not in declaration.member_parent


def test_rename_maps_bases_inherited_and_keys(document_module) -> None:
    renamed = apply_module_aliases(_document(document_module), A)

    for mapping in (
        renamed.class_bases,
        renamed.class_members,
        renamed.class_mro,
        renamed.docstring_sources,
    ):
        assert all(key.startswith("pkg.") and "_impl" not in key for key, _ in mapping)
    bases = dict(renamed.class_bases)["pkg.Connection"]
    assert [base.name for base in bases] == ["pkg.Base"]
    assert bases[0].declaration is not None
    assert bases[0].declaration.qualified_name == "pkg.Base"
    for members in dict(renamed.class_members).values():
        assert all("_impl" not in member.qualified_name for member in members)
    inherited = [entry for entry in renamed.entries if entry.inherited_from is not None]
    assert inherited
    assert {entry.inherited_from for entry in inherited} == {"pkg.Base"}
    assert all("_impl" not in entry.declaration.qualified_name for entry in renamed.entries)


def test_rename_keeps_sources_and_signatures(document_module) -> None:
    result = _document(document_module)
    renamed = apply_module_aliases(result, A)

    assert renamed.sources == result.sources
    assert renamed.source_files == result.source_files
    assert [d.signature for d in renamed.declarations] == [
        d.signature for d in result.declarations
    ]


def test_without_matching_alias_the_result_is_unchanged(document_module) -> None:
    result = _document(document_module)

    assert apply_module_aliases(result, {}) is result
    assert apply_module_aliases(result, {"other": "x"}) is result
    assert result.source_module_name is None


# --- Sphinx configuration ----------------------------------------------------------

ALIASES_MESSAGE = "cython_module_aliases must map module names to module names; it is ignored."


def _build(make_sphinx_project, conf_extra: str, *, warning_is_error: bool = True):
    project = make_sphinx_project(
        cython_files={"pkg/_impl.pyx": IMPL_PYX},
        pages={"index.rst": "API\n===\n\n.. autocython:: pkg._impl\n   :members:\n"},
        conf_extra=conf_extra,
    )
    result = build_sphinx(project, warning_is_error=warning_is_error)
    if warning_is_error:
        assert_sphinx_success(result)
    return result.stdout + result.stderr


def test_invalid_module_aliases_warn_once(make_sphinx_project) -> None:
    output = _build(
        make_sphinx_project,
        'cython_module_aliases = {"pkg._impl": 3}\n',
        warning_is_error=False,
    )

    assert output.count(ALIASES_MESSAGE) == 1


def test_module_alias_names_must_be_dotted(make_sphinx_project) -> None:
    output = _build(
        make_sphinx_project,
        'cython_module_aliases = {"pkg._impl": "pkg-public"}\n',
        warning_is_error=False,
    )

    assert output.count(ALIASES_MESSAGE) == 1


def test_get_module_aliases_reads_a_valid_map(make_sphinx_project) -> None:
    from cython_sphinx_plugin.sphinx.config import get_module_aliases

    _build(make_sphinx_project, 'cython_module_aliases = {"pkg._impl": "pkg"}\n')

    def app(value):
        return SimpleNamespace(config=SimpleNamespace(cython_module_aliases=value))

    assert get_module_aliases(app({"pkg._impl": "pkg"})) == {"pkg._impl": "pkg"}
    assert get_module_aliases(app({"pkg._impl": "pkg", "same": "same"})) == {
        "pkg._impl": "pkg"
    }
    assert get_module_aliases(app({"pkg._impl": 3})) == {}
    assert get_module_aliases(app({"": "pkg"})) == {}
    assert get_module_aliases(app(["pkg"])) == {}
