"""Cython compiler adapter and normalized declaration models."""

from cython_sphinx_plugin.cython_core.model import (
    DECLARATION_KINDS,
    DECLARATION_MARKERS,
    ClassBase,
    Declaration,
    DeclarationKind,
    DeclarationMarker,
    ImportedName,
    ModuleParseResult,
    Overload,
    Parameter,
    ParseDiagnostic,
    ParseStageMetadata,
)
from cython_sphinx_plugin.cython_core.parser import parse_module_sources

__all__ = [
    "DECLARATION_KINDS",
    "DECLARATION_MARKERS",
    "ClassBase",
    "Declaration",
    "DeclarationKind",
    "DeclarationMarker",
    "ImportedName",
    "ModuleParseResult",
    "Overload",
    "Parameter",
    "ParseDiagnostic",
    "ParseStageMetadata",
    "parse_module_sources",
]
