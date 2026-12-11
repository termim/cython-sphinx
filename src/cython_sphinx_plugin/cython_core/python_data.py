"""Collect Python module variables, class attributes, and instance attributes."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from Cython.Compiler.ExprNodes import AttributeNode, ImportNode, NameNode
from Cython.Compiler.Nodes import (
    CascadedAssignmentNode,
    CClassDefNode,
    DefNode,
    ParallelAssignmentNode,
    PyClassDefNode,
    SingleAssignmentNode,
)

from cython_sphinx_plugin.cython_core.assignment_text import AssignmentTexts
from cython_sphinx_plugin.cython_core.doc_comments import DocComments
from cython_sphinx_plugin.cython_core.model import Declaration

logger = logging.getLogger(__name__)

# Names Cython binds itself, or that configure the module or class rather than
# documenting data.
_IGNORED_NAMES = frozenset(
    {"__all__", "__test__", "__module__", "__qualname__", "__doc__", "__annotations__"}
)
_INTERNAL_PREFIX = "__pyx_"
# Nodes whose bodies bind names of another scope.
_OTHER_SCOPES = (DefNode, PyClassDefNode, CClassDefNode)

Locate = Callable[[Any], tuple[Path | None, int | None]]


@dataclass(frozen=True)
class _Binding:
    """One assignment of a Python name."""

    name: str
    # The statement's first line.
    line: int
    annotation: str | None
    # False for a name bound by unpacking (``a, b = ...``) or an instance attribute.
    single_value: bool


@dataclass(frozen=True)
class _Doc:
    """A docstring and the line it starts on."""

    text: str
    line: int


class PythonDataCollector:
    """Collect Python data bindings of one source file while the parser walks it."""

    def __init__(
        self,
        source_path: Path,
        module_name: str,
        texts: AssignmentTexts,
        comments: DocComments,
        *,
        spell: Callable[[Any], str],
        locate: Locate,
        children: Callable[[Any], Iterable[Any]],
    ) -> None:
        self._source_path = source_path
        self._module_name = module_name
        self._texts = texts
        self._comments = comments
        self._spell = spell
        self._locate = locate
        self._children = children
        self._bindings: dict[str | None, dict[str, list[_Binding]]] = {}
        self._instance: dict[str, dict[str, list[_Binding]]] = {}
        self._excluded: dict[str | None, set[str]] = {}

    def exclude(self, scope: str | None, name: str) -> None:
        """Record that ``name`` is bound in ``scope`` by something other than data."""
        self._excluded.setdefault(scope, set()).add(name)

    def assignment(self, node: Any, scope: str | None) -> None:
        """Record the Python names an assignment statement binds in ``scope``."""
        if isinstance(node, ParallelAssignmentNode):
            for statement in node.stats:
                self._record(statement, scope, single_value=False)
            return
        if isinstance(node, (SingleAssignmentNode, CascadedAssignmentNode)):
            self._record(node, scope, single_value=True)

    def instance_attributes(self, init: Any, scope: str) -> None:
        """Record the attributes that ``__init__`` assigns to its first argument."""
        arguments = getattr(init, "args", None) or ()
        if not arguments:
            return
        receiver = str(getattr(arguments[0], "name", "") or "")
        if not receiver:
            return
        logger.debug("Scanning %s.__init__ for attributes of %r", scope, receiver)
        for node in self._init_statements(getattr(init, "body", None)):
            for target in _targets(node):
                if not (
                    isinstance(target, AttributeNode)
                    and isinstance(target.obj, NameNode)
                    and target.obj.name == receiver
                ):
                    continue
                path, line = self._locate(target)
                if path != self._source_path or line is None:
                    continue
                binding = _Binding(
                    str(target.attribute), line, self._annotation(target), False
                )
                self._instance.setdefault(scope, {}).setdefault(binding.name, []).append(
                    binding
                )

    def declarations(self) -> list[Declaration]:
        """Return a declaration for every documented-or-plain Python data name."""
        declarations: list[Declaration] = []
        scopes = list(self._bindings)
        scopes.extend(scope for scope in self._instance if scope not in self._bindings)
        for scope in scopes:
            excluded = self._excluded.get(scope, set())
            own = {
                name: bindings
                for name, bindings in self._bindings.get(scope, {}).items()
                if name not in excluded
            }
            instance = self._instance.get(scope, {}) if scope is not None else {}
            for name, bindings in own.items():
                doc = self._doc(bindings) or self._doc(instance.get(name, ()))
                declarations.append(self._declaration(scope, name, bindings, doc))
            for name, bindings in instance.items():
                if name in own or name in excluded:
                    continue
                doc = self._doc(bindings)
                qualified_name = f"{scope}.{name}"
                if doc is None:
                    logger.debug("Skipped undocumented instance attribute %s", qualified_name)
                    continue
                declarations.append(self._declaration(scope, name, bindings, doc))
        return declarations

    def _record(self, node: Any, scope: str | None, *, single_value: bool) -> None:
        """Record the name targets of one assignment node."""
        try:
            rhs = node.rhs
            for target in _targets(node):
                if not isinstance(target, NameNode):
                    continue
                name = str(target.name)
                path, line = self._locate(target)
                if path != self._source_path or line is None:
                    continue
                if isinstance(rhs, ImportNode):
                    self.exclude(scope, name)
                    continue
                if _is_c_variable(target) or _is_ignored(name):
                    logger.debug("Skipped assignment to %s at %s:%d", name, path, line)
                    continue
                binding = _Binding(name, line, self._annotation(target), single_value)
                self._bindings.setdefault(scope, {}).setdefault(name, []).append(binding)
        except (AttributeError, TypeError, IndexError) as error:
            path, line = self._locate(node)
            logger.debug("Skipped Python assignment at %s:%s: %s", path, line, error)

    def _init_statements(self, node: Any) -> Iterable[Any]:
        """Yield the assignments of an ``__init__`` body, outside nested scopes."""
        if node is None:
            return
        for child in self._children(node):
            if isinstance(child, _OTHER_SCOPES):
                continue
            if isinstance(child, (SingleAssignmentNode, CascadedAssignmentNode)):
                yield child
                continue
            yield from self._init_statements(child)

    def _annotation(self, target: Any) -> str | None:
        annotation = getattr(target, "annotation", None)
        if annotation is None:
            return None
        return self._spell(annotation) or None

    def _doc(self, bindings: Iterable[_Binding]) -> _Doc | None:
        """Return the first docstring or ``#:`` comment found among the bindings."""
        for binding in bindings:
            doc = self._binding_doc(binding)
            if doc is not None:
                return doc
        return None

    def _binding_doc(self, binding: _Binding) -> _Doc | None:
        """A docstring after the statement, else its trailing or leading ``#:`` comment."""
        text = self._texts.for_statement(binding.line)
        if text is not None and text.docstring is not None:
            return _Doc(text.docstring, text.docstring_line or binding.line)
        if text is not None and text.end_line != binding.line:
            trailing = self._comments.for_line(text.end_line)
            if trailing is not None and trailing.line == text.end_line:
                return _Doc(trailing.text, trailing.line)
        comment = self._comments.for_line(binding.line)
        if comment is not None:
            return _Doc(comment.text, comment.line)
        return None

    def _declaration(
        self,
        scope: str | None,
        name: str,
        bindings: list[_Binding],
        doc: _Doc | None,
    ) -> Declaration:
        first = bindings[0]
        annotation = next(
            (binding.annotation for binding in bindings if binding.annotation), None
        )
        value = None
        text = self._texts.for_statement(first.line)
        if len(bindings) == 1 and first.single_value and text is not None:
            value = text.value
        value_part = "" if value is None else f" = {value}"
        annotation_part = f": {annotation}" if annotation else ""
        qualified_name = f"{self._module_name if scope is None else scope}.{name}"
        kind = "variable" if scope is None else "field"
        logger.debug(
            "Extracted Python %s %s from %s:%d (value: %s)",
            "variable" if scope is None else "attribute",
            qualified_name,
            self._source_path,
            first.line,
            "shown" if value is not None else "none",
        )
        return Declaration(
            qualified_name=qualified_name,
            kind=kind,
            signature=f"{name}{annotation_part}{value_part}",
            type_spelling=annotation,
            docstring=None if doc is None else doc.text,
            visibility="public",
            source_path=self._source_path,
            line=first.line,
            member_parent=scope,
            signature_key=("python",),
            docstring_line=None if doc is None else doc.line,
            untyped_signature=f"{name}{value_part}",
            value=value,
        )


def _targets(node: Any) -> list[Any]:
    """The assignment targets of a single or cascaded assignment."""
    if isinstance(node, CascadedAssignmentNode):
        return list(node.lhs_list)
    if isinstance(node, SingleAssignmentNode):
        return [node.lhs]
    return []


def _is_c_variable(target: Any) -> bool:
    """Return whether the target is a ``cdef`` variable, which keeps its C declaration."""
    entry = getattr(target, "entry", None)
    if entry is None:
        return False
    if getattr(entry, "is_cglobal", False):
        return True
    return not getattr(getattr(entry, "type", None), "is_pyobject", True)


def _is_ignored(name: str) -> bool:
    return name in _IGNORED_NAMES or name.startswith(_INTERNAL_PREFIX)
