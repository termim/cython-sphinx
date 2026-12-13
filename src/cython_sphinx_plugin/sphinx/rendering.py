"""Generate Cython domain directives for parser-backed declarations."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Set
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace

from docutils import languages, nodes
from docutils.parsers.rst import states
from docutils.statemachine import StringList
from sphinx.application import Sphinx
from sphinx.util import logging

from cython_sphinx_plugin.cython_core.model import Declaration
from cython_sphinx_plugin.services.class_content import (
    ClassContent,
    class_docstring,
    constructor_parameters,
    split_docstring_signatures,
)
from cython_sphinx_plugin.services.cython_documentation_service import (
    DocumentationEntry,
    hides_value,
)
from cython_sphinx_plugin.services.inheritance import (
    DocstringSource,
    ResolvedBase,
    docstring_offset,
    is_class,
    short_name,
)
from cython_sphinx_plugin.services.type_aliases import apply_type_aliases
from cython_sphinx_plugin.services.type_hints import declaration_type_hints
from cython_sphinx_plugin.sphinx.domains import split_name_part
from cython_sphinx_plugin.sphinx.source_links import source_page_name, source_relative_name
from cython_sphinx_plugin.sphinx.events import (
    CythonEventOptions,
    event_what,
    process_bases,
    process_docstring,
    process_signature,
)

logger = logging.getLogger(__name__)

KIND_DIRECTIVES = {
    "function": "function",
    "python_class": "class",
    "extension_type": "type",
    "field": "field",
    "property": "property",
    "variable": "data",
    "struct": "struct",
    "union": "union",
    "enum": "enum",
    "enumerator": "enumerator",
    "ctypedef": "ctypedef",
    "exception": "exception",
}
# The py domain object type of a Python-visible object, by cython directive; a
# function is a method, class method or static method inside a class.
_PYTHON_TYPES = {
    "class": "class",
    "type": "class",
    "exception": "exception",
    "property": "property",
    "field": "attribute",
    "data": "data",
    "decorator": "function",
}


def _python_type(declaration: Declaration, directive_name: str) -> str | None:
    """Return the py domain object type of a Python-visible ``declaration``."""
    if directive_name != "function":
        return _PYTHON_TYPES.get(directive_name)
    if declaration.member_parent is None:
        return "function"
    if "staticmethod" in declaration.markers:
        return "staticmethod"
    if "classmethod" in declaration.markers:
        return "classmethod"
    return "method"
# autodoc's attributes and properties: a docstring signature line is removed, and
# only its return annotation is kept (Sphinx 9.3 ``_dynamic/_signatures.py``).
_ATTRIBUTE_KINDS = frozenset({"field", "property", "enumerator"})
# autodoc's ``data`` and ``type``: docstrings are never scanned for a signature.
_UNSCANNED_KINDS = frozenset({"variable", "ctypedef", "struct", "union", "enum"})
# Kinds whose header keeps its type in ``description`` mode, as autodoc's renderer
# does; only ``none`` shows them without a type.
_HEADER_TYPE_KINDS = frozenset({"variable", "field", "property"})



@dataclass(frozen=True)
class Rendering:
    """Settings shared by every declaration one directive renders."""

    app: Sphinx
    signature_style: str
    event_options: CythonEventOptions
    index_flags: tuple[str, ...]
    content_target: str | None
    class_content: ClassContent = "class"
    class_signature: str = "mixed"
    docstring_signature: bool = True
    show_inheritance: bool = False
    class_bases: Mapping[str, tuple[ResolvedBase, ...]] = field(default_factory=dict)
    class_members: Mapping[str, tuple[Declaration, ...]] = field(default_factory=dict)
    class_mro: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    docstring_sources: Mapping[str, DocstringSource] = field(default_factory=dict)
    typehints: str = "signature"
    typehints_target: str = "all"
    # ``no-value``: drop enumerator values; ``annotation``: the target's annotation
    # text (``""`` for a bare option), set only by autodata and autoattribute.
    no_value: bool = False
    annotation: str | None = None
    # The object type of the content target when it differs from its kind:
    # ``decorator`` for ``cython:autodecorator``.
    target_object_type: str | None = None
    # ``cython_type_aliases``: names in Python annotations and the text shown for them.
    type_aliases: Mapping[str, str] = field(default_factory=dict)
    # Source locations: write each declaration's source file, block lines and file name
    # under its root as hidden options, for source links and linkcode. Source links also
    # write its source page. ``source_roots`` gives the path under its root.
    source_links: bool = False
    source_locations: bool = False
    source_roots: tuple[Path, ...] = ()
    # Imported names and the qualified names they stand for, for signature type links.
    type_imports: Mapping[str, str] = field(default_factory=dict)
    # ``(public module, source module)`` when ``cython_module_aliases`` renamed the
    # module: every object then gets its source name as ``:canonical:``.
    canonical_prefix: tuple[str, str] | None = None


@dataclass(frozen=True)
class _Prepared:
    """Signature lines and docstring lines, with locations, of one declaration."""

    target_signature: str
    signatures: list[str]
    lines: list[str]
    locations: list[tuple[str, int]]
    # JSON type hints for the description fields; None when there are none.
    type_hints: str | None = None
    # The ``:annotation:`` text shown after the name; None when there is none.
    annotation: str | None = None
    # The scope of an inherited member's type names: the class that defines it.
    type_scope: str | None = None


class DeclarationRenderer:
    """Append the domain directives of rendered entries to a StringList."""

    def __init__(
        self,
        rendering: Rendering,
        generated: StringList,
        append_content: Callable[[StringList, str], None],
    ) -> None:
        self._rendering = rendering
        self._generated = generated
        self._append_content_callback = append_content

    def _append_content(self, generated: StringList, *, indent: str) -> None:
        self._append_content_callback(generated, indent)

    def render(self, kept: tuple[DocumentationEntry, ...]) -> None:
        """Render entries, nesting members inside their class when it is rendered."""
        names = {entry.declaration.qualified_name for entry in kept}
        children: dict[str | None, list[DocumentationEntry]] = {}
        for entry in kept:
            parent = entry.declaration.member_parent
            children.setdefault(parent if parent in names else None, []).append(entry)

        def render(parent: str | None, indent: str) -> None:
            for entry in children.get(parent, ()):
                aliased = apply_type_aliases(entry.declaration, self._rendering.type_aliases)
                if aliased is not entry.declaration:
                    entry = replace(entry, declaration=aliased)
                declaration = entry.declaration
                logger.debug(
                    "Rendering %s at nesting depth %d",
                    declaration.qualified_name,
                    len(indent) // 3,
                )
                prepared = self._prepare(entry)
                if prepared is None:
                    continue
                self._header(
                    declaration, prepared, indent, python_visible=entry.python_visible
                )
                self._body(entry, prepared, indent)
                render(declaration.qualified_name, indent + "   ")
                self._generated.append("", str(declaration.source_path), declaration.line)

        render(None, "")

    def _prepare(self, entry: DocumentationEntry) -> _Prepared | None:
        """Build the signatures and docstring lines; None after a malformed signature."""
        declaration = entry.declaration
        try:
            own_signature = _qualified_signature(declaration)
        except ValueError as error:
            logger.error(
                "Malformed Cython signature for %s: %s",
                declaration.qualified_name,
                error,
                location=f"{declaration.source_path}:{declaration.line}",
            )
            return None

        lines, locations = self._docstring_parts(entry)
        untyped = self._rendering.typehints in ("description", "none")
        displayed, annotation = self._displayed_signature(
            declaration, own_signature, untyped=untyped
        )
        signatures = [displayed]
        signature_source = "declaration"
        class_kind = is_class(declaration)
        mixed = self._rendering.class_signature == "mixed"
        # autodoc reads class signatures from the docstring only in ``mixed`` mode.
        scan = (
            self._rendering.docstring_signature
            and declaration.kind not in _UNSCANNED_KINDS
            and (not class_kind or mixed)
        )
        found = (
            _split_signature_lines(
                lines, self._signature_names(declaration), is_class=class_kind
            )
            if scan
            else ()
        )
        if found:
            skipped = len(found)
            while skipped < len(lines) and not lines[skipped].strip():
                skipped += 1
            lines, locations = lines[skipped:], locations[skipped:]
            if declaration.kind in _ATTRIBUTE_KINDS:
                signatures = [_attribute_signature(declaration, displayed, found[0])]
                signature_source = "declaration, docstring signature stripped"
                logger.debug(
                    "Docstring signature of %s stripped (kept: %s)",
                    declaration.qualified_name,
                    signatures[0],
                )
            else:
                prefix = own_signature if class_kind else _signature_prefix(own_signature)
                signatures = [f"{prefix}{signature}" for signature in found]
                signature_source = "docstring"
        if signature_source == "declaration" and class_kind and mixed:
            members = self._rendering.class_members.get(declaration.qualified_name, ())
            parameters = constructor_parameters(declaration, members, typed=not untyped)
            if parameters is not None:
                signatures = [f"{own_signature}({parameters})"]
                signature_source = "constructor"
        if declaration.overloads and self._rendering.typehints != "none":
            signatures = [
                _qualified_signature(
                    replace(
                        declaration,
                        signature=(
                            overload.untyped_signature if untyped else overload.signature
                        ),
                    )
                )
                for overload in declaration.overloads
            ]
            signature_source = "overloads"
        object_type = self._target_object_type(declaration)
        what = event_what(declaration, object_type=object_type)
        logger.debug(
            "Signature source of %s: %s; event what: %s",
            declaration.qualified_name,
            signature_source,
            what,
        )

        name = declaration.qualified_name
        app, options = self._rendering.app, self._rendering.event_options
        signatures = [
            process_signature(app, what, name, options, signature)
            for signature in signatures
        ]
        if object_type == "decorator":
            signatures = [
                _decorator_signature(signature, declaration) for signature in signatures
            ]
        processed = process_docstring(app, what, name, options, list(lines))
        if len(processed) != len(lines):
            first = locations[0] if locations else _location(declaration)
            logger.debug(
                "Docstring line count of %s changed (%d -> %d); reporting at %s:%d",
                name,
                len(lines),
                len(processed),
                first[0],
                first[1] + 1,
            )
            locations = [first] * len(processed)
        return _Prepared(
            own_signature,
            signatures,
            processed,
            locations,
            self._type_hints(declaration),
            annotation,
            type_scope=entry.inherited_from,
        )

    def _displayed_signature(
        self, declaration: Declaration, own_signature: str, *, untyped: bool
    ) -> tuple[str, str | None]:
        """Return the header signature before docstring signatures, and its annotation.

        ``description`` and ``none`` drop the types of functions; only ``none`` drops
        those of variables, fields and properties. An ``:annotation:`` of the target
        replaces its type and value; ``no-value`` and ``:meta hide-value:`` drop the value
        of an enumerator or Python data. The target keeps the typed form.
        """
        name = declaration.qualified_name
        hide = self._rendering.no_value or hides_value(declaration)
        annotated = (
            self._rendering.annotation is not None
            and name == self._rendering.content_target
            and declaration.kind in _ANNOTATED_KINDS
        )
        if annotated:
            annotation = self._rendering.annotation or None
            logger.debug("Annotation of %s: %r", name, annotation)
            untyped_signature = _untyped(declaration, own_signature)
            return _without_value(untyped_signature, declaration), annotation
        if declaration.kind == "ctypedef" and declaration.value:
            # A fused type: its member types follow the name.
            logger.debug("Fused member types of %s: %s", name, declaration.value)
            return own_signature, f"({declaration.value})"
        if hide:
            if declaration.value is not None:
                logger.debug(
                    "Value of %s hidden (%s)",
                    name,
                    "no-value" if self._rendering.no_value else "meta hide-value",
                )
            own_signature = _without_value(own_signature, declaration)
        strip = untyped and (
            declaration.kind == "function"
            or (
                self._rendering.typehints == "none"
                and declaration.kind in _HEADER_TYPE_KINDS
            )
        )
        if not strip:
            return own_signature, None
        untyped_signature = _untyped(declaration, own_signature)
        if hide:
            untyped_signature = _without_value(untyped_signature, declaration)
        return untyped_signature, None

    def _type_hints(self, declaration: Declaration) -> str | None:
        """Return the JSON type hints for the description fields, if they are shown."""
        mode = self._rendering.typehints
        if mode not in ("description", "both"):
            return None
        aliases = self._rendering.type_aliases
        members = tuple(
            apply_type_aliases(member, aliases)
            for member in self._rendering.class_members.get(declaration.qualified_name, ())
        )
        hints = declaration_type_hints(declaration, members)
        if hints is None:
            return None
        payload = json.dumps(
            {
                "target": self._rendering.typehints_target,
                "parameters": [
                    [item.name, item.prefix, item.type_spelling] for item in hints.parameters
                ],
                "return": hints.return_type,
            },
            separators=(",", ":"),
        )
        logger.debug("Type hints of %s (%s): %s", declaration.qualified_name, mode, payload)
        return payload

    def _signature_names(self, declaration: Declaration) -> tuple[str, ...]:
        """Names a docstring signature line may use: a class also accepts
        ``__init__`` and its bases, as autodoc does."""
        name = short_name(declaration.qualified_name)
        if not is_class(declaration):
            return (name,)
        bases = self._rendering.class_mro.get(declaration.qualified_name, ())
        return (name, "__init__", *bases)

    def _part_location(self, declaration: Declaration) -> tuple[str, int]:
        """The docstring location of a class docstring part, following inheritance."""
        source = self._rendering.docstring_sources.get(declaration.qualified_name)
        if source is None:
            return _location(declaration)
        logger.debug(
            "Docstring of %s comes from %s:%d",
            declaration.qualified_name,
            source.path,
            source.line,
        )
        return str(source.path), source.line

    def _docstring_parts(
        self, entry: DocumentationEntry
    ) -> tuple[list[str], list[tuple[str, int]]]:
        """Return docstring lines and the source location of each line."""
        declaration = entry.declaration
        own_location = (
            str(entry.docstring_path or declaration.source_path),
            entry.docstring_line
            if entry.docstring_line is not None
            else docstring_offset(declaration),
        )
        if not is_class(declaration):
            parts = [(declaration.docstring, own_location)]
        else:
            members = self._rendering.class_members.get(declaration.qualified_name, ())
            parts = [
                (
                    part.text,
                    own_location
                    if part.source is declaration
                    else self._part_location(part.source),
                )
                for part in class_docstring(declaration, members, self._rendering.class_content)
            ]
        lines: list[str] = []
        locations: list[tuple[str, int]] = []
        for text, (source, first_line) in parts:
            part_lines = docstring_lines(text)
            if not part_lines:
                continue
            if lines:
                lines.append("")
                locations.append((source, first_line))
            lines.extend(part_lines)
            locations.extend((source, first_line + offset) for offset in range(len(part_lines)))
        return lines, locations

    def _target_object_type(self, declaration: Declaration) -> str | None:
        """The object type the content target is documented as, if not its kind's."""
        if declaration.qualified_name != self._rendering.content_target:
            return None
        return self._rendering.target_object_type

    def _header(
        self,
        declaration: Declaration,
        prepared: _Prepared,
        indent: str,
        *,
        python_visible: bool,
    ) -> None:
        """Append the domain directive, its signature lines, and its options."""
        source = str(declaration.source_path)
        directive_name = self._target_object_type(declaration) or KIND_DIRECTIVES[
            declaration.kind
        ]
        logger.debug("Rendering %s as cython:%s", declaration.qualified_name, directive_name)
        directive = f"{indent}.. cython:{directive_name}:: "
        first, *others = prepared.signatures
        self._generated.append(f"{directive}{first}", source, declaration.line - 1)
        for signature in others:
            self._generated.append(f"{indent}   {signature}", source, declaration.line - 1)
        options = f"{indent}   "
        self._generated.append(
            f"{options}:target-signature: {prepared.target_signature}",
            source,
            declaration.line,
        )
        python_type = _python_type(declaration, directive_name) if python_visible else None
        if python_type is not None:
            self._generated.append(
                f"{options}:python-type: {python_type}", source, declaration.line
            )
            logger.debug("Python object type of %s: %s", declaration.qualified_name, python_type)
        self._canonical_option(declaration, options)
        self._source_options(declaration, options)
        self._type_options(declaration, prepared, options)
        for marker in declaration.markers:
            self._generated.append(f"{options}:{marker}:", source, declaration.line)
        if declaration.markers:
            logger.debug(
                "Markers of %s: %s", declaration.qualified_name, ", ".join(declaration.markers)
            )
        if prepared.annotation is not None:
            self._generated.append(
                f"{options}:annotation: {prepared.annotation}", source, declaration.line
            )
        if prepared.type_hints is not None:
            self._generated.append(
                f"{options}:type-hints: {prepared.type_hints}", source, declaration.line
            )
        if self._rendering.signature_style == "short":
            display_name = _short_display_name(declaration)
            self._generated.append(
                f"{options}:display-name: {display_name}", source, declaration.line
            )
            logger.debug(
                "Using display name %s for Cython target %s",
                display_name,
                declaration.qualified_name,
            )
        for flag in self._rendering.index_flags:
            self._generated.append(f"{options}:{flag}:", source, declaration.line)

    def _canonical_option(self, declaration: Declaration, options: str) -> None:
        """Append the source name of an object renamed by ``cython_module_aliases``."""
        prefix = self._rendering.canonical_prefix
        if prefix is None:
            return
        public, source = prefix
        name = declaration.qualified_name
        if not name.startswith(public + "."):
            return
        canonical = source + name[len(public) :]
        self._generated.append(
            f"{options}:canonical: {canonical}", str(declaration.source_path), declaration.line
        )
        logger.debug("Canonical name of %s: %s", name, canonical)

    def _source_options(self, declaration: Declaration, options: str) -> None:
        """Append the hidden options that give the object its source location.

        They give the ``[source]`` link (with ``source-page``) and the ``linkcode`` info.
        """
        rendering = self._rendering
        if not (rendering.source_locations or rendering.source_links):
            return
        if declaration.source_span is None:
            return
        source = str(declaration.source_path)
        start, end = declaration.source_span
        options_and_values = [("source-file", source), ("source-lines", f"{start}-{end}")]
        name = source_relative_name(declaration.source_path, rendering.source_roots)
        if name is not None:
            options_and_values.append(("source-name", name))
        page = None
        if rendering.source_links:
            page = source_page_name(declaration.source_path, rendering.source_roots)
            options_and_values.append(("source-page", page))
        for option, value in options_and_values:
            self._generated.append(f"{options}:{option}: {value}", source, declaration.line)
        logger.debug(
            "Source lines of %s: %d-%d in %s (page %s)",
            declaration.qualified_name,
            start,
            end,
            name or source,
            page,
        )

    def _type_options(
        self, declaration: Declaration, prepared: _Prepared, options: str
    ) -> None:
        """Append the scope or the imports that signature type links resolve with.

        An inherited member gets its defining class as the scope and no imports: the
        imports of the inheriting module do not apply to text written in the base module.
        """
        source = str(declaration.source_path)
        if prepared.type_scope:
            self._generated.append(
                f"{options}:type-scope: {prepared.type_scope}", source, declaration.line
            )
            logger.debug(
                "Signature types of %s resolve in scope %s",
                declaration.qualified_name,
                prepared.type_scope,
            )
            return
        selected = {
            local: target
            for local, target in self._rendering.type_imports.items()
            if any(
                re.search(rf"(?<![\w.]){re.escape(local)}(?!\w)", signature)
                for signature in prepared.signatures
            )
        }
        if not selected:
            return
        value = json.dumps(selected, sort_keys=True, separators=(",", ":"))
        self._generated.append(f"{options}:type-imports: {value}", source, declaration.line)
        logger.debug("Signature type imports of %s: %s", declaration.qualified_name, value)

    def _body(self, entry: DocumentationEntry, prepared: _Prepared, indent: str) -> None:
        """Append the Bases line, the docstring, and, for the target, the content."""
        declaration = entry.declaration
        body = f"{indent}   "
        if is_class(declaration) and self._rendering.show_inheritance:
            self._bases_line(declaration, body)
        if prepared.lines:
            self._generated.append("", *prepared.locations[0])
            for line, (source, offset) in zip(prepared.lines, prepared.locations):
                self._generated.append(f"{body}{line}" if line else "", source, offset)
        if declaration.qualified_name == self._rendering.content_target:
            self._append_content(self._generated, indent=body)
        self._generated.append("", str(declaration.source_path), declaration.line)

    def _bases_line(self, declaration: Declaration, indent: str) -> None:
        """Append ``Bases: ...`` after the bases went through ``cython-process-bases``."""
        name = declaration.qualified_name
        resolved = self._rendering.class_bases.get(name, ())
        resolved_names = {base.name for base in resolved if base.declaration}
        bases = process_bases(
            self._rendering.app,
            name,
            self._rendering.event_options,
            [base.name for base in resolved] or ["object"],
        )
        references = ", ".join(_base_reference(base, resolved_names) for base in bases)
        logger.debug("Bases line of %s: %s", name, references)
        source = str(declaration.source_path)
        self._generated.append("", source, declaration.line)
        self._generated.append(f"{indent}Bases: {references}", source, declaration.line - 1)


def docstring_lines(docstring: str | None) -> list[str]:
    """Split a docstring into lines and remove its indentation, as autodoc does.

    Unlike ``inspect.cleandoc``, no line is dropped, so line offsets keep pointing at
    the source.
    """
    if not docstring:
        return []
    lines = docstring.expandtabs(8).splitlines()
    indents = [len(line) - len(line.lstrip()) for line in lines[1:] if line.strip()]
    margin = min(indents, default=0)
    return [lines[0].lstrip(), *(line[margin:].rstrip() for line in lines[1:])]


def append_docstring(
    generated: StringList,
    lines: list[str],
    source: str,
    first_line: int,
    original_count: int,
    *,
    indent: str,
) -> None:
    """Append docstring ``lines`` located at their source lines when possible.

    When event handlers changed the number of lines, offsets no longer match the
    source, so every line is reported at the docstring's first line.
    """
    mapped = len(lines) == original_count
    if not mapped:
        logger.debug(
            "Docstring line count changed (%d -> %d); reporting %s lines at %d",
            original_count,
            len(lines),
            source,
            first_line + 1,
        )
    for offset, line in enumerate(lines):
        generated.append(
            f"{indent}{line}" if line else "",
            source,
            first_line + offset if mapped else first_line,
        )


def _split_signature_lines(
    lines: list[str], names: tuple[str, ...], *, is_class: bool
) -> tuple[str, ...]:
    """Return the signatures on the leading docstring lines; the lines stay."""
    found, _ = split_docstring_signatures("\n".join(lines), names, is_class=is_class)
    return found


def _attribute_signature(
    declaration: Declaration, own_signature: str, found: str
) -> str:
    """Keep an attribute's own signature; an unannotated property takes ``-> ret``.

    autodoc keeps only the return annotation of an attribute or property docstring
    signature. Fields and enum values keep their declared C type.
    """
    if declaration.kind != "property" or ":" in own_signature:
        return own_signature
    _, arrow, annotation = found.partition(" -> ")
    return f"{own_signature}: {annotation.strip()}" if arrow else own_signature


def _location(declaration: Declaration) -> tuple[str, int]:
    """The location of a declaration's first docstring line, as a StringList offset."""
    return str(declaration.source_path), docstring_offset(declaration)


# Kinds whose value or type an ``:annotation:`` replaces.
_ANNOTATED_KINDS = frozenset({"variable", "field", "enumerator"})


def _untyped(declaration: Declaration, own_signature: str) -> str:
    """Return the qualified untyped signature, or ``own_signature`` without one."""
    if declaration.untyped_signature is None:
        return own_signature
    return _qualified_signature(replace(declaration, signature=declaration.untyped_signature))


def _without_value(signature: str, declaration: Declaration) -> str:
    """Drop the `` = value`` suffix of an enumerator, or a Python variable or attribute."""
    suffix = f" = {declaration.value}"
    if declaration.value is None or not signature.endswith(suffix):
        return signature
    return signature[: -len(suffix)]


# Keywords kept in front of a signature read from a docstring.
_SIGNATURE_KEYWORDS = frozenset({"def", "cpdef", "cdef"})


def _signature_prefix(signature: str) -> str:
    """Return ``keyword qualified.name`` of a function signature, without its types."""
    words = signature.partition("(")[0].split()
    keyword = words[0] if words and words[0] in _SIGNATURE_KEYWORDS else ""
    return f"{keyword} {words[-1]}".strip()


def _base_reference(base: str, resolved: Set[str]) -> str:
    """Render one base: a Cython link, reST written by a handler, else ``py:class``.

    A Cython base uses ``cython:base``, which links to the class or type when it is
    documented and shows plain text without a warning when it is not.
    """
    if base in resolved:
        return f":cython:base:`{base}`"
    if "`" in base:
        return base
    return f":py:class:`{base}`"


def _decorator_signature(signature: str, declaration: Declaration) -> str:
    """Return ``mod.deco`` for a one-parameter decorator, else ``mod.deco(params)``.

    ``signature`` is the function's own (``def mod.deco(func)``); as autodoc does, a
    decorator that takes one parameter is shown without its parameter list.
    """
    head, separator, rest = signature.partition("(")
    words = head.split()
    name = words[-1] if words else head
    if not separator or len(declaration.parameters or ()) == 1:
        result = name
    else:
        depth, end = 1, len(rest)
        for index, character in enumerate(rest):
            if character in "([{":
                depth += 1
            elif character in ")]}":
                depth -= 1
                if depth == 0:
                    end = index
                    break
        result = f"{name}({rest[:end]})"
    logger.debug("Decorator signature of %s: %s", declaration.qualified_name, result)
    return result


def _short_display_name(declaration: Declaration) -> str:
    name = declaration.qualified_name.rsplit(".", maxsplit=1)[-1]
    if declaration.member_parent is None:
        return name
    owner = declaration.member_parent.rsplit(".", maxsplit=1)[-1]
    return f"{owner}.{name}"


def _qualified_signature(declaration: Declaration) -> str:
    signature = declaration.signature or declaration.qualified_name
    if declaration.kind == "function":
        head, separator, arguments = signature.partition("(")
        if not separator or not head.split():
            raise ValueError("Function signature has no argument list or name.")
        name = head.split()[-1]
        prefix = head[: -len(name)]
        return f"{prefix}{declaration.qualified_name}({arguments}"

    # Separators belong to the object type, which may differ from the kind: a
    # ``variable`` is documented as ``data``.
    head, rest = split_name_part(
        signature, KIND_DIRECTIVES.get(declaration.kind, declaration.kind)
    )
    name_part = head.rstrip()
    if not name_part.split():
        raise ValueError(f"{declaration.kind} signature has no name.")
    parts = name_part.rsplit(maxsplit=1)
    qualified = (
        declaration.qualified_name
        if len(parts) == 1
        else f"{parts[0]} {declaration.qualified_name}"
    )
    return f"{qualified}{head[len(name_part):]}{rest}"


def parse_rst_into(
    lines: StringList, node: nodes.Element, document: nodes.document
) -> None:
    """Parse reStructuredText lines into ``node`` of an existing document."""
    # Mirrors the memo docutils' RSTStateMachine.run builds, so that targets and
    # labels register on the page document exactly as RSTState.nested_parse does.
    inliner = states.Inliner()
    inliner.init_customizations(document.settings)
    memo = SimpleNamespace(
        document=document,
        reporter=document.reporter,
        language=languages.get_language(
            document.settings.language_code, document.reporter
        ),
        title_styles=[],
        section_level=0,
        section_bubble_up_kludge=False,
        inliner=inliner,
    )
    state_machine = states.NestedStateMachine(
        state_classes=states.state_classes,
        initial_state="Body",
        debug=document.reporter.debug_flag,
    )
    try:
        state_machine.run(lines, 0, memo=memo, node=node, match_titles=False)
    finally:
        state_machine.unlink()
