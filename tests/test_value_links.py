"""Sphinx builds: data and field values that name a documented object link to it."""

from __future__ import annotations

from pathlib import Path

from support import (
    assert_sphinx_success,
    build_sphinx,
    cython_signature_links,
    cython_signatures,
)

from cython_sphinx_plugin.sphinx.domains import _SIGNATURE_VALUE_OBJECTS, CythonDomain

CONSTS_PAGE = """\
.. cython:module:: consts

.. cython:enumerator:: consts.SYBBINARY

.. cython:data:: consts.SQLBINARY = SYBBINARY

.. cython:class:: consts.Mode

.. cython:field:: consts.Mode.FAST = 1

.. cython:field:: consts.Mode.ALIAS = FAST

.. cython:data:: consts.DEFAULT_MODE = Mode.FAST

.. cython:class:: consts.Options

.. cython:field:: consts.Options.mode: Mode = Mode.FAST

.. cython:function:: def consts.on_event(event)

.. cython:data:: consts.HANDLER = on_event

.. cython:data:: consts.MISSING = UNDOCUMENTED

.. cython:data:: consts.NOTHING = None

.. cython:data:: consts.SELF = SELF

.. cython:data:: consts.TIMEOUT: float = 30.0
"""
PYX = '"""Values."""\n#: The limit.\nLIMIT = 10\n#: The default.\nDEFAULT = LIMIT\n'
MODULE_PAGE = "API\n===\n\n.. autocython:: pdata\n   :members:\n   :member-order: bysource\n"


def _project(make_sphinx_project, body: str, conf_extra: str = "") -> Path:
    return make_sphinx_project(
        pages={"index.rst": f"API\n===\n\n{body}"}, conf_extra=conf_extra
    )


def _html(project: Path, output_name: str = "html-1") -> str:
    return (project / "_build" / output_name / "index.html").read_text(encoding="utf-8")


def _links(make_sphinx_project, body: str) -> dict[str, list[tuple[str, str]]]:
    project = _project(make_sphinx_project, body)
    assert_sphinx_success(build_sphinx(project))
    return cython_signature_links(_html(project))


def _warnings(result) -> list[str]:
    return [line for line in (result.stdout + result.stderr).splitlines() if "WARNING" in line]


def _generated_links(make_sphinx_project, page: str) -> dict[str, list[tuple[str, str]]]:
    project = make_sphinx_project(cython_files={"pdata.pyx": PYX}, pages={"index.rst": page})
    assert_sphinx_success(build_sphinx(project))
    return cython_signature_links(_html(project))


def test_values_link_to_documented_objects(make_sphinx_project) -> None:
    links = _links(make_sphinx_project, CONSTS_PAGE)

    assert links["consts.SQLBINARY = SYBBINARY"] == [("SYBBINARY", "consts.SYBBINARY")]
    assert links["consts.Mode.ALIAS = FAST"] == [("FAST", "consts.Mode.FAST")]
    assert links["consts.DEFAULT_MODE = Mode.FAST"] == [("Mode.FAST", "consts.Mode.FAST")]
    assert links["consts.Options.mode: Mode = Mode.FAST"] == [
        ("Mode", "consts.Mode"),
        ("Mode.FAST", "consts.Mode.FAST"),
    ]
    assert links["consts.HANDLER = on_event"] == [("on_event", "consts.on_event")]


def test_values_that_name_nothing_documented_stay_plain(make_sphinx_project) -> None:
    links = _links(make_sphinx_project, CONSTS_PAGE)

    assert links["consts.MISSING = UNDOCUMENTED"] == []
    assert links["consts.NOTHING = None"] == []
    assert links["consts.TIMEOUT: float = 30.0"] == []
    # The value names only the object itself, which is never a link target.
    assert links["consts.SELF = SELF"] == []


def test_signature_text_is_unchanged_by_value_links(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, CONSTS_PAGE)
    assert_sphinx_success(build_sphinx(project))

    signatures = cython_signatures(_html(project))
    assert "consts.SQLBINARY = SYBBINARY" in signatures
    assert "consts.Options.mode: Mode = Mode.FAST" in signatures


def test_a_unique_last_name_links_across_modules(make_sphinx_project) -> None:
    # As in pymssql: ``from .sqlfront cimport *`` gives no import map.
    links = _links(
        make_sphinx_project,
        ".. cython:enumerator:: pymssql.sqlfront.SYBBINARY\n\n"
        ".. cython:data:: pymssql._mssql.SQLBINARY = SYBBINARY\n",
    )

    assert links["pymssql._mssql.SQLBINARY = SYBBINARY"] == [
        ("SYBBINARY", "pymssql.sqlfront.SYBBINARY")
    ]


def test_an_ambiguous_value_stays_plain_without_a_warning(make_sphinx_project) -> None:
    links = _links(
        make_sphinx_project,
        ".. cython:enumerator:: a.LIMIT\n\n"
        ".. cython:enumerator:: b.LIMIT\n\n"
        ".. cython:data:: c.DEFAULT = LIMIT\n",
    )

    assert links["c.DEFAULT = LIMIT"] == []


def test_the_enclosing_module_wins_over_another_module(make_sphinx_project) -> None:
    links = _links(
        make_sphinx_project,
        ".. cython:enumerator:: a.LIMIT\n\n"
        ".. cython:enumerator:: b.LIMIT\n\n"
        ".. cython:data:: b.DEFAULT = LIMIT\n",
    )

    assert links["b.DEFAULT = LIMIT"] == [("LIMIT", "b.LIMIT")]


def test_type_imports_resolve_an_imported_value(make_sphinx_project) -> None:
    links = _links(
        make_sphinx_project,
        ".. cython:enumerator:: other.Z\n\n"
        ".. cython:data:: m.X = Y\n"
        '   :type-imports: {"Y": "other.Z"}\n',
    )

    assert links["m.X = Y"] == [("Y", "other.Z")]


def test_undocumented_value_warns_in_nitpicky_mode(make_sphinx_project) -> None:
    project = _project(make_sphinx_project, CONSTS_PAGE, "nitpicky = True\n")
    warnings = _warnings(build_sphinx(project, warning_is_error=False))

    undocumented = [line for line in warnings if "UNDOCUMENTED" in line]
    itself = [line for line in warnings if "SELF" in line]
    assert len(undocumented) == 1, warnings
    assert len(itself) == 1, warnings
    assert all("cython:obj" in line for line in undocumented + itself)
    for word in ("None", "30.0"):
        assert not any(word in line for line in warnings), (word, warnings)


def test_nitpick_ignore_silences_a_value(make_sphinx_project) -> None:
    conf = (
        "nitpicky = True\n"
        'nitpick_ignore = [("cython:obj", "UNDOCUMENTED"), ("cython:obj", "SELF")]\n'
    )
    project = _project(make_sphinx_project, CONSTS_PAGE, conf)
    assert_sphinx_success(build_sphinx(project))


def test_generated_data_values_link(make_sphinx_project) -> None:
    links = _generated_links(make_sphinx_project, MODULE_PAGE)

    assert links["pdata.DEFAULT = LIMIT"] == [("LIMIT", "pdata.LIMIT")]


def test_no_value_option_drops_the_value_link(make_sphinx_project) -> None:
    links = _generated_links(make_sphinx_project, MODULE_PAGE + "   :no-value:\n")

    assert links["pdata.DEFAULT"] == []


def test_value_lookup_covers_every_object_type() -> None:
    assert sorted(_SIGNATURE_VALUE_OBJECTS) == sorted(CythonDomain.object_types)
