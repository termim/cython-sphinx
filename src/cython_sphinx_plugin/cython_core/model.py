"""Sphinx-independent records returned by the Cython compiler adapter."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, get_args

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
# The canonical order of declaration kinds, taken from the type so they cannot drift.
DECLARATION_KINDS: tuple[str, ...] = get_args(DeclarationKind)

# A method's kind and finality, or a class's finality, as the Python domain shows them.
DeclarationMarker = Literal["final", "abstractmethod", "classmethod", "staticmethod"]
# The order markers are stored and shown in.
DECLARATION_MARKERS: tuple[DeclarationMarker, ...] = get_args(DeclarationMarker)
DiagnosticSeverity = Literal["error", "warning", "note"]
ParameterKind = Literal[
    "positional_only",
    "positional_or_keyword",
    "var_positional",
    "keyword_only",
    "var_keyword",
    "c",
]

ImportKind = Literal["import", "cimport"]


@dataclass(frozen=True)
class ImportedName:
    """One name bound by ``from m import X`` or ``from m cimport X``; ``m`` is absolute."""

    local_name: str
    module_name: str
    imported_name: str
    kind: ImportKind
    line: int


@dataclass(frozen=True)
class Parameter:
    """One parameter as written: its kind, type or annotation, and default.

    ``annotated`` is ``False`` when ``type_spelling`` is a C type (every ``c``
    parameter, and C-typed ``def`` parameters such as ``int a``), so the typed
    spelling is ``int a`` rather than ``a: int``. ``spelling`` is the declarator as
    written without its default (``int *p``, ``const char *s``), used for the typed
    spelling of such a parameter; None spells it as ``type_spelling name``. It is a
    presentation detail and does not take part in comparisons.
    """

    name: str
    kind: ParameterKind
    type_spelling: str | None
    default: str | None
    annotated: bool = True
    spelling: str | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class SignatureParts:
    """The written text around a function's parameter list.

    ``head`` precedes the typed parameter list (``cpdef int g``) and ``untyped_head``
    the untyped one (``cpdef g``); ``tail`` follows both (`` except? -1 nogil``, with
    its leading space). A ``def`` (``python``) adds `` -> return`` to its typed form.
    """

    head: str
    untyped_head: str
    tail: str = ""
    varargs: bool = False
    python: bool = False


@dataclass(frozen=True)
class Overload:
    """One ``typing.overload`` signature of a function, typed and untyped."""

    signature: str
    untyped_signature: str
    parameters: tuple[Parameter, ...]
    return_type: str | None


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
    """A normalized Cython declaration with its compiler source location.

    ``parameters`` and ``return_type`` exist for functions; a method's ``parameters``
    leave out its receiver (``self``/``cls``), except for a static method.
    ``untyped_signature`` is ``signature`` without types (functions, variables, fields,
    properties); ``value``
    is the value text of an enumerator, or of a Python variable or class attribute, or
    the member types of a fused type.
    ``markers`` names a method's kind and finality, or a class's finality, in
    ``DECLARATION_MARKERS`` order.
    ``source_span`` is the declaration's block in ``source_path``, for source links.
    """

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
    # The 1-based line of the first docstring line when it differs from ``line``: a
    # ``#:`` doc comment, or the docstring that follows a Python assignment.
    docstring_line: int | None = field(default=None, repr=False)
    parameters: tuple[Parameter, ...] | None = field(default=None, repr=False)
    return_type: str | None = field(default=None, repr=False)
    untyped_signature: str | None = field(default=None, repr=False)
    value: str | None = field(default=None, repr=False)
    markers: tuple[DeclarationMarker, ...] = field(default=(), repr=False)
    # The signatures of a function's ``typing.overload`` stubs, in source order.
    overloads: tuple[Overload, ...] = field(default=(), repr=False)
    # The first and last 1-based lines of the declaration's source block: decorators,
    # the header, and an indented body or continued lines; None when not read.
    source_span: tuple[int, int] | None = field(default=None, repr=False)
    # The written parts of a function's signature, to rebuild it from its parameters;
    # None for other declarations.
    signature_parts: SignatureParts | None = field(default=None, repr=False)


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
    # The literal ``__all__`` of the module; None when absent or not readable.
    module_all: tuple[str, ...] | None = None
    imports: tuple[ImportedName, ...] = ()


@dataclass(frozen=True)
class ParseCacheStats:
    """How often module parses ran and were reused since the cache was cleared."""

    parses: int = 0
    reuses: int = 0
    # Cached results parsed again because one of their files changed.
    stale: int = 0
    entries: int = 0
