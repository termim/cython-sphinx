"""Sphinx-independent records returned by the Cython compiler adapter."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

DeclarationKind = Literal[
    "function",
    "python_class",
    "extension_type",
    "field",
    "property",
    "variable",
    "struct",
    "union",
    "enum",
    "enumerator",
    "ctypedef",
    "exception",
]
DECLARATION_KINDS: tuple[str, ...] = (
    "function",
    "python_class",
    "extension_type",
    "field",
    "property",
    "variable",
    "struct",
    "union",
    "enum",
    "enumerator",
    "ctypedef",
    "exception",
)
DiagnosticSeverity = Literal["error", "warning", "note"]


@dataclass(frozen=True)
class ClassBase:
    """One base class as written, and its Cython class when one is known.

    ``cython_name`` is the qualified name of an extension type, or of a Python class
    of the same module; ``module_name`` is the module that defines it. Both are
    ``None`` for other bases (builtins, imported Python classes).
    """

    spelling: str
    cython_name: str | None
    module_name: str | None


@dataclass(frozen=True)
class Declaration:
    """A normalized Cython declaration with its compiler source location."""

    qualified_name: str
    kind: DeclarationKind
    signature: str | None
    type_spelling: str | None
    docstring: str | None
    visibility: str
    source_path: Path
    line: int
    member_parent: str | None = None
    signature_key: tuple[str, ...] = field(default=(), repr=False)
    bases: tuple[ClassBase, ...] = ()
    # The 1-based line of the first docstring line when it differs from ``line``;
    # only ``#:`` doc comments set it.
    docstring_line: int | None = field(default=None, repr=False)


@dataclass(frozen=True)
class ParseDiagnostic:
    """A compiler diagnostic normalized without discarding its raw text."""

    code: str
    severity: DiagnosticSeverity
    message: str
    source_path: Path | None
    line: int | None
    column: int | None
    raw_message: str


@dataclass(frozen=True)
class ParseStageMetadata:
    """The pipeline boundary and declaration totals for one parsed file."""

    source_path: Path
    stages: tuple[str, ...]
    declaration_count: int
    error_count: int


@dataclass(frozen=True)
class ModuleParseResult:
    """Declarations, diagnostics, and parser metadata for a Cython module."""

    module_name: str
    declarations: tuple[Declaration, ...]
    diagnostics: tuple[ParseDiagnostic, ...]
    stages: tuple[ParseStageMetadata, ...]
    declaration_counts: tuple[tuple[str, int], ...]
    source_files: tuple[Path, ...]
    raw_diagnostics: str
    module_docstring: str | None = None
    module_docstring_path: Path | None = None
    module_docstring_line: int | None = None
