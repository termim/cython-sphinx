"""Sphinx domain for parser-backed Cython declarations."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping, Set
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Any, ClassVar

from docutils import nodes
from docutils.parsers.rst import directives
from sphinx import addnodes
from sphinx.addnodes import pending_xref
from sphinx.application import Sphinx
from sphinx.builders import Builder
from sphinx.directives import ObjectDescription
from sphinx.domains import Domain, Index, IndexEntry, ObjType
from sphinx.locale import _
from sphinx.environment import BuildEnvironment
from sphinx.roles import XRefRole
from sphinx.util import logging
from sphinx.util.docfields import Field, GroupedField, TypedField
from sphinx.util.docutils import SphinxDirective
from sphinx.util.nodes import make_refnode
from sphinx.util.typing import OptionSpec

from cython_sphinx_plugin.sphinx.signature_types import (
    TypeNameSpan,
    signature_type_names,
    signature_value_name,
)
from cython_sphinx_plugin.sphinx.source_links import cython_source_anchor

logger = logging.getLogger(__name__)

# Marker options in display order, the object types each applies to, and the word
# shown for each, as the Python domain shows a method's kind and a class's finality.
_MARKER_OPTIONS: tuple[tuple[str, Mapping[str, str]], ...] = (
    (
        "final",
        {"function": "final", "class": "final", "type": "final", "exception": "final"},
    ),
    ("abstractmethod", {"function": "abstractmethod", "property": "abstract"}),
    ("classmethod", {"function": "classmethod"}),
    ("staticmethod", {"function": "static"}),
)

# The py domain object types a Cython object can also be registered as.
PYTHON_OBJECT_TYPES = frozenset(
    {
        "function", "method", "classmethod", "staticmethod", "class", "exception",
        "attribute", "property", "data",
    }
)  # fmt: skip
PYTHON_MODULE_TYPE = "module"
# Python object types whose content is a ``py:class`` context, as for ``py:class``.
_PYTHON_CLASS_TYPES = frozenset({"class", "exception"})


@dataclass(frozen=True)
class CythonObject:
    """A Cython target stored in Sphinx's build environment."""

    qualified_name: str
    object_type: str
    signature: str
    docname: str
    anchor: str
    # A ``:canonical:`` name: a second name for the object at ``docname``/``anchor``.
    aliased: bool = False
    # The page whose directive wrote an alias record; None for documented names.
    noted_in: str | None = None
    # The py domain object type it is also registered as; None for C-only objects.
    python_type: str | None = None


@dataclass(frozen=True)
class CythonSource:
    """The source block of one documented object, for its ``[source]`` page."""

    qualified_name: str
    object_type: str
    docname: str
    path: str  # absolute source path, as rendered
    lines: tuple[int, int]
    page: str  # "_cython_modules/<relative path>"
    anchor: str  # the object's target id, for the page's [docs] link


@dataclass(frozen=True)
class CythonModule:
    """A documented Cython module and its module-index data."""

    name: str
    docname: str
    anchor: str
    synopsis: str
    platform: str
    deprecated: bool
    # False for the target an autocython or automodule directive emits.
    explicit: bool = True
    # A Python module (it has a .pyx): also registered in the py domain.
    python: bool = False

    def filled_from(self, other: CythonModule) -> CythonModule:
        """Return this module with its empty index fields filled from ``other``."""
        return replace(
            self,
            synopsis=self.synopsis or other.synopsis,
            platform=self.platform or other.platform,
            deprecated=self.deprecated or other.deprecated,
            python=self.python or other.python,
        )


def _python_type_option(
    options: Mapping[str, Any], allowed: frozenset[str], kind: str, location: Any
) -> str | None:
    """Return the ``:python-type:`` value, or None (with a warning) when invalid."""
    value = (options.get("python-type") or "").strip()
    if not value:
        return None
    if value not in allowed:
        logger.warning(
            "Invalid Python object type %r for a Cython %s; it is not registered in "
            "the Python domain.",
            value,
            kind,
            location=location,
            type="cython",
            subtype="python-type",
        )
        return None
    return value


class CythonObjectDescription(ObjectDescription[str]):
    """Register a fully qualified Cython object and display its signature."""

    option_spec: ClassVar[OptionSpec] = {
        **ObjectDescription.option_spec,
        "display-name": directives.unchanged,
        # A second qualified name that resolves to this object, as ``py:*`` objects.
        "canonical": directives.unchanged,
        # Internal: the declaration's own signature, which identifies the target
        # whatever signature is displayed (docstring signatures, constructor
        # parameters), so that keys and anchors stay stable.
        "target-signature": directives.unchanged,
        # Internal: JSON type hints that the type hints transform turns into fields.
        "type-hints": directives.unchanged,
        # Internal: the object's source file, block lines ("<start>-<end>") and file
        # name under its source root, written when source links are on or linkcode is
        # loaded; its source page, written only when source links are on.
        "source-file": directives.unchanged,
        "source-lines": directives.unchanged,
        "source-name": directives.unchanged,
        "source-page": directives.unchanged,
        # Internal: the qualified name whose prefixes are searched for short type names
        # in the signature; the object's parent by default.
        "type-scope": directives.unchanged,
        # Internal: a JSON object mapping names bound by ``from m import X`` and
        # ``from m cimport X`` to qualified names, for type names in the signature.
        "type-imports": directives.unchanged,
        # Text shown after the name, such as ``= 5``, as ``py:attribute`` shows it.
        "annotation": directives.unchanged,
        # The py domain object type to register this object as too (autocython writes
        # it for objects Python code can see).
        "python-type": directives.unchanged,
        # Method kinds and finality, shown before the signature as the Python domain
        # shows them.
        **{name: directives.flag for name, _ in _MARKER_OPTIONS},
    }
    # Grouped info fields, as the Python domain declares them; types stay plain text,
    # because C types such as ``double`` have no target.
    doc_field_types = [
        TypedField(
            "parameter",
            label=_("Parameters"),
            names=("param", "parameter", "arg", "argument", "keyword", "kwarg", "kwparam"),
            typerolename=None,
            typenames=("paramtype", "type"),
            can_collapse=True,
        ),
        TypedField(
            "variable",
            label=_("Variables"),
            names=("var", "ivar", "cvar"),
            typerolename=None,
            typenames=("vartype",),
            can_collapse=True,
        ),
        GroupedField(
            "exceptions",
            label=_("Raises"),
            names=("raises", "raise", "exception", "except"),
            can_collapse=True,
        ),
        Field("returnvalue", label=_("Returns"), has_arg=False, names=("returns", "return")),
        Field("returntype", label=_("Return type"), has_arg=False, names=("rtype",)),
    ]

    @cached_property
    def _python_type(self) -> str | None:
        """The ``:python-type:`` of this directive, checked once."""
        return _python_type_option(
            self.options, PYTHON_OBJECT_TYPES, self.objtype, self.get_location()
        )

    def before_content(self) -> None:
        """Make short ``py`` roles in a Python class's content find its members."""
        super().before_content()
        if self._python_type not in _PYTHON_CLASS_TYPES or not self.names:
            return
        name = self.names[-1]
        module = self.env.ref_context.get("py:module")
        relative = (
            name[len(module) + 1 :] if module and name.startswith(f"{module}.") else name
        )
        classes = self.env.ref_context.setdefault("py:classes", [])
        classes.append(self.env.ref_context.get("py:class"))
        self.env.ref_context["py:class"] = relative
        logger.debug("Python class context of %s: %s", name, relative)

    def after_content(self) -> None:
        """Restore the ``py:class`` context that ``before_content`` replaced."""
        super().after_content()
        if self._python_type not in _PYTHON_CLASS_TYPES or not self.names:
            return
        classes = self.env.ref_context.setdefault("py:classes", [])
        previous = classes.pop() if classes else None
        if previous is None:
            self.env.ref_context.pop("py:class", None)
        else:
            self.env.ref_context["py:class"] = previous

    def handle_signature(
        self, signature: str, signode: addnodes.desc_signature
    ) -> str:
        logger.debug("Parsing Cython %s signature: %s", self.objtype, signature)
        qualified_name = _qualified_name(signature, self.objtype)
        if not qualified_name:
            logger.debug(
                "Rejected malformed Cython %s signature: %s",
                self.objtype,
                signature,
            )
            logger.warning(
                "Malformed Cython %s signature %r; no target was registered.",
                self.objtype,
                signature,
                location=signode,
            )
            raise ValueError(f"Invalid Cython {self.objtype} signature: {signature}")
        display_name = self.options.get("display-name")
        display_signature = (
            _signature_with_display_name(
                signature,
                qualified_name,
                display_name,
                self.objtype,
            )
            if display_name
            else signature
        )
        self._add_marker_prefix(signode)
        if self.objtype == "decorator":
            # As ``py:decorator``: ``@`` before the name, shown once.
            display_signature = display_signature.strip().removeprefix("@")
            signode += addnodes.desc_addname("@", "@")
        shown_name = display_name or qualified_name
        signode += self._signature_name_node(display_signature, shown_name, qualified_name)
        annotation = self.options.get("annotation")
        if annotation:
            signode += addnodes.desc_annotation(f" {annotation}", f" {annotation}")
        if display_name:
            logger.debug(
                "Displaying Cython target %s as %s",
                qualified_name,
                display_name,
            )
        logger.debug(
            "Parsed Cython %s signature as %s", self.objtype, qualified_name
        )
        if qualified_name in self.names:
            logger.debug(
                "Signature line %r of %s is display only; its target is registered "
                "by the first line",
                signature,
                qualified_name,
            )
        if "type-hints" in self.options:
            signode["cython-type-hints"] = self.options["type-hints"]
        self._add_linkcode_attributes(qualified_name, signode)
        return qualified_name

    def _add_linkcode_attributes(
        self, qualified_name: str, signode: addnodes.desc_signature
    ) -> None:
        """Set the attributes ``sphinx.ext.linkcode`` passes to ``linkcode_resolve``.

        ``module`` and ``fullname`` are set as ``py`` sets them; the source location only
        when the generated directive gave it.
        """
        module = self.env.ref_context.get(CURRENT_MODULE_KEY, "")
        prefix = f"{module}." if module else ""
        signode["module"] = module
        signode["fullname"] = qualified_name.removeprefix(prefix)
        for key, option in (("source_file", "source-name"), ("source_path", "source-file")):
            if value := self.options.get(option):
                signode[key] = value
        lines = _source_lines(self.options.get("source-lines"))
        if lines is not None:
            signode["lineno"], signode["end_lineno"] = lines
        logger.debug(
            "linkcode attributes of %s: module %r, lines %s", qualified_name, module, lines
        )

    def _signature_name_node(
        self, display_signature: str, shown_name: str, qualified_name: str
    ) -> addnodes.desc_name:
        """Return the signature's name node, with each type name and a value that names an
        object as a cross-reference."""
        span = _name_span(display_signature, self.objtype, shown_name)
        if span is None:
            return addnodes.desc_name(display_signature, display_signature)
        types = signature_type_names(display_signature, self.objtype, *span)
        value = signature_value_name(display_signature, self.objtype, *span)
        spans = [(type_span, False) for type_span in types]
        if value is not None:
            spans.append((value, True))
        if not spans:
            return addnodes.desc_name(display_signature, display_signature)
        spans.sort(key=lambda item: item[0].start)
        scope = self.options.get("type-scope") or qualified_name.rpartition(".")[0]
        module = self.env.ref_context.get(CURRENT_MODULE_KEY, "")
        imports = self._type_imports()
        children: list[nodes.Node] = []
        position = 0
        for name_span, is_value in spans:
            if name_span.start > position:
                children.append(nodes.Text(display_signature[position : name_span.start]))
            children.append(
                _signature_xref(
                    name_span,
                    is_value=is_value,
                    scope=scope,
                    module=module,
                    imports=imports,
                    owner=qualified_name,
                )
            )
            position = name_span.end
        if position < len(display_signature):
            children.append(nodes.Text(display_signature[position:]))
        if types:
            logger.debug(
                "Signature of %s links types %s",
                qualified_name,
                [type_span.name for type_span in types],
            )
        if value is not None:
            logger.debug("Signature of %s links value %s", qualified_name, value.name)
        return addnodes.desc_name(display_signature, "", *children)

    def _type_imports(self) -> dict[str, str]:
        """Return the ``type-imports`` option as ``{local name: qualified name}``."""
        raw = self.options.get("type-imports")
        if not raw:
            return {}
        try:
            value = json.loads(raw)
        except ValueError:
            logger.debug("Ignoring invalid type-imports JSON %r", raw)
            return {}
        if not isinstance(value, dict):
            logger.debug("Ignoring type-imports that are not a JSON object: %r", raw)
            return {}
        return {
            name: target
            for name, target in value.items()
            if isinstance(name, str) and isinstance(target, str)
        }

    def _add_marker_prefix(self, signode: addnodes.desc_signature) -> None:
        """Add the marker words (``final``, ``static``, ...) before the signature."""
        shown: list[str] = []
        for name, words in _MARKER_OPTIONS:
            if name not in self.options:
                continue
            word = words.get(self.objtype)
            if word is None:
                if not self.names:
                    # Warn once, on the first signature line.
                    logger.warning(
                        "The :%s: option does not apply to a Cython %s object; "
                        "it is ignored.",
                        name,
                        self.objtype,
                        location=signode,
                        type="cython",
                        subtype="marker",
                    )
                continue
            signode += addnodes.desc_sig_keyword(word, word)
            signode += addnodes.desc_sig_space()
            shown.append(word)
        if shown:
            logger.debug("Marker prefix of Cython %s: %s", self.objtype, " ".join(shown))

    def add_target_and_index(
        self,
        qualified_name: str,
        signature: str,
        signode: addnodes.desc_signature,
    ) -> None:
        domain: CythonDomain = self.env.get_domain("cython")
        signature = self._target_signature(signature)
        anchor = _target_id(self.objtype, qualified_name, signature)
        logger.debug(
            "Adding Cython target %s (%s) with anchor %s",
            qualified_name,
            self.objtype,
            anchor,
        )
        accepted = domain.note_object(
            qualified_name,
            self.objtype,
            signature,
            anchor,
            signode,
            python_type=self._python_type,
        )
        self._add_source_anchor(qualified_name, anchor, signode)
        self._note_canonical(domain, qualified_name, signature, anchor, signode)

        if anchor not in self.state.document.ids:
            signode["ids"].append(anchor)
            self.state.document.note_explicit_target(signode)
        elif not accepted:
            logger.debug(
                "Duplicate Cython target %s (%s) in %s",
                qualified_name,
                self.objtype,
                self.env.current_document.docname,
            )

        if "no-index-entry" not in self.options:
            self.indexnode["entries"].append(
                (
                    "single",
                    f"{qualified_name} ({self.objtype})",
                    anchor,
                    "",
                    None,
                )
            )
        logger.debug(
            "Added Cython target %s (%s); domain registration accepted=%s",
            qualified_name,
            self.objtype,
            accepted,
        )


    def _note_canonical(
        self,
        domain: CythonDomain,
        qualified_name: str,
        signature: str,
        anchor: str,
        signode: addnodes.desc_signature,
    ) -> None:
        """Register the ``:canonical:`` name as an alias of the documented object."""
        canonical = self.options.get("canonical", "").strip()
        if not canonical or canonical == qualified_name:
            return
        if not _is_dotted(canonical):
            logger.warning(
                "Invalid Cython canonical name %r.", canonical, location=signode
            )
            return
        try:
            alias_signature = _signature_with_display_name(
                signature, qualified_name, canonical, self.objtype
            )
        except ValueError:
            logger.debug(
                "Cython signature %r does not name %s; alias %s has the bare name",
                signature,
                qualified_name,
                canonical,
            )
            alias_signature = canonical
        domain.note_object(
            canonical,
            self.objtype,
            alias_signature,
            anchor,
            signode,
            aliased=True,
            python_type=self._python_type,
        )

    def _add_source_anchor(
        self, qualified_name: str, anchor: str, signode: addnodes.desc_signature
    ) -> None:
        """Record the object's source block and add its ``[source]`` anchor.

        Duplicate targets get a record and an anchor too; objects with ``no-index``
        get neither, because Sphinx does not register their targets.
        """
        path = self.options.get("source-file")
        lines = _source_lines(self.options.get("source-lines"))
        page = self.options.get("source-page")
        if not (path and lines and page):
            return
        domain: CythonDomain = self.env.get_domain("cython")
        domain.note_source(
            CythonSource(
                qualified_name=qualified_name,
                object_type=self.objtype,
                docname=self.env.current_document.docname,
                path=path,
                lines=lines,
                page=page,
                anchor=anchor,
            )
        )
        signode += cython_source_anchor(reftarget=page, refid=qualified_name)
        logger.debug("Source anchor for %s -> %s#%s", qualified_name, page, qualified_name)

    def _target_signature(self, signature: str) -> str:
        """Return the signature that identifies the target (key and anchor)."""
        target = self.options.get("target-signature")
        if target:
            if target != signature:
                logger.debug(
                    "Using target signature %r instead of displayed %r",
                    target,
                    signature,
                )
            signature = target
        if self.objtype in _CLASS_TYPES and "(" in signature:
            logger.debug("Ignoring the parameter list of %r for the anchor", signature)
            signature = signature.split("(", maxsplit=1)[0].rstrip()
        return signature


# The ``env.ref_context`` key of the current Cython module, as ``py:module`` for Python.
CURRENT_MODULE_KEY = "cython:module"


def _set_current_module(env: BuildEnvironment, name: str | None) -> None:
    """Set (or, with ``None``, clear) the current Cython module of the document."""
    if name is None:
        env.ref_context.pop(CURRENT_MODULE_KEY, None)
        logger.debug(
            "Cleared the current Cython module in %s", env.current_document.docname
        )
        return
    env.ref_context[CURRENT_MODULE_KEY] = name
    logger.debug(
        "Current Cython module in %s is %s", env.current_document.docname, name
    )


class CythonModuleDirective(SphinxDirective):
    """Register a Cython module target, like Python's ``py:module``."""

    has_content = True
    required_arguments = 1
    optional_arguments = 0
    final_argument_whitespace = False
    option_spec: ClassVar[OptionSpec] = {
        "synopsis": directives.unchanged,
        "platform": directives.unchanged,
        "deprecated": directives.flag,
        "no-index": directives.flag,
        "no-index-entry": directives.flag,
        "noindex": directives.flag,
        # A second module name that resolves to this module's target.
        "canonical": directives.unchanged,
        # Internal: emitted by autocython and automodule; see ``register_module``.
        "auto": directives.flag,
        # ``module``: also register the module in the py domain (autocython writes it
        # for modules with a .pyx).
        "python-type": directives.unchanged,
    }

    def run(self) -> list[nodes.Node]:
        if "noindex" in self.options:
            self.options.setdefault("no-index", None)
        name = self.arguments[0].strip()
        if not name or not all(part.isidentifier() for part in name.split(".")):
            logger.warning(
                "Invalid Cython module name %r.", name, location=self.get_location()
            )
            return []
        python = (
            _python_type_option(
                self.options,
                frozenset({PYTHON_MODULE_TYPE}),
                "module",
                self.get_location(),
            )
            is not None
        )
        _set_current_module(self.env, name)
        if python:
            # As ``py:module``: short ``py`` roles on the rest of the page find it.
            self.env.ref_context["py:module"] = name
            logger.debug(
                "Current Python module in %s is %s",
                self.env.current_document.docname,
                name,
            )
        content = self.parse_content_to_nodes(allow_section_headings=True)
        if "no-index" in self.options:
            logger.debug("Cython module %s is not indexed (no-index)", name)
            return content

        domain = self.env.domains[CythonDomain.name]
        anchor = _target_id("module", name, "")
        target = nodes.target("", "", ids=[anchor], ismod=True)
        self.set_source_info(target)
        module = CythonModule(
            name,
            self.env.current_document.docname,
            anchor,
            synopsis=self.options.get("synopsis", ""),
            platform=self.options.get("platform", ""),
            deprecated="deprecated" in self.options,
            explicit="auto" not in self.options,
            python=python,
        )
        owns = domain.register_module(module, target)
        self._note_canonical(domain, name, target)
        if not owns:
            return content
        if anchor in self.state.document.ids:
            # A hand-written directive took over an automatic target on this page.
            logger.debug("Cython module %s already has its target on this page", name)
            return content
        self.state.document.note_explicit_target(target)
        result: list[nodes.Node] = []
        if "no-index-entry" not in self.options:
            result.append(
                addnodes.index(
                    entries=[("single", f"{name} (module)", anchor, "", None)]
                )
            )
        return [*result, target, *content]


    def _note_canonical(
        self, domain: CythonDomain, name: str, location: nodes.Node
    ) -> None:
        """Register ``:canonical:`` as an alias of the module's target, wherever it is."""
        canonical = self.options.get("canonical", "").strip()
        if not canonical or canonical == name:
            return
        if not _is_dotted(canonical):
            logger.warning(
                "Invalid Cython canonical name %r.", canonical, location=self.get_location()
            )
            return
        owner = domain.modules.get(name)
        if owner is None:
            logger.debug("Cython module %s has no target; alias %s skipped", name, canonical)
            return
        domain.note_object(
            canonical,
            "module",
            "",
            owner.anchor,
            location,
            aliased=True,
            docname=owner.docname,
        )


class CythonCurrentModuleDirective(SphinxDirective):
    """Set the current Cython module without a target, like ``py:currentmodule``.

    ``None`` clears it.
    """

    has_content = False
    required_arguments = 1
    optional_arguments = 0
    final_argument_whitespace = False
    option_spec: ClassVar[OptionSpec] = {}

    def run(self) -> list[nodes.Node]:
        name = self.arguments[0].strip()
        if name == "None":
            _set_current_module(self.env, None)
            return []
        if not all(part.isidentifier() for part in name.split(".")):
            logger.warning(
                "Invalid Cython module name %r.", name, location=self.get_location()
            )
            return []
        _set_current_module(self.env, name)
        return []


class CythonModuleIndex(Index):
    """The Cython Module Index: documented modules with synopsis and platform.

    A deliberate simplification of Python's module index: one flat list grouped by
    first letter, without submodule nesting or ``modindex_common_prefix``.
    """

    name = "modindex"
    localname = "Cython Module Index"
    shortname = "modules"

    def generate(
        self, docnames: Iterable[str] | None = None
    ) -> tuple[list[tuple[str, list[IndexEntry]]], bool]:
        wanted = set(docnames) if docnames is not None else None
        modules = sorted(
            (
                self.domain.module_entry(module.name)
                for module in self.domain.modules.values()
                if wanted is None or module.docname in wanted
            ),
            key=lambda module: module.name.lower(),
        )
        content: dict[str, list[IndexEntry]] = {}
        for module in modules:
            content.setdefault(module.name[0].lower(), []).append(
                IndexEntry(
                    module.name,
                    0,
                    module.docname,
                    module.anchor,
                    module.platform,
                    _("Deprecated") if module.deprecated else "",
                    module.synopsis,
                )
            )
        logger.debug("Generated the Cython module index with %d module(s)", len(modules))
        return sorted(content.items()), False


# Object types whose signature may carry constructor parameters.
_CLASS_TYPES = frozenset({"class", "type", "exception"})
# The separators that may follow the name in signatures such as ``property x: int``,
# ``RED = 1`` and Python data ``X: int = 1``. The spaces of the data and field separators
# keep C++ ``::`` type names whole.
NAME_SEPARATORS: dict[str, tuple[str, ...]] = {
    "data": (": ", " = "),
    "field": (": ", " = "),
    "property": (":",),
    "enumerator": ("=",),
}
# The role of the Bases line; an undocumented base is not a broken reference.
_BASE_ROLE = "base"
# Any object type, like ``py:obj``; a missing target is plain text without a warning.
_OBJ_ROLE = "obj"
# Roles whose missing target is shown as text without a warning.
_SILENT_ROLES = frozenset({_BASE_ROLE, _OBJ_ROLE})
# Signature type links: a ``cython:type`` pending_xref marked with this attribute
# resolves to any type-like object, and is silent when nothing matches.
SIGNATURE_TYPE_KEY = "cython:signature-type"
_SIGNATURE_SCOPE_KEY = "cython:signature-scope"
_SIGNATURE_MODULE_KEY = "cython:signature-module"
_SIGNATURE_IMPORTED_KEY = "cython:signature-imported"
_SIGNATURE_WRITTEN_KEY = "cython:signature-written"
_SIGNATURE_TYPE_OBJECTS = ("type", "struct", "union", "enum", "ctypedef", "class", "exception")
# Signature value links: a ``cython:obj`` pending_xref marked with this attribute
# resolves to any object, and is silent when nothing matches.
SIGNATURE_VALUE_KEY = "cython:signature-value"
# The object whose signature holds the value; a value never links to it.
_SIGNATURE_OWNER_KEY = "cython:signature-owner"
# Value lookup order when one name matches several objects: constants first.
_SIGNATURE_VALUE_OBJECTS = (
    "data", "enumerator", "field", "property", "function", "decorator",
    "class", "exception", "type", "struct", "union", "enum", "ctypedef", "module",
)  # fmt: skip


class CythonDomain(Domain):
    """Cross-reference domain for Cython and Python declarations."""

    name = "cython"
    label = "Cython"
    data_version = 6
    initial_data: ClassVar[dict[str, Any]] = {
        "objects": {},
        "modules": {},
        "module_notes": {},
        "sources": {},
        # The py domain entries the Python domain bridge wrote; rebuilt by the bridge
        # in the main process after merging, so never merged or purged here.
        "python_bridge": {},
    }
    object_types = {
        "module": ObjType("Cython module", "mod"),
        "function": ObjType("Cython function", "func"),
        "class": ObjType("Python class", "class", "base"),
        "type": ObjType("Cython extension type", "type", "base"),
        "field": ObjType("Cython field", "field", "attr"),
        "property": ObjType("Cython property", "prop", "attr"),
        "data": ObjType("Cython variable", "data"),
        "struct": ObjType("C struct", "struct", "type"),
        "union": ObjType("C union", "union", "type"),
        "enum": ObjType("C enum", "enum", "type"),
        # An anonymous enum's values are module constants: ``data`` links them too.
        "enumerator": ObjType("C enumerator", "enumerator", "data"),
        "ctypedef": ObjType("C typedef", "ctypedef", "type"),
        # A Python class or a ``cdef class`` deriving from an exception, as autodoc.
        "exception": ObjType("Exception class", "exc", "class", "base"),
        "decorator": ObjType("Cython decorator", "deco"),
    }
    directives = {
        **{name: CythonObjectDescription for name in object_types if name != "module"},
        "module": CythonModuleDirective,
        "currentmodule": CythonCurrentModuleDirective,
    }
    roles = {
        "mod": XRefRole(),
        "func": XRefRole(fix_parens=True),
        "class": XRefRole(),
        "type": XRefRole(),
        "field": XRefRole(),
        "attr": XRefRole(),
        "prop": XRefRole(),
        "data": XRefRole(),
        "struct": XRefRole(),
        "union": XRefRole(),
        "enum": XRefRole(),
        "enumerator": XRefRole(),
        "ctypedef": XRefRole(),
        "exc": XRefRole(),
        "deco": XRefRole(),
        # The Bases line: a class or type that is not documented anywhere is shown
        # as text without a warning, like autodoc's ``py:class`` outside nitpicky.
        "base": XRefRole(),
        # Any object type, as ``py:obj``; used by ``cython:autosummary`` tables.
        "obj": XRefRole(),
    }

    indices = [CythonModuleIndex]

    @property
    def objects(self) -> dict[str, CythonObject]:
        return self.data.setdefault("objects", {})

    @property
    def sources(self) -> dict[tuple[str, str], CythonSource]:
        """Source blocks by ``(qualified_name, docname)``; pages choose the owner."""
        return self.data.setdefault("sources", {})

    def note_source(self, record: CythonSource) -> bool:
        """Store ``record`` unless its page already has one for the same object."""
        key = (record.qualified_name, record.docname)
        if key in self.sources:
            logger.debug("Source block of %s already recorded in %s", *key)
            return False
        self.sources[key] = record
        return True

    @property
    def python_bridge(self) -> dict[tuple[str, str], Any]:
        """The py domain entries the bridge wrote, keyed ``("object" | "module", name)``."""
        return self.data.setdefault("python_bridge", {})

    @property
    def modules(self) -> dict[str, CythonModule]:
        """The directive that owns each module's target, with its own fields."""
        return self.data.setdefault("modules", {})

    @property
    def module_notes(self) -> dict[str, dict[str, CythonModule]]:
        """Per module and page, the directives that do not own the target.

        They are kept by page, not folded into the owner, so that they merge from
        parallel readers and are purged and re-read with their own page.
        """
        return self.data.setdefault("module_notes", {})

    def module_entry(self, name: str) -> CythonModule:
        """The owner's record with empty index fields filled from the other pages."""
        entry = self.modules[name]
        for docname, note in sorted(self.module_notes.get(name, {}).items()):
            entry = entry.filled_from(note)
            logger.debug("Cython module %s: index fields from %s: %s", name, docname, entry)
        return entry

    def _note_module(self, module: CythonModule) -> None:
        """Keep a directive that does not own the module's target."""
        notes = self.module_notes.setdefault(module.name, {})
        prior = notes.get(module.docname)
        notes[module.docname] = prior.filled_from(module) if prior else module
        logger.debug(
            "Noted Cython module %s from %s for the index", module.name, module.docname
        )

    def register_module(self, module: CythonModule, location: nodes.Node) -> bool:
        """Register a module target; return whether this directive owns it now.

        The first directive for a module owns its target. A later automatic one
        (autocython, automodule) only fills in index fields the owner left empty; a
        hand-written ``cython:module`` takes over an automatic target, and a second
        hand-written one is a duplicate.
        """
        existing = self.modules.get(module.name)
        if existing is None:
            if not self.note_object(module.name, "module", "", module.anchor, location):
                return False
            self.modules[module.name] = module
            logger.debug("Registered Cython module %s", module)
            return True
        if not module.explicit:
            logger.debug(
                "Cython module %s already has a target in %s", module.name, existing.docname
            )
            self._note_module(module)
            return False
        if existing.explicit:
            # Warns about the duplicate target.
            self.note_object(module.name, "module", "", module.anchor, location)
            return False
        self._note_module(existing)
        self._own_module(module)
        logger.debug(
            "Hand-written Cython module %s takes over the automatic target in %s",
            module.name,
            existing.docname,
        )
        return True

    def _own_module(self, module: CythonModule) -> None:
        """Store ``module`` and point its object target at it."""
        self.modules[module.name] = module
        self.objects[_object_key(module.name, "module", "")] = CythonObject(
            qualified_name=module.name,
            object_type="module",
            signature="",
            docname=module.docname,
            anchor=module.anchor,
        )

    def note_object(
        self,
        qualified_name: str,
        object_type: str,
        signature: str,
        anchor: str,
        location: nodes.Node,
        *,
        aliased: bool = False,
        docname: str | None = None,
        python_type: str | None = None,
    ) -> bool:
        """Register a target; return whether it was stored.

        ``python_type`` is the py domain object type the bridge registers it as too.

        An alias (``aliased``) points at the object at ``docname`` (by default the
        current page) and ``anchor``. A documented name replaces an alias under the
        same key; an alias never replaces another record.
        """
        key = _object_key(qualified_name, object_type, signature)
        current = self.env.current_document.docname
        record = CythonObject(
            qualified_name=qualified_name,
            object_type=object_type,
            signature=signature,
            docname=docname or current,
            anchor=anchor,
            aliased=aliased,
            noted_in=current if aliased else None,
            python_type=python_type,
        )
        existing = self.objects.get(key)
        if existing is not None and _keeps_existing(existing, record):
            return False
        if existing is not None and existing.aliased and not aliased:
            logger.debug(
                "Cython target %s (%s) in %s replaces its alias from %s",
                qualified_name,
                object_type,
                record.docname,
                existing.noted_in,
            )
        elif existing is not None:
            logger.debug(
                "Duplicate Cython target %s (%s), first documented in %s",
                qualified_name,
                object_type,
                existing.docname,
            )
            logger.warning(
                "Duplicate Cython target %s (%s); first documented in %s.",
                qualified_name,
                object_type,
                existing.docname,
                location=location,
            )
            return False

        self.objects[key] = record
        if aliased:
            logger.debug(
                "Registered Cython alias %s -> %s#%s (%s)",
                qualified_name,
                record.docname,
                anchor,
                object_type,
            )
        else:
            logger.debug(
                "Registered Cython target %s (%s) in %s",
                qualified_name,
                object_type,
                record.docname,
            )
        return True

    def clear_doc(self, docname: str) -> None:
        logger.debug("Purging Cython domain objects from %s", docname)
        # An alias belongs to the page whose directive wrote it, which may point at
        # another page's target (a module documented on several pages); that page
        # is not re-read when only the target's page changes, so the alias stays.
        stale_keys = [
            key
            for key, obj in self.objects.items()
            if (obj.noted_in if obj.aliased else obj.docname) == docname
        ]
        kept_aliases = [
            obj.qualified_name
            for obj in self.objects.values()
            if obj.aliased and obj.docname == docname and obj.noted_in != docname
        ]
        if kept_aliases:
            logger.debug(
                "Keeping Cython alias(es) %s that point at %s but were written elsewhere",
                kept_aliases,
                docname,
            )
        for key in stale_keys:
            del self.objects[key]
        logger.debug(
            "Purged %d Cython domain object(s) from %s", len(stale_keys), docname
        )
        stale_modules = [
            name for name, module in self.modules.items() if module.docname == docname
        ]
        for name in stale_modules:
            del self.modules[name]
        logger.debug("Purged %d Cython module(s) from %s", len(stale_modules), docname)
        stale_sources = [key for key in self.sources if key[1] == docname]
        for key in stale_sources:
            del self.sources[key]
        logger.debug("Purged %d Cython source block(s) from %s", len(stale_sources), docname)
        for name, notes in list(self.module_notes.items()):
            if notes.pop(docname, None) is not None:
                logger.debug("Purged the Cython module %s note of %s", name, docname)
            if not notes:
                del self.module_notes[name]

    def merge_domaindata(
        self, docnames: Set[str], otherdata: dict[str, Any]
    ) -> None:
        logger.debug("Merging Cython domain data for %d document(s)", len(docnames))
        other_objects = otherdata.get("objects", {})
        if not isinstance(other_objects, dict):
            raise TypeError("Invalid Cython domain data: 'objects' must be a mapping.")

        merged_count = 0
        for key, obj in other_objects.items():
            if not isinstance(obj, CythonObject):
                raise TypeError("Invalid Cython domain data: unexpected object record.")
            if obj.aliased:
                if obj.noted_in not in docnames:
                    continue
            elif obj.docname not in docnames:
                continue
            elif obj.object_type == "module":
                continue  # Merged with the module data in ``_merge_modules``.
            existing = self.objects.get(key)
            if existing is not None and _keeps_existing(existing, obj):
                continue
            if (
                existing is not None
                and not existing.aliased
                and existing.docname != obj.docname
            ):
                logger.debug(
                    "Duplicate Cython target %s while merging %s and %s",
                    obj.qualified_name,
                    existing.docname,
                    obj.docname,
                )
                logger.warning(
                    "Duplicate Cython target %s while merging documentation.",
                    obj.qualified_name,
                    location=(obj.docname, None),
                )
                continue
            self.objects[key] = obj
            merged_count += 1
        logger.debug("Merged %d Cython domain object(s)", merged_count)
        self._merge_sources(docnames, otherdata)
        self._merge_modules(docnames, otherdata)

    def _merge_sources(self, docnames: Set[str], otherdata: dict[str, Any]) -> None:
        other_sources = otherdata.get("sources", {})
        if not isinstance(other_sources, dict):
            raise TypeError("Invalid Cython domain data: 'sources' must be a mapping.")
        merged = 0
        for key, record in other_sources.items():
            if not isinstance(record, CythonSource):
                raise TypeError("Invalid Cython domain data: unexpected source record.")
            if record.docname in docnames:
                self.sources[key] = record
                merged += 1
        logger.debug("Merged %d Cython source block(s)", merged)

    def _merge_modules(self, docnames: Set[str], otherdata: dict[str, Any]) -> None:
        """Merge module targets by the rules of ``register_module``."""
        other_modules = otherdata.get("modules", {})
        if not isinstance(other_modules, dict):
            raise TypeError("Invalid Cython domain data: 'modules' must be a mapping.")
        merged_count = 0
        for name, module in other_modules.items():
            if not isinstance(module, CythonModule):
                raise TypeError("Invalid Cython domain data: unexpected module record.")
            if module.docname not in docnames:
                continue
            existing = self.modules.get(name)
            if existing is None or existing.docname == module.docname:
                self._own_module(module)
            elif not module.explicit:
                logger.debug(
                    "Cython module %s from %s already has a target in %s",
                    name,
                    module.docname,
                    existing.docname,
                )
                self._note_module(module)
            elif existing.explicit:
                logger.warning(
                    "Duplicate Cython target %s (module); first documented in %s.",
                    name,
                    existing.docname,
                    location=(module.docname, None),
                )
                continue
            else:
                logger.debug(
                    "Hand-written Cython module %s in %s takes over the target in %s",
                    name,
                    module.docname,
                    existing.docname,
                )
                self._note_module(existing)
                self._own_module(module)
            merged_count += 1
        logger.debug("Merged %d Cython module(s)", merged_count)
        self._merge_module_notes(docnames, otherdata)

    def _merge_module_notes(self, docnames: Set[str], otherdata: dict[str, Any]) -> None:
        """Merge the directives of the merged pages that do not own a module target."""
        other_notes = otherdata.get("module_notes", {})
        if not isinstance(other_notes, dict):
            raise TypeError("Invalid Cython domain data: 'module_notes' must be a mapping.")
        for notes in other_notes.values():
            for docname, module in notes.items():
                if not isinstance(module, CythonModule):
                    raise TypeError("Invalid Cython domain data: unexpected module note.")
                if docname in docnames:
                    self._note_module(module)

    def resolve_xref(
        self,
        env: BuildEnvironment,
        fromdocname: str,
        builder: Builder,
        typ: str,
        target: str,
        node: pending_xref,
        contnode: nodes.Element,
    ) -> nodes.reference | None:
        logger.debug("Resolving Cython %s cross-reference to %r", typ, target)
        if node.get(SIGNATURE_TYPE_KEY) or node.get(SIGNATURE_VALUE_KEY):
            signature_target = self._signature_target(node)
            if signature_target is None:
                return None
            return make_refnode(
                builder,
                fromdocname,
                signature_target.docname,
                signature_target.anchor,
                contnode,
                signature_target.qualified_name,
            )
        if typ == _OBJ_ROLE:
            # ``objtypes_for_role`` knows no object type for ``obj``: it matches all.
            object_types = list(self.object_types)
        else:
            object_types = self.objtypes_for_role(typ) or []
        candidates = self._candidates(object_types, target)

        if not candidates:
            logger.debug("No Cython target found for %s:%s", typ, target)
            if typ in _SILENT_ROLES:
                logger.debug(
                    "Cython %s target %r is not documented; showing it as text "
                    "without a link",
                    typ,
                    target,
                )
                return None
            logger.warning(
                "Unresolved Cython %s cross-reference to %r.",
                typ,
                target,
                location=node,
            )
            return None

        if len(candidates) > 1:
            # A role's own object type wins: ``type`` prefers an extension type
            # over a C struct of the same name, as ``class`` prefers a class.
            primary = [
                obj
                for obj in candidates
                if self.object_types[obj.object_type].roles[0] == typ
            ]
            if len(primary) == 1:
                logger.debug(
                    "Cython %s:%s prefers the %s %s",
                    typ,
                    target,
                    primary[0].object_type,
                    primary[0].qualified_name,
                )
                candidates = primary
        if len(candidates) > 1:
            names = sorted({obj.qualified_name for obj in candidates})
            logger.debug(
                "Cython cross-reference %s:%s has %d candidates",
                typ,
                target,
                len(candidates),
            )
            logger.warning(
                "Ambiguous Cython %s cross-reference to %r: %s.",
                typ,
                target,
                ", ".join(names),
                location=node,
            )
            return None

        obj = candidates[0]
        logger.debug(
            "Resolved Cython %s:%s to %s in %s#%s",
            typ,
            target,
            obj.qualified_name,
            obj.docname,
            obj.anchor,
        )
        return make_refnode(
            builder,
            fromdocname,
            obj.docname,
            obj.anchor,
            contnode,
            obj.qualified_name,
        )

    def resolve_any_xref(
        self,
        env: BuildEnvironment,
        fromdocname: str,
        builder: Builder,
        target: str,
        node: pending_xref,
        contnode: nodes.Element,
    ) -> list[tuple[str, nodes.reference]]:
        """Return every Cython object ``target`` names, as the Python domain does.

        Sphinx's ``any`` role links a single match and warns about none or several, so
        nothing is reported here.
        """
        results: list[tuple[str, nodes.reference]] = []
        answered = _python_any_answers(env, target, node) if self.python_bridge else {}
        for obj in self._candidates(self.object_types, target):
            bridged = self.python_bridge.get(("object", obj.qualified_name))
            if (
                bridged is not None
                and answered.get(obj.qualified_name) == bridged
                and bridged.docname == obj.docname
                and bridged.node_id == obj.anchor
            ):
                # The py domain finds it too; one match keeps ``any`` unambiguous.
                logger.debug(
                    "Cython any-reference %r: %s is answered by the py domain",
                    target,
                    obj.qualified_name,
                )
                continue
            role = self.role_for_objtype(obj.object_type)
            if role is None:
                logger.debug("Cython %s has no role for the any role", obj.object_type)
                continue
            reference = make_refnode(
                builder,
                fromdocname,
                obj.docname,
                obj.anchor,
                contnode,
                obj.qualified_name,
            )
            results.append((f"cython:{role}", reference))
        logger.debug("Cython any-reference %r: %d match(es)", target, len(results))
        return results

    def _signature_target(self, node: pending_xref) -> CythonObject | None:
        """Resolve a type or value name in a signature, or return None to show it as
        text."""
        kind = "value" if node.get(SIGNATURE_VALUE_KEY) else "type"
        object_types = (
            _SIGNATURE_VALUE_OBJECTS if kind == "value" else _SIGNATURE_TYPE_OBJECTS
        )
        ordered = self._sorted_objects(object_types)
        owner = node.get(_SIGNATURE_OWNER_KEY, "")
        word = node.get(_SIGNATURE_WRITTEN_KEY) or node["reftarget"]
        imported = node.get(_SIGNATURE_IMPORTED_KEY)
        if imported:
            found = _exact_object(imported, ordered, owner)
            if found is not None:
                logger.debug(
                    "Cython signature %s %r is the imported %s", kind, word, imported
                )
                return found
        scope = node.get(_SIGNATURE_SCOPE_KEY, "")
        while scope:
            found = _exact_object(f"{scope}.{word}", ordered, owner)
            if found is not None:
                logger.debug(
                    "Cython signature %s %r found in scope %s", kind, word, scope
                )
                return found
            scope = scope.rpartition(".")[0]
        found = _exact_object(word, ordered, owner)
        if found is not None:
            logger.debug("Cython signature %s %r is fully qualified", kind, word)
            return found
        module = node.get(_SIGNATURE_MODULE_KEY)
        if module:
            found = _exact_object(f"{module}.{word}", ordered, owner)
            if found is not None:
                logger.debug(
                    "Cython signature %s %r found in module %s", kind, word, module
                )
                return found
        if not imported:
            matches = {
                obj.qualified_name: obj
                for obj in _without_shadowed_aliases(
                    [
                        obj
                        for obj in ordered
                        if obj.qualified_name.endswith(f".{word}")
                        and obj.qualified_name != owner
                    ]
                )
            }
            if len(matches) == 1:
                found = next(iter(matches.values()))
                logger.debug(
                    "Cython signature %s %r is the only match %s",
                    kind,
                    word,
                    found.qualified_name,
                )
                return found
            if matches:
                logger.debug(
                    "Cython signature %s %r is ambiguous: %s", kind, word, sorted(matches)
                )
                return None
        logger.debug(
            "Cython signature %s %r is not documented; showing it as text", kind, word
        )
        return None

    def _sorted_objects(self, object_types: tuple[str, ...]) -> list[CythonObject]:
        """Objects of ``object_types`` in a deterministic order: documented names before
        aliases, then the order of ``object_types``, docname, anchor."""
        return sorted(
            (obj for obj in self.objects.values() if obj.object_type in object_types),
            key=lambda obj: (
                obj.aliased,
                object_types.index(obj.object_type),
                obj.docname,
                obj.anchor,
            ),
        )

    def _candidates(self, object_types: Iterable[str], target: str) -> list[CythonObject]:
        """Objects of ``object_types`` named ``target``, else ending with ``.target``."""
        wanted = set(object_types)
        typed_objects = [
            obj for obj in self.objects.values() if obj.object_type in wanted
        ]
        candidates = [obj for obj in typed_objects if obj.qualified_name == target]
        if not candidates:
            candidates = [
                obj
                for obj in typed_objects
                if obj.qualified_name.endswith(f".{target}")
            ]
        return _without_shadowed_aliases(candidates)

    def get_objects(self) -> Iterator[tuple[str, str, str, str, str, int]]:
        logger.debug("Enumerating %d Cython domain object(s)", len(self.objects))
        for obj in sorted(
            self.objects.values(),
            key=lambda item: (
                item.qualified_name,
                item.object_type,
                item.signature,
                item.docname,
            ),
        ):
            yield (
                obj.qualified_name,
                obj.qualified_name,
                obj.object_type,
                obj.docname,
                obj.anchor,
                _object_priority(obj),
            )
        logger.debug("Finished enumerating Cython domain objects")


def _keeps_existing(existing: CythonObject, new: CythonObject) -> bool:
    """Whether ``existing`` stays when ``new`` has the same key (aliases lose)."""
    if not new.aliased:
        return False
    logger.debug(
        "Cython alias %s (%s) from %s skipped: %s already has that name",
        new.qualified_name,
        new.object_type,
        new.noted_in,
        "an alias" if existing.aliased else "a documented object",
    )
    return True


def _signature_xref(
    name_span: TypeNameSpan,
    *,
    is_value: bool,
    scope: str,
    module: str,
    imports: dict[str, str],
    owner: str,
) -> addnodes.pending_xref:
    """Return the cross-reference of a type name or a value in a signature."""
    word = name_span.name
    first = word.split(".", 1)[0]
    imported = imports.get(first)
    if imported is not None:
        imported += word[len(first) :]
    xref = addnodes.pending_xref(
        "",
        nodes.Text(word),
        refdomain=CythonDomain.name,
        reftype=_OBJ_ROLE if is_value else "type",
        reftarget=imported or word,
        refexplicit=False,
        refwarn=False,
    )
    if is_value:
        xref[SIGNATURE_VALUE_KEY] = True
        xref[_SIGNATURE_OWNER_KEY] = owner
    else:
        xref[SIGNATURE_TYPE_KEY] = True
    xref[_SIGNATURE_WRITTEN_KEY] = word
    xref[_SIGNATURE_SCOPE_KEY] = scope
    xref[_SIGNATURE_MODULE_KEY] = module
    if imported is not None:
        xref[_SIGNATURE_IMPORTED_KEY] = imported
    return xref


def _exact_object(
    name: str, ordered: list[CythonObject], owner: str = ""
) -> CythonObject | None:
    """Return the first object of ``ordered`` named exactly ``name``, except ``owner``."""
    for obj in ordered:
        if obj.qualified_name == name and obj.qualified_name != owner:
            return obj
    return None


def _without_shadowed_aliases(objects: list[CythonObject]) -> list[CythonObject]:
    """Drop each alias whose documented object is also in ``objects``."""
    documented = {(obj.docname, obj.anchor) for obj in objects if not obj.aliased}
    kept = [
        obj
        for obj in objects
        if not (obj.aliased and (obj.docname, obj.anchor) in documented)
    ]
    if len(kept) != len(objects):
        logger.debug(
            "Dropped %d Cython alias(es) of candidates also found by their own name",
            len(objects) - len(kept),
        )
    return kept


def _object_priority(obj: CythonObject) -> int:
    """Search priority: aliases stay in ``objects.inv`` but out of the search index."""
    if obj.aliased:
        return -1
    return 0 if obj.object_type == "module" else 1


def _is_dotted(name: str) -> bool:
    return bool(name) and all(part.isidentifier() for part in name.split("."))


def _python_any_answers(
    env: BuildEnvironment, target: str, node: pending_xref
) -> dict[str, Any]:
    """The py domain entries its ``any`` resolution returns for ``target``, by name.

    It searches as ``PythonDomain.resolve_any_xref`` does, and drops aliased entries
    when several names match; the bridge's entries are aliased.
    """
    python = env.get_domain("py")
    matches = python.find_obj(  # type: ignore[attr-defined]
        env, node.get("py:module"), node.get("py:class"), target, None, 1
    )
    several = len(matches) > 1
    return {name: entry for name, entry in matches if not (several and entry.aliased)}


def register_domain(app: Sphinx) -> None:
    """Register the Cython object domain with Sphinx."""
    logger.debug("Registering the Cython domain")
    app.add_domain(CythonDomain)
    app.connect("object-description-transform", filter_meta_fields)


def filter_meta_fields(
    app: Sphinx, domain: str, objtype: str, content: nodes.Element
) -> None:
    """Remove ``:meta ...:`` docstring fields, as the Python domain does for ``py``."""
    if domain != CythonDomain.name:
        return
    for node in content:
        if not isinstance(node, nodes.field_list):
            continue
        # Removing items while iterating needs reversed().
        for field in reversed(node.children):
            field_name = field[0].astext().strip()
            if field_name == "meta" or field_name.startswith("meta "):
                logger.debug("Removing the %r field from a Cython %s", field_name, objtype)
                node.remove(field)


def split_name_part(signature: str, object_type: str) -> tuple[str, str]:
    """Split a signature at the earliest separator after the name.

    Returns ``(head, rest)``; ``rest`` starts with the separator, or is empty.
    """
    separators = NAME_SEPARATORS.get(object_type, ())
    found = [
        index
        for index in (signature.find(separator) for separator in separators)
        if index >= 0
    ]
    if not found:
        return signature, ""
    index = min(found)
    return signature[:index], signature[index:]


def _name_head(signature: str, object_type: str) -> str:
    """Return the part of a signature that ends with the object's name."""
    if object_type == "function":
        if "(" not in signature:
            return ""
        return signature.split("(", maxsplit=1)[0]
    if object_type == "decorator":
        # ``name`` or ``name(params)``; a hand-written argument may start with ``@``.
        return signature.split("(", maxsplit=1)[0].strip().removeprefix("@")
    if object_type in _CLASS_TYPES:
        return signature.split("(", maxsplit=1)[0]
    if object_type in NAME_SEPARATORS:
        logger.debug(
            "Cython %s name ends at the first of %r",
            object_type,
            NAME_SEPARATORS[object_type],
        )
        return split_name_part(signature, object_type)[0]
    return signature


def _name_span(signature: str, object_type: str, name: str) -> tuple[int, int] | None:
    """Return where the shown name ends the signature's head, or None."""
    if object_type == "decorator":
        return None
    head = _name_head(signature, object_type).rstrip()
    before = head[: len(head) - len(name)]
    if name and head.endswith(name) and (not before or before[-1] in " \t*&"):
        return len(head) - len(name), len(head)
    logger.debug(
        "Name %r not found at the end of the %s signature %r", name, object_type, signature
    )
    return None


def _source_lines(value: str | None) -> tuple[int, int] | None:
    """Return the ``(first, last)`` lines of a ``source-lines`` option value."""
    if not value:
        return None
    try:
        start, end = (int(part) for part in value.split("-"))
    except ValueError:
        logger.debug("Ignoring source lines %r", value)
        return None
    return start, end


def _qualified_name(signature: str, object_type: str) -> str:
    logger.debug("Extracting Cython %s name from signature %r", object_type, signature)
    prefix = _name_head(signature, object_type)
    parts = prefix.split()
    if not parts:
        logger.debug("No qualified Cython name found in signature %r", signature)
        return ""
    name = parts[-1]
    if not all(component.isidentifier() for component in name.split(".")):
        logger.debug("Invalid qualified Cython name %r", name)
        return ""
    logger.debug("Extracted Cython qualified name %s", name)
    return name


def _signature_with_display_name(
    signature: str,
    qualified_name: str,
    display_name: str,
    object_type: str,
) -> str:
    # A decorator's head drops its ``@``; offsets here index the raw signature.
    if object_type == "decorator":
        header = signature.partition("(")[0]
    else:
        header = _name_head(signature, object_type)

    name_start = header.rfind(qualified_name)
    if name_start < 0:
        raise ValueError(
            f"Canonical Cython name {qualified_name!r} is missing from signature."
        )
    name_end = name_start + len(qualified_name)
    return f"{signature[:name_start]}{display_name}{signature[name_end:]}"


def _object_key(qualified_name: str, object_type: str, signature: str) -> str:
    key = f"{object_type}\0{qualified_name}\0{signature}"
    logger.debug("Created Cython object key for %s (%s)", qualified_name, object_type)
    return key


def _target_id(object_type: str, qualified_name: str, signature: str) -> str:
    identity = _object_key(qualified_name, object_type, signature)
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    target_id = f"cython-{object_type}-{digest}"
    logger.debug(
        "Generated stable Cython target %s for %s (%s)",
        target_id,
        qualified_name,
        object_type,
    )
    return target_id
