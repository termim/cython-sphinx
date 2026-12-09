"""Resolve and apply autodoc-style default options for the Cython directives."""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from cython_sphinx_plugin.services.source_resolver import ResolutionIssue

logger = logging.getLogger(__name__)

# Options that a default-options layer may set, in a stable display order.
DEFAULTABLE_OPTIONS: tuple[str, ...] = (
    "members",
    "undoc-members",
    "private-members",
    "special-members",
    "ignore-module-all",
    "imported-members",
    "exclude-members",
    "member-order",
    "no-index",
    "no-index-entry",
    "extern-members",
    "show-inheritance",
    "inherited-members",
    "class-doc-from",
    "no-value",
)
# The subset that has the same meaning in ``autodoc_default_options``.
AUTODOC_OPTIONS: tuple[str, ...] = tuple(
    name for name in DEFAULTABLE_OPTIONS if name != "extern-members"
)
# Options whose ``+value`` extends a string default instead of replacing it.
EXTENDABLE_OPTIONS: frozenset[str] = frozenset(
    {"members", "private-members", "special-members", "exclude-members"}
)

DefaultValue = str | bool


@dataclass(frozen=True)
class DefaultOptions:
    """Effective default option values and problems found while resolving them."""

    values: tuple[tuple[str, DefaultValue], ...] = ()
    issues: tuple[ResolutionIssue, ...] = ()
    ignored_autodoc_keys: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, DefaultValue]:
        """Return the values as a new mapping from option name to value."""
        return dict(self.values)


def resolve_default_options(
    autodoc_defaults: Mapping[str, object] | None,
    cython_defaults: Mapping[str, object] | None,
    *,
    inherit: bool,
) -> DefaultOptions:
    """Layer ``cython_default_options`` over the supported autodoc defaults."""
    values: dict[str, DefaultValue] = {}
    ignored: list[str] = []
    if inherit and isinstance(autodoc_defaults, Mapping):
        for name, value in autodoc_defaults.items():
            converted = _autodoc_value(name, value)
            if converted is None:
                logger.debug("Ignoring autodoc default option %r=%r", name, value)
                ignored.append(str(name))
                continue
            logger.debug("Inheriting autodoc default option %s=%r", name, converted)
            values[str(name)] = converted

    issues: list[ResolutionIssue] = []
    if cython_defaults is not None and not isinstance(cython_defaults, Mapping):
        issues.append(
            ResolutionIssue(
                "invalid-default-options",
                "cython_default_options must be a dictionary of option names, got "
                f"{type(cython_defaults).__name__}.",
                severity="warning",
            )
        )
        cython_defaults = None

    for name, value in (cython_defaults or {}).items():
        issue = _apply_cython_value(values, name, value)
        if issue is not None:
            issues.append(issue)

    ordered = tuple(
        (name, values[name]) for name in DEFAULTABLE_OPTIONS if name in values
    )
    logger.debug(
        "Resolved Cython default options %s (inherit autodoc defaults=%s, ignored=%s)",
        ordered,
        inherit,
        ignored,
    )
    return DefaultOptions(
        values=ordered, issues=tuple(issues), ignored_autodoc_keys=tuple(ignored)
    )


def _autodoc_value(name: object, value: object) -> DefaultValue | None:
    if name not in AUTODOC_OPTIONS:
        return None
    if value is None or value is True:
        return True
    if isinstance(value, str):
        return value
    return None


def _apply_cython_value(
    values: dict[str, DefaultValue], name: object, value: object
) -> ResolutionIssue | None:
    if name not in DEFAULTABLE_OPTIONS:
        return ResolutionIssue(
            "unknown-default-option",
            f"Unknown or unsupported cython_default_options key {name!r}; expected "
            f"one of: {', '.join(DEFAULTABLE_OPTIONS)}.",
            severity="warning",
        )
    key = str(name)
    if value is None:
        logger.debug("Removing default option %s via cython_default_options", key)
        values.pop(key, None)
        return None
    if value is True or isinstance(value, str):
        logger.debug("Setting default option %s=%r via cython_default_options", key, value)
        values[key] = value
        return None
    return ResolutionIssue(
        "invalid-default-option",
        f"Invalid value {value!r} for cython_default_options key {key!r}; use True, "
        "None, or a string.",
        severity="warning",
    )


def apply_default_options(
    directive_options: Mapping[str, str | None],
    defaults: DefaultOptions,
    *,
    accepted: Collection[str],
) -> dict[str, str | None]:
    """Merge defaults into raw directive options, as the Sphinx docs describe.

    A directive's own value overrides the default; ``+value`` extends a string
    default of an extendable option; ``no-<name>`` cancels the default.
    """
    merged = dict(directive_options)
    default_values = defaults.as_dict()
    for name in DEFAULTABLE_OPTIONS:
        if name not in accepted:
            continue
        negated = merged.pop(f"no-{name}", "absent") != "absent"
        default = None if negated else default_values.get(name)
        if name in merged:
            merged[name] = _page_value(name, merged[name], default)
            continue
        if default is None:
            continue
        merged[name] = None if default is True else default
        logger.debug("Default option %s: applied -> %r", name, merged[name])
    return merged


def _page_value(name: str, value: str | None, default: DefaultValue | None) -> str | None:
    if value is None or not value.startswith("+"):
        logger.debug("Default option %s: directive value %r wins", name, value)
        return value
    extra = value[1:]
    if name in EXTENDABLE_OPTIONS and isinstance(default, str):
        logger.debug("Default option %s: %r extended by %r", name, default, extra)
        return f"{default},{extra}"
    logger.debug("Default option %s: nothing to extend; using %r", name, extra)
    return extra
