"""Default-option resolution and merging, following autodoc's documented rules."""

from __future__ import annotations

import logging

import pytest

from cython_sphinx_plugin.services.option_defaults import (
    AUTODOC_OPTIONS,
    DEFAULTABLE_OPTIONS,
    EXTENDABLE_OPTIONS,
    DefaultOptions,
    apply_default_options,
    resolve_default_options,
)

ALL_ACCEPTED = frozenset(DEFAULTABLE_OPTIONS)


def _defaults(**values: str | bool) -> DefaultOptions:
    return resolve_default_options(
        {},
        {name.replace("_", "-"): value for name, value in values.items()},
        inherit=False,
    )


def test_option_name_sets_match_autodoc_and_the_cython_extension() -> None:
    assert set(EXTENDABLE_OPTIONS) == {
        "members",
        "private-members",
        "special-members",
        "exclude-members",
    }
    assert set(DEFAULTABLE_OPTIONS) - set(AUTODOC_OPTIONS) == {"extern-members"}


@pytest.mark.parametrize(
    ("default", "directive", "expected"),
    [
        # 1: absent default, absent option
        (None, {}, {}),
        # 2: absent default, page value
        (None, {"members": "c"}, {"members": "c"}),
        # 3: True default, absent option -> flag
        (True, {}, {"members": None}),
        # 4: True default, page value wins (Sphinx's code would document all)
        (True, {"members": "c"}, {"members": "c"}),
        # 5: string default extended with '+'
        ("a, b", {"members": "+c"}, {"members": "a, b,c"}),
        # 6: '+' stripped when there is no string default to extend
        (True, {"members": "+c"}, {"members": "c"}),
        (None, {"members": "+c"}, {"members": "c"}),
        # 7: negation cancels the default
        (True, {"no-members": None}, {}),
        ("a", {"no-members": None}, {}),
        # a string default is replaced by a page value without '+'
        ("a, b", {"members": "c"}, {"members": "c"}),
        # a flag given on the page with a string default keeps the page's flag
        ("a, b", {"members": None}, {"members": None}),
    ],
)
def test_members_precedence_follows_the_sphinx_documentation(
    default: str | bool | None,
    directive: dict[str, str | None],
    expected: dict[str, str | None],
) -> None:
    defaults = _defaults() if default is None else _defaults(members=default)

    assert apply_default_options(directive, defaults, accepted=ALL_ACCEPTED) == expected


@pytest.mark.parametrize("name", sorted(EXTENDABLE_OPTIONS))
def test_every_extendable_option_extends_a_string_default(name: str) -> None:
    defaults = resolve_default_options({}, {name: "a"}, inherit=False)

    merged = apply_default_options({name: "+b"}, defaults, accepted=ALL_ACCEPTED)

    assert merged == {name: "a,b"}


def test_non_extendable_option_keeps_the_page_value_verbatim() -> None:
    defaults = _defaults(member_order="bysource")

    merged = apply_default_options(
        {"member-order": "groupwise"}, defaults, accepted=ALL_ACCEPTED
    )

    assert merged == {"member-order": "groupwise"}


def test_defaults_apply_only_to_options_the_directive_accepts() -> None:
    defaults = _defaults(members=True, no_index=True)

    merged = apply_default_options(
        {}, defaults, accepted=frozenset({"no-index", "no-index-entry"})
    )

    assert merged == {"no-index": None}


def test_unrelated_directive_options_pass_through_unchanged() -> None:
    merged = apply_default_options(
        {"module": "pkg.mod", "signature-style": "short"},
        _defaults(members=True),
        accepted=ALL_ACCEPTED,
    )

    assert merged == {"module": "pkg.mod", "signature-style": "short", "members": None}


def test_negation_keeps_an_explicit_page_value() -> None:
    merged = apply_default_options(
        {"members": "c", "no-members": None},
        _defaults(members="a"),
        accepted=ALL_ACCEPTED,
    )

    assert merged == {"members": "c"}


@pytest.mark.parametrize(
    ("autodoc", "cython", "inherit", "expected"),
    [
        ({"members": True}, {}, True, {"members": True}),
        ({"members": True}, {"members": None}, True, {}),
        ({"members": True}, {"undoc-members": True}, False, {"undoc-members": True}),
        ({"synopsis": "Text."}, {}, True, {}),
        (None, {"extern-members": True}, True, {"extern-members": True}),
        ({"members": None}, {}, True, {"members": True}),
        ({"members": "a"}, {"members": "b"}, True, {"members": "b"}),
        ({"extern-members": True}, {}, True, {}),
    ],
)
def test_default_layers_combine_key_by_key(
    autodoc: dict[str, object] | None,
    cython: dict[str, object],
    inherit: bool,
    expected: dict[str, str | bool],
) -> None:
    resolved = resolve_default_options(autodoc, cython, inherit=inherit)

    assert resolved.as_dict() == expected
    assert resolved.issues == ()


def test_dropped_autodoc_keys_are_reported_at_debug_level_only(caplog) -> None:
    caplog.set_level(logging.DEBUG, logger="cython_sphinx_plugin.services.option_defaults")

    resolved = resolve_default_options(
        {"synopsis": "Text.", "platform": "Unix"}, {}, inherit=True
    )

    assert resolved.ignored_autodoc_keys == ("synopsis", "platform")
    assert resolved.issues == ()
    assert any(
        record.levelno == logging.DEBUG and "synopsis" in record.getMessage()
        for record in caplog.records
    )


@pytest.mark.parametrize(
    ("cython", "code"),
    [
        ({"bogus": True}, "unknown-default-option"),
        ({"synopsis": "Text."}, "unknown-default-option"),
        ({"members": 3}, "invalid-default-option"),
        ({"members": False}, "invalid-default-option"),
    ],
)
def test_invalid_cython_default_options_are_reported_and_dropped(
    cython: dict[str, object], code: str
) -> None:
    resolved = resolve_default_options({}, cython, inherit=True)

    assert resolved.as_dict() == {}
    assert [issue.code for issue in resolved.issues] == [code]
    assert resolved.issues[0].severity == "warning"
    assert repr(next(iter(cython))) in resolved.issues[0].message


def test_non_mapping_cython_defaults_are_reported() -> None:
    resolved = resolve_default_options({}, ["members"], inherit=True)  # type: ignore[arg-type]

    assert resolved.as_dict() == {}
    assert [issue.code for issue in resolved.issues] == ["invalid-default-options"]


def test_values_keep_a_stable_option_order() -> None:
    resolved = resolve_default_options(
        {"undoc-members": True}, {"members": "b", "exclude-members": "x"}, inherit=True
    )

    assert [name for name, _ in resolved.values] == [
        "members",
        "undoc-members",
        "exclude-members",
    ]


@pytest.mark.parametrize(
    ("name", "autodoc_value", "expected"),
    [
        ("show-inheritance", True, None),
        ("inherited-members", True, None),
        ("inherited-members", "Exception", "Exception"),
        ("class-doc-from", "init", "init"),
    ],
)
def test_class_structure_options_default_from_autodoc(
    name: str, autodoc_value: str | bool, expected: str | None
) -> None:
    defaults = resolve_default_options({name: autodoc_value}, {}, inherit=True)

    assert name in AUTODOC_OPTIONS
    assert name not in EXTENDABLE_OPTIONS
    assert apply_default_options({}, defaults, accepted=ALL_ACCEPTED) == {name: expected}


def test_class_doc_from_default_skips_directives_that_do_not_accept_it() -> None:
    defaults = resolve_default_options({"class-doc-from": "both"}, {}, inherit=True)
    accepted = ALL_ACCEPTED - {"class-doc-from"}

    assert apply_default_options({}, defaults, accepted=accepted) == {}


def test_new_keys_are_defaultable() -> None:
    new_keys = {"no-value", "ignore-module-all", "imported-members"}

    assert new_keys <= set(DEFAULTABLE_OPTIONS)
    assert new_keys <= set(AUTODOC_OPTIONS)
