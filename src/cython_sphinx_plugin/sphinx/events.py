"""``cython-*`` Sphinx events and their bridge to autodoc's events.

The events take autodoc's arguments, so handlers written for autodoc (napoleon,
for example) also work for Cython declarations. Nothing is imported, so ``obj`` is
always ``None``; ``options.domain`` is ``"cython"`` for handlers that need to tell
Cython declarations apart.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final, Literal

from sphinx.application import Sphinx
from sphinx.util import logging

from cython_sphinx_plugin.cython_core.model import Declaration
from cython_sphinx_plugin.services.cython_documentation_service import (
    DocumentationEntry,
)
from cython_sphinx_plugin.services.inheritance import is_c_type, is_class

logger = logging.getLogger(__name__)

SKIP_MEMBER: Final = "cython-skip-member"
PROCESS_DOCSTRING: Final = "cython-process-docstring"
PROCESS_SIGNATURE: Final = "cython-process-signature"
PROCESS_BASES: Final = "cython-process-bases"
CYTHON_EVENTS: Final = (SKIP_MEMBER, PROCESS_DOCSTRING, PROCESS_SIGNATURE, PROCESS_BASES)

_AUTODOC_SKIP_MEMBER: Final = "autodoc-skip-member"
_AUTODOC_PROCESS_DOCSTRING: Final = "autodoc-process-docstring"
_AUTODOC_PROCESS_SIGNATURE: Final = "autodoc-process-signature"
_AUTODOC_PROCESS_BASES: Final = "autodoc-process-bases"
# Signatures that may take a ``-> annotation`` added by an autodoc handler.
_PYTHON_SIGNATURE_PREFIXES: Final = ("def ", "async def ", "class ")

EventWhat = Literal[
    "module",
    "class",
    "exception",
    "function",
    "decorator",
    "method",
    "attribute",
    "property",
    "data",
    "type",
]

# Attribute names of autodoc's options object that handlers may read.
_OPTION_ATTRIBUTES: Final = frozenset(
    {
        "members",
        "undoc_members",
        "private_members",
        "special_members",
        "exclude_members",
        "inherited_members",
        "show_inheritance",
        "member_order",
        "no_index",
        "noindex",
        "annotation",
        "ignore_module_all",
        "imported_members",
        "no_value",
    }
)


class CythonEventOptions:
    """Read-only directive options with autodoc's attribute names.

    Unknown attributes read as ``None``, as on autodoc's options object.
    """

    __slots__ = ("_values",)

    domain: Final = "cython"

    def __init__(self, values: Mapping[str, object] | None = None) -> None:
        cleaned = {
            name.replace("-", "_"): value for name, value in (values or {}).items()
        }
        if cleaned.get("no_index") is not None:
            cleaned.setdefault("noindex", cleaned["no_index"])
        object.__setattr__(self, "_values", cleaned)

    def __getattr__(self, name: str) -> object:
        if name.startswith("__"):
            raise AttributeError(name)
        values: dict[str, object] = object.__getattribute__(self, "_values")
        return values.get(name) if name in _OPTION_ATTRIBUTES else None

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("Cython event options are read-only.")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("Cython event options are read-only.")

    def __repr__(self) -> str:
        values: dict[str, object] = object.__getattribute__(self, "_values")
        return f"CythonEventOptions({values!r})"


def register_events(app: Sphinx) -> None:
    """Register the ``cython-*`` events so that extensions can connect to them."""
    for event in CYTHON_EVENTS:
        logger.debug("Registering the %s event", event)
        app.add_event(event)


def event_what(declaration: Declaration, *, object_type: str | None = None) -> EventWhat:
    """Return autodoc's object type name for ``declaration``.

    ``object_type`` is the domain object type it is documented as when that differs
    from its kind: a function documented by ``cython:autodecorator`` is a decorator.
    """
    if object_type == "decorator":
        return "decorator"
    kind = declaration.kind
    has_parent = declaration.member_parent is not None
    if kind == "exception":
        return "exception"
    if is_class(declaration) or is_c_type(declaration):
        return "class"
    if kind == "enumerator":
        # A value of a named enum is an attribute of it; an anonymous one is data.
        return "attribute" if has_parent else "data"
    if kind in _KIND_WHAT:
        return _KIND_WHAT[kind]
    return "method" if has_parent else "function"


# autodoc's object type names for the other declaration kinds.
_KIND_WHAT: Final[dict[str, EventWhat]] = {
    "field": "attribute",
    "property": "property",
    "variable": "data",
    "ctypedef": "type",
}


def decide_skip(app: Sphinx, entry: DocumentationEntry, options: CythonEventOptions) -> bool:
    """Decide whether a member is skipped: handlers first, then the default rule.

    Explicit targets (and entries that are not members) are never skipped, and no
    event is emitted for them, as autodoc emits ``autodoc-skip-member`` only for
    members.
    """
    declaration = entry.declaration
    if entry.is_target or entry.parent_kind is None:
        return False

    decision, source = _skip_decision(
        app, entry.parent_kind, declaration, entry.default_skip, options
    )
    if decision is None:
        decision = entry.default_skip
        source = "default"
    skip = bool(decision)
    logger.debug(
        "Skip decision for %s: %s (source: %s, default reason: %s)",
        declaration.qualified_name,
        skip,
        source,
        entry.skip_reason,
    )
    return skip


def skip_member_decision(
    app: Sphinx,
    what: EventWhat,
    declaration: Declaration,
    default_skip: bool,
    options: CythonEventOptions,
) -> bool | None:
    """Return the first decision of the skip-member handlers, else ``None``."""
    decision, source = _skip_decision(app, what, declaration, default_skip, options)
    logger.debug(
        "Skip decision for %s: %s (source: %s)", declaration.qualified_name, decision, source
    )
    return None if decision is None else bool(decision)


def _skip_decision(
    app: Sphinx,
    what: str,
    declaration: Declaration,
    default_skip: bool,
    options: CythonEventOptions,
) -> tuple[object, str]:
    """Emit ``cython-skip-member``, then ``autodoc-skip-member`` through the bridge."""
    name = declaration.qualified_name.rsplit(".", maxsplit=1)[-1]
    arguments = (what, name, None, default_skip, options)
    decision = _emit_firstresult(app, SKIP_MEMBER, declaration.qualified_name, arguments)
    if decision is not None:
        return decision, SKIP_MEMBER
    if _bridge_enabled(app):
        decision = _emit_firstresult(
            app, _AUTODOC_SKIP_MEMBER, declaration.qualified_name, arguments
        )
        return decision, _AUTODOC_SKIP_MEMBER
    return None, "none"


def process_docstring(
    app: Sphinx,
    what: EventWhat,
    name: str,
    options: CythonEventOptions,
    lines: list[str],
) -> list[str]:
    """Let handlers edit ``lines`` in place: ``cython-*`` first, then ``autodoc-*``."""
    before = list(lines)
    arguments = (what, name, None, options, lines)
    logger.debug("Emitting %s for %s", PROCESS_DOCSTRING, name)
    app.emit(PROCESS_DOCSTRING, *arguments)
    if _bridge_enabled(app):
        logger.debug("Emitting %s for %s", _AUTODOC_PROCESS_DOCSTRING, name)
        app.emit(_AUTODOC_PROCESS_DOCSTRING, *arguments)
    if lines != before:
        logger.debug(
            "Docstring of %s changed by event handlers: %d -> %d lines",
            name,
            len(before),
            len(lines),
        )
    return lines


def process_signature(
    app: Sphinx,
    what: EventWhat,
    name: str,
    options: CythonEventOptions,
    signature: str,
) -> str:
    """Return the signature after ``cython-process-signature`` and its autodoc bridge.

    The first string a ``cython-process-signature`` handler returns replaces the
    signature; then, when the bridge is on, ``autodoc-process-signature`` receives
    autodoc's ``args`` and ``retann`` and may return a replacement pair.
    """
    result = _emit_firstresult(
        app, PROCESS_SIGNATURE, name, (what, name, None, options, signature)
    )
    if isinstance(result, str):
        logger.debug(
            "Signature of %s changed by event handlers: %r -> %r", name, signature, result
        )
        signature = result
    elif result is not None:
        logger.warning(
            "Ignoring non-string result %r of %s for %s.",
            result,
            PROCESS_SIGNATURE,
            name,
            type="cython",
            subtype="event",
        )
    if _bridge_enabled(app):
        signature = _autodoc_process_signature(app, what, name, options, signature)
    return signature


def _autodoc_process_signature(
    app: Sphinx,
    what: EventWhat,
    name: str,
    options: CythonEventOptions,
    signature: str,
) -> str:
    """Emit ``autodoc-process-signature`` and apply an ``(args, retann)`` result."""
    head, args, tail, retann = _signature_parts(signature)
    result = _emit_firstresult(
        app, _AUTODOC_PROCESS_SIGNATURE, name, (what, name, None, options, args, retann)
    )
    if result is None:
        return signature
    if not (isinstance(result, tuple) and len(result) == 2 and isinstance(result[0], str)):
        logger.warning(
            "Ignoring result %r of %s for %s: expected an (args, retann) pair.",
            result,
            _AUTODOC_PROCESS_SIGNATURE,
            name,
            type="cython",
            subtype="event",
        )
        return signature
    new_args, new_retann = result
    joined = _joined_signature(
        head,
        args,
        tail,
        retann,
        new_args,
        new_retann if isinstance(new_retann, str) else "",
        name,
    )
    if joined != signature:
        logger.debug(
            "Signature of %s changed by autodoc handlers: %r -> %r", name, signature, joined
        )
    return joined


def _signature_parts(signature: str) -> tuple[str, str | None, str, str]:
    """Split a signature into ``(head, args, tail, retann)``.

    ``args`` is the text from the first ``(`` to its matching ``)``, or None when there
    is none; ``retann`` is the text after ``->`` in ``tail``, else ``""``.
    """
    start = signature.find("(")
    if start < 0:
        return signature, None, "", ""
    depth = 0
    end = len(signature)
    for index in range(start, len(signature)):
        character = signature[index]
        if character in "([{":
            depth += 1
        elif character in ")]}":
            depth -= 1
            if depth == 0:
                end = index + 1
                break
    tail = signature[end:]
    _, arrow, retann = tail.partition("->")
    return signature[:start], signature[start:end], tail, retann.strip() if arrow else ""


def _joined_signature(
    head: str,
    args: str | None,
    tail: str,
    old_retann: str,
    new_args: str,
    new_retann: str,
    name: str,
) -> str:
    """Rebuild a signature with a handler's ``args`` and return annotation."""
    if args is None:
        if new_args:
            logger.debug("Ignoring args %r for %s, which has no parameter list", new_args, name)
        args = ""
    else:
        args = new_args
    if new_retann != old_retann:
        if "->" in tail:
            before, _, _ = tail.partition("->")
            tail = f"{before}-> {new_retann}" if new_retann else before.rstrip()
        elif new_retann and head.startswith(_PYTHON_SIGNATURE_PREFIXES):
            tail = f"{tail} -> {new_retann}"
        elif new_retann:
            logger.debug(
                "Ignoring return annotation %r for C signature of %s", new_retann, name
            )
    return f"{head}{args}{tail}"


def process_bases(
    app: Sphinx,
    name: str,
    options: CythonEventOptions,
    bases: list[str],
) -> list[str]:
    """Let ``cython-process-bases`` handlers, then autodoc's, edit ``bases`` in place.

    ``autodoc-process-bases`` handlers receive base names (strings), not classes.
    """
    before = list(bases)
    logger.debug("Emitting %s for %s with %s", PROCESS_BASES, name, bases)
    app.emit(PROCESS_BASES, name, None, options, bases)
    if _bridge_enabled(app):
        logger.debug("Emitting %s for %s with %s", _AUTODOC_PROCESS_BASES, name, bases)
        app.emit(_AUTODOC_PROCESS_BASES, name, None, options, bases)
    if bases != before:
        logger.debug("Bases of %s changed by event handlers: %s -> %s", name, before, bases)
    return bases


def _emit_firstresult(
    app: Sphinx, event: str, name: str, arguments: tuple[object, ...]
) -> object:
    logger.debug("Emitting %s for %s", event, name)
    return app.emit_firstresult(event, *arguments)


def _bridge_enabled(app: Sphinx) -> bool:
    return bool(app.config.cython_autodoc_events)
