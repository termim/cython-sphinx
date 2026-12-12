"""Adapter around Cython's file-based compiler parser and analysis pipeline."""

from __future__ import annotations

import builtins
import contextlib
import io
import logging
import re
import tokenize
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from Cython.Compiler import Main, Naming, Nodes, Options, Pipeline
from Cython.Compiler.FusedNode import FusedCFuncDefNode
from Cython.Compiler.Nodes import (
    CascadedAssignmentNode,
    CClassDefNode,
    CFuncDefNode,
    DefNode,
    FromImportStatNode,
    ParallelAssignmentNode,
    PropertyNode,
    PyClassDefNode,
    SingleAssignmentNode,
)
from Cython.Compiler.Scanning import FileSourceDescriptor

from cython_sphinx_plugin.cython_core.assignment_text import (
    AssignmentTexts,
    read_assignment_texts,
)
from cython_sphinx_plugin.cython_core.doc_comments import (
    DocComments,
    read_doc_comments,
)
from cython_sphinx_plugin.cython_core.function_headers import (
    FunctionHeader,
    FunctionHeaders,
    WrittenParameter,
    read_function_headers,
)
from cython_sphinx_plugin.cython_core.source_blocks import SourceBlocks, read_source_blocks
from cython_sphinx_plugin.cython_core.model import (
    DECLARATION_KINDS,
    DECLARATION_MARKERS,
    ClassBase,
    Declaration,
    DeclarationKind,
    DeclarationMarker,
    DiagnosticSeverity,
    ImportedName,
    ModuleParseResult,
    Overload,
    Parameter,
    ParseDiagnostic,
    ParseStageMetadata,
    SignatureParts,
)
from cython_sphinx_plugin.cython_core.parse_cache import cached_parse
from cython_sphinx_plugin.cython_core.python_data import PythonDataCollector
from cython_sphinx_plugin.cython_core.type_comments import (
    TypeComment,
    TypeComments,
    read_type_comments,
)
from cython_sphinx_plugin.cython_core.signatures import format_signature
from cython_sphinx_plugin.services.source_resolver import ModuleSources

_DIAGNOSTIC_LOCATION = re.compile(
    r"^(?P<prefix>warning: |note: )?"
    r"(?P<path>.+?):(?P<line>\d+):(?P<column>\d+): (?P<message>.*)$",
    re.MULTILINE,
)

logger = logging.getLogger(__name__)

# ``CPropertyNode`` (``@cython.cproperty``) is missing from older Cython releases.
_PROPERTY_NODES: tuple[type, ...] = tuple(
    node_type
    for node_type in (PropertyNode, getattr(Nodes, "CPropertyNode", None))
    if node_type is not None
)


def parse_module_sources(
    sources: ModuleSources,
    include_dirs: tuple[Path, ...] = (),
) -> ModuleParseResult:
    """Parse module files without importing the module or generating C/C++.

    A result is reused until one of the files it read changes or
    ``clear_parse_cache`` runs; Sphinx clears the cache at the start of each build.
    """
    if sources.pxd_path is None and sources.pyx_path is None:
        raise ValueError(f"No source file is configured for {sources.module_name!r}.")

    compiler_include_dirs = tuple(
        dict.fromkeys((sources.source_root, *include_dirs))
    )
    source_paths = tuple(
        path for path in (sources.pxd_path, sources.pyx_path) if path is not None
    )
    key = (
        sources.module_name,
        _resolved(sources.pxd_path),
        _resolved(sources.pyx_path),
        tuple(path.resolve() for path in compiler_include_dirs),
    )
    return cached_parse(
        key,
        source_paths,
        lambda: _parse_module_sources(sources, compiler_include_dirs, source_paths),
    )


def _resolved(path: Path | None) -> Path | None:
    return path.resolve() if path is not None else None


def _parse_module_sources(
    sources: ModuleSources,
    compiler_include_dirs: tuple[Path, ...],
    source_paths: tuple[Path, ...],
) -> ModuleParseResult:
    """Parse and merge the module's files; ``parse_module_sources`` caches this."""
    parsed_files: dict[Path, _ParsedFile] = {}
    raw_diagnostics: list[str] = []
    diagnostics: list[ParseDiagnostic] = []
    stage_metadata: list[ParseStageMetadata] = []

    for source_path in source_paths:
        try:
            if not source_path.is_file():
                raise FileNotFoundError(
                    f"Cython source file does not exist: {source_path}"
                )
            parsed = _parse_file(
                source_path,
                sources.module_name,
                compiler_include_dirs,
            )
        except (OSError, UnicodeError) as error:
            diagnostic = _source_read_diagnostic(source_path, error)
            diagnostics.append(diagnostic)
            raw_diagnostics.append(diagnostic.raw_message)
            continue

        parsed_files[source_path] = parsed
        raw_diagnostics.append(parsed.raw_diagnostics)
        diagnostics.extend(parsed.diagnostics)
        stage_metadata.append(parsed.stage_metadata)

    if sources.pxd_path is not None and sources.pyx_path is not None:
        api = parsed_files.get(sources.pxd_path)
        implementation = parsed_files.get(sources.pyx_path)
        if api is not None and implementation is not None:
            declarations, merge_diagnostics = _merge_implementation_declarations(
                api.declarations,
                implementation.declarations,
                sources.pyx_path,
            )
            diagnostics.extend(merge_diagnostics)
        elif api is not None:
            declarations = list(api.declarations)
        elif implementation is not None:
            declarations = list(implementation.declarations)
        else:
            declarations = []
    else:
        source_path = sources.pxd_path or sources.pyx_path
        parsed = parsed_files.get(source_path) if source_path is not None else None
        declarations = list(parsed.declarations) if parsed is not None else []

    docstring_file = _module_docstring_file(
        parsed_files, sources.pyx_path, sources.pxd_path
    )
    module_all, imports = _module_names_of_files(
        parsed_files, sources.pyx_path, sources.pxd_path, sources.module_name
    )
    declarations = _with_source_spans(declarations)
    counts = _count_declarations(declarations)
    source_files = set(source_paths)
    for parsed in parsed_files.values():
        source_files.update(parsed.source_files)

    return ModuleParseResult(
        module_name=sources.module_name,
        declarations=tuple(declarations),
        diagnostics=tuple(diagnostics),
        stages=tuple(stage_metadata),
        declaration_counts=counts,
        source_files=tuple(sorted(source_files)),
        raw_diagnostics="\n".join(text for text in raw_diagnostics if text),
        module_docstring=docstring_file.module_docstring if docstring_file else None,
        module_docstring_path=(
            docstring_file.stage_metadata.source_path if docstring_file else None
        ),
        module_docstring_line=(
            docstring_file.module_docstring_line if docstring_file else None
        ),
        module_all=module_all,
        imports=imports,
    )


def _module_names_of_files(
    parsed_files: dict[Path, _ParsedFile],
    pyx_path: Path | None,
    pxd_path: Path | None,
    module_name: str,
) -> tuple[tuple[str, ...] | None, tuple[ImportedName, ...]]:
    """Combine ``__all__`` and imported names of the ``.pxd`` and ``.pyx``.

    ``__all__`` comes from the ``.pyx`` (the ``.pxd``'s otherwise); imports are the
    ``.pxd`` ones, then the ``.pyx`` ones, keeping the first per local name.
    """
    pyx = parsed_files.get(pyx_path) if pyx_path is not None else None
    pxd = parsed_files.get(pxd_path) if pxd_path is not None else None
    module_all = pyx.module_all if pyx is not None else None
    if module_all is None and pxd is not None:
        module_all = pxd.module_all
    imports: dict[str, ImportedName] = {}
    for parsed in (pxd, pyx):
        for imported in parsed.imports if parsed is not None else ():
            imports.setdefault(imported.local_name, imported)
    logger.debug("Module %s: __all__ = %s", module_name, module_all)
    logger.debug("Module %s imports %s", module_name, list(imports.values()))
    return module_all, tuple(imports.values())


@dataclass(frozen=True)
class _ParsedFile:
    declarations: tuple[Declaration, ...]
    diagnostics: tuple[ParseDiagnostic, ...]
    stage_metadata: ParseStageMetadata
    source_files: tuple[Path, ...]
    raw_diagnostics: str
    module_docstring: str | None = None
    module_docstring_line: int | None = None
    module_all: tuple[str, ...] | None = None
    imports: tuple[ImportedName, ...] = ()


def _module_docstring_file(
    parsed_files: dict[Path, _ParsedFile],
    pyx_path: Path | None,
    pxd_path: Path | None,
) -> _ParsedFile | None:
    """Return the parsed file whose module docstring documents the module.

    The ``.pyx`` docstring wins; the ``.pxd`` one is the fallback.
    """
    for path in (pyx_path, pxd_path):
        parsed = parsed_files.get(path) if path is not None else None
        if parsed is not None and parsed.module_docstring is not None:
            logger.debug(
                "Module docstring from %s:%s",
                parsed.stage_metadata.source_path,
                parsed.module_docstring_line,
            )
            return parsed
    logger.debug("Module docstring: none")
    return None


def _module_docstring(
    module_node: Any, source_path: Path
) -> tuple[str | None, int | None]:
    """Read ``ModuleNode.doc`` and its line, never the scope's ``doc``.

    The scope's ``doc`` gains a ``File: ...`` prefix when ``embed_pos_in_docstring``
    is set. Cython keeps no position for the docstring itself (the module node is
    at line 1 even after leading comments), so the line is that of the first
    significant token in the source, which is the docstring.
    """
    docstring = _text(getattr(module_node, "doc", None))
    if not docstring or not docstring.strip():
        return None, None
    return docstring, _first_token_line(source_path)


def _first_token_line(source_path: Path) -> int | None:
    try:
        with tokenize.open(source_path) as source:
            for token in tokenize.generate_tokens(source.readline):
                if token.type not in _INSIGNIFICANT_TOKENS:
                    return token.start[0]
    except (OSError, SyntaxError, tokenize.TokenError) as error:
        logger.debug("Cannot locate the module docstring in %s: %s", source_path, error)
    return None


_INSIGNIFICANT_TOKENS = frozenset(
    {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.ENCODING}
)


def _source_read_diagnostic(
    source_path: Path, error: OSError | UnicodeError
) -> ParseDiagnostic:
    return ParseDiagnostic(
        code="cython-source-read-error",
        severity="error",
        message=f"Unable to read Cython source {source_path}: {error}",
        source_path=source_path,
        line=None,
        column=None,
        raw_message=str(error),
    )


def _parse_file(
    source_path: Path,
    module_name: str,
    include_dirs: tuple[Path, ...],
) -> _ParsedFile:
    source_path = source_path.resolve()
    options = Options.CompilationOptions(
        include_path=[str(path) for path in include_dirs],
        language_level=3,
        errors_to_stderr=True,
        use_listing_file=False,
        evaluate_tree_assertions=False,
    )
    context = Main.Context.from_options(options)
    compilation_source = Main.setup_source_object(
        str(source_path),
        source_path.suffix,
        module_name,
        options,
        context,
    )
    result = Main.create_default_resultobj(compilation_source, options)
    captured_trees: list[Any] = []

    if source_path.suffix == ".pyx":
        pipeline = Pipeline.create_pyx_pipeline(context, options, result)
        if not pipeline or getattr(pipeline[-1], "__name__", "") != "generate_pyx_code_stage":
            raise RuntimeError(
                "Unsupported Cython pipeline: expected the final code-generation stage."
            )
        pipeline.pop()
        stage_names = tuple(_stage_name(stage) for stage in pipeline)
        pipeline.append(_capture_tree(captured_trees))
        pipeline_source = compilation_source
    elif source_path.suffix == ".pxd":
        scope = _create_module_scope(context, module_name)
        pipeline = Pipeline.create_pxd_pipeline(context, scope, module_name)
        if not pipeline or type(pipeline[-1]).__name__ != "ExtractPxdCode":
            raise RuntimeError(
                "Unsupported Cython pipeline: expected the PXD extraction boundary."
            )
        stage_names = tuple(_stage_name(stage) for stage in pipeline)
        pipeline.insert(-1, _capture_tree(captured_trees))
        pipeline_source = compilation_source.source_desc
    else:
        raise ValueError(f"Unsupported Cython source suffix: {source_path.suffix!r}")

    error_output = io.StringIO()
    pipeline_error: Exception | None = None
    with contextlib.redirect_stderr(error_output):
        context.setup_errors(options, result)
        try:
            pipeline_error, pipeline_output = Pipeline.run_pipeline(
                pipeline, pipeline_source
            )
        finally:
            context.teardown_errors(pipeline_error, options, result)

    raw_diagnostics = error_output.getvalue()
    declarations: list[Declaration] = []
    module_node = captured_trees[0] if captured_trees else pipeline_output
    module_docstring, module_docstring_line = _module_docstring(
        module_node, source_path
    )
    logger.debug(
        "Module docstring for %s in %s: line %s",
        module_name,
        source_path,
        module_docstring_line if module_docstring else "none",
    )
    comments = read_doc_comments(source_path)
    texts = read_assignment_texts(source_path)
    type_comments = read_type_comments(source_path)
    headers = read_function_headers(source_path)
    module_all, all_diagnostic = _module_all(module_node, source_path, module_name)
    imports = _imported_names(
        module_node,
        module_name=module_name,
        is_package=source_path.stem == "__init__",
    )
    if hasattr(module_node, "scope"):
        declarations.extend(
            _declarations_from_scope(module_node.scope, source_path, headers=headers)
        )
        declarations.extend(
            _declarations_from_tree(
                module_node,
                source_path,
                module_name,
                texts=texts,
                comments=comments,
                type_comments=type_comments,
                headers=headers,
            )
        )
        declarations.extend(
            _c_declarations_from_scope(module_node.scope, source_path, module_name)
        )
    declarations = [
        _with_doc_comment(declaration, comments) for declaration in declarations
    ]
    declarations = _at_definition_lines(declarations, source_path)
    normalized_declarations = _deduplicate_declarations(declarations)
    parse_diagnostics = _parse_diagnostics(
        raw_diagnostics,
        source_path,
        result.num_errors,
        pipeline_error,
    )
    if all_diagnostic is not None:
        parse_diagnostics = (*parse_diagnostics, all_diagnostic)
    stage_metadata = ParseStageMetadata(
        source_path=source_path,
        stages=stage_names,
        declaration_count=len(normalized_declarations),
        error_count=result.num_errors,
    )
    return _ParsedFile(
        declarations=normalized_declarations,
        diagnostics=parse_diagnostics,
        stage_metadata=stage_metadata,
        source_files=_context_source_files(context, source_path),
        raw_diagnostics=raw_diagnostics,
        module_docstring=module_docstring,
        module_docstring_line=module_docstring_line,
        module_all=module_all,
        imports=imports,
    )


def _create_module_scope(context: Any, module_name: str) -> Any:
    parts = module_name.split(".")
    scope = context.find_submodule(parts[0], as_package=len(parts) > 1)
    for index, name in enumerate(parts[1:], start=1):
        scope = scope.find_submodule(name, as_package=index < len(parts) - 1)
    return scope


def _capture_tree(captured_trees: list[Any]):
    def capture(tree: Any) -> Any:
        captured_trees.append(tree)
        return tree

    return capture


def _stage_name(stage: Any) -> str:
    return getattr(stage, "__name__", type(stage).__name__)


def _is_fused_specialization(name: str) -> bool:
    """Return whether ``name`` names one specialization of a fused function."""
    return "[" in name or name.startswith(Naming.fused_func_prefix)


def _declarations_from_scope(
    scope: Any,
    source_path: Path,
    member_parent: str | None = None,
    *,
    headers: FunctionHeaders = FunctionHeaders(),
) -> list[Declaration]:
    declarations: list[Declaration] = []
    for entry in scope.entries.values():
        qualified_name = str(entry.qualified_name)
        if getattr(entry, "is_cclass", False):
            class_scope = getattr(entry.type, "scope", None)
            if _is_internal_scope(class_scope):
                logger.debug("Skipping Cython internal class %s", qualified_name)
                continue
            entry_path, line = _entry_location(entry)
            if entry_path == source_path and line is not None:
                declarations.append(
                    Declaration(
                        qualified_name=qualified_name,
                        kind=_extension_type_kind(entry),
                        signature=f"cdef class {entry.name}",
                        type_spelling=str(entry.type),
                        docstring=_text(getattr(class_scope, "doc", None)),
                        visibility=str(entry.visibility),
                        source_path=source_path,
                        line=line,
                        bases=_extension_type_bases(entry, qualified_name),
                        markers=_extension_type_markers(qualified_name, entry),
                    )
                )
            if class_scope is not None:
                declarations.extend(
                    _declarations_from_scope(
                        class_scope,
                        source_path,
                        member_parent=qualified_name,
                        headers=headers,
                    )
                )
            continue

        if getattr(entry.type, "is_cfunction", False):
            for alternative in entry.all_alternatives():
                if _is_fused_specialization(str(alternative.name)):
                    logger.debug("Skipping fused specialization %s", alternative.name)
                    continue
                entry_path, line = _entry_location(alternative)
                if entry_path != source_path or line is None:
                    continue
                declarations.append(
                    _function_declaration(
                        qualified_name=str(alternative.qualified_name),
                        function_name=str(alternative.name),
                        function_type=alternative.type,
                        docstring=_text(getattr(alternative, "doc", None)),
                        visibility=str(alternative.visibility),
                        source_path=source_path,
                        line=line,
                        member_parent=member_parent,
                        markers=_c_method_markers(alternative),
                        headers=headers,
                    )
                )
            continue

        if (
            member_parent is not None
            and getattr(entry, "is_variable", False)
            and not getattr(entry, "is_member", False)
        ):
            entry_path, line = _entry_location(entry)
            if entry_path == source_path and line is not None:
                type_spelling = _type_spelling(entry.type)
                declarations.append(
                    Declaration(
                        qualified_name=qualified_name,
                        kind="field",
                        signature=f"{type_spelling} {entry.name}",
                        type_spelling=type_spelling,
                        docstring=_text(getattr(entry, "doc", None)),
                        visibility=str(entry.visibility),
                        source_path=source_path,
                        line=line,
                        member_parent=member_parent,
                        signature_key=(type_spelling,),
                        untyped_signature=str(entry.name),
                    )
                )
    return declarations


def _c_declarations_from_scope(
    scope: Any,
    source_path: Path,
    module_name: str,
) -> list[Declaration]:
    """Return module ``cdef`` variables, C types with their members, and ctypedefs."""
    declarations: list[Declaration] = []
    for entry in getattr(scope, "var_entries", ()):
        if not getattr(entry, "is_cglobal", False):
            continue
        if _skipped_c_entry(entry, source_path):
            continue
        declarations.append(_variable_declaration(entry, source_path, module_name))

    for entry in getattr(scope, "sue_entries", ()):
        if _skipped_c_entry(entry, source_path):
            continue
        declarations.extend(_tagged_type_declarations(entry, source_path, module_name))

    for entry in getattr(scope, "type_entries", ()):
        if getattr(entry.type, "is_fused", False):
            if not _skipped_c_entry(entry, source_path):
                declarations.append(_fused_type_declaration(entry, source_path, module_name))
            continue
        if not getattr(entry.type, "is_typedef", False):
            continue
        if _skipped_c_entry(entry, source_path):
            continue
        declarations.append(_typedef_declaration(entry, source_path, module_name))
    return declarations


def _skipped_c_entry(entry: Any, source_path: Path) -> bool:
    """Return whether a C-level entry is compiler-internal or from another file."""
    name = getattr(entry, "name", None)
    if name is not None and _is_internal_name(str(name)):
        logger.debug("Skipping internal Cython entry %s", name)
        return True
    entry_path, line = _entry_location(entry)
    if entry_path != source_path or line is None:
        logger.debug(
            "Skipping Cython entry %s declared in %s, not %s",
            name,
            entry_path,
            source_path,
        )
        return True
    return False


def _type_spelling(c_type: Any) -> str:
    """Spell a variable's or field's type as Cython source writes it.

    ``str(type)`` names Python object types the compiler's way (``Python object``,
    ``tuple object``); the Cython declaration spelling is ``object`` and ``tuple``.
    C types are spelled alike either way.
    """
    try:
        spelling = str(c_type.declaration_code("", pyrex=1)).strip()
    except (AttributeError, TypeError):  # a compiler type without a Cython spelling
        logger.debug("No Cython spelling of type %r; using str()", c_type, exc_info=True)
        return str(c_type)
    if not spelling:
        logger.debug("Empty Cython spelling of type %r; using str()", c_type)
        return str(c_type)
    return spelling


def _is_internal_name(name: str) -> bool:
    """Return whether ``name`` is a name Cython generates for its own helpers."""
    return name.startswith(("__pyx_", "__Pyx"))


def _variable_declaration(
    entry: Any, source_path: Path, module_name: str
) -> Declaration:
    """Build the declaration of a module-level ``cdef`` variable."""
    type_spelling = _type_spelling(entry.type)
    visibility = str(entry.visibility)
    words = ["cdef"]
    if visibility in {"public", "extern"}:
        words.append(visibility)
    if getattr(entry, "api", False):
        words.append("api")
    return _c_declaration(
        entry,
        source_path,
        qualified_name=f"{module_name}.{entry.name}",
        kind="variable",
        signature=f"{' '.join(words)} {type_spelling} {entry.name}",
        type_spelling=type_spelling,
        untyped_signature=" ".join([*words, str(entry.name)]),
    )


def _tagged_type_declarations(
    entry: Any, source_path: Path, module_name: str
) -> list[Declaration]:
    """Build a struct, union, or enum declaration followed by its members."""
    entry_type = entry.type
    if entry.name is None:
        logger.debug("Anonymous Cython enum in %s: documenting its values", source_path)
        return _enum_values(
            entry, source_path, module_name=module_name, member_parent=None
        )
    if getattr(entry_type, "is_struct_or_union", False) and not getattr(
        entry_type, "is_typedef", False
    ):
        return _struct_declarations(entry, source_path, module_name)
    if getattr(entry_type, "is_cpp_enum", False):
        logger.debug("Skipping C++ scoped enum %s", entry.name)
        return []
    if getattr(entry_type, "is_enum", False):
        return _enum_declarations(entry, source_path, module_name)
    logger.debug("Skipping Cython tagged type %s of type %s", entry.name, entry_type)
    return []


def _struct_declarations(
    entry: Any, source_path: Path, module_name: str
) -> list[Declaration]:
    """Build a struct or union declaration and one ``field`` per member."""
    entry_type = entry.type
    kind = str(entry_type.kind)
    keyword = "ctypedef" if getattr(entry_type, "typedef_flag", False) else "cdef"
    packed = " packed" if getattr(entry_type, "packed", False) else ""
    qualified_name = f"{module_name}.{entry.name}"
    declarations = [
        _c_declaration(
            entry,
            source_path,
            qualified_name=qualified_name,
            kind=kind,
            signature=f"{keyword}{packed} {kind} {entry.name}",
            type_spelling=str(entry_type),
        )
    ]
    type_scope = getattr(entry_type, "scope", None)
    if type_scope is None:
        logger.debug("Cython %s %s is only forward-declared", kind, entry.name)
        return declarations
    visibility = str(entry.visibility)
    for member in type_scope.var_entries:
        if _skipped_c_entry(member, source_path):
            continue
        type_spelling = _type_spelling(member.type)
        declarations.append(
            _c_declaration(
                member,
                source_path,
                qualified_name=f"{qualified_name}.{member.name}",
                kind="field",
                signature=f"{type_spelling} {member.name}",
                type_spelling=type_spelling,
                visibility=visibility,
                member_parent=qualified_name,
                untyped_signature=str(member.name),
            )
        )
    return declarations


def _enum_declarations(
    entry: Any, source_path: Path, module_name: str
) -> list[Declaration]:
    """Build an enum declaration followed by its values."""
    entry_type = entry.type
    if getattr(entry, "create_wrapper", False):
        keyword = "cpdef"
    elif getattr(entry_type, "typedef_flag", False):
        keyword = "ctypedef"
    else:
        keyword = "cdef"
    qualified_name = f"{module_name}.{entry.name}"
    enum = _c_declaration(
        entry,
        source_path,
        qualified_name=qualified_name,
        kind="enum",
        signature=f"{keyword} enum {entry.name}",
        type_spelling=str(entry_type),
        docstring=_text(getattr(entry_type, "doc", None)),
    )
    return [
        enum,
        *_enum_values(
            entry, source_path, module_name=module_name, member_parent=qualified_name
        ),
    ]


def _enum_values(
    entry: Any,
    source_path: Path,
    *,
    module_name: str,
    member_parent: str | None,
) -> list[Declaration]:
    """Build one ``enumerator`` per value of an enum entry."""
    values: list[Declaration] = []
    visibility = str(entry.visibility)
    for value in getattr(entry, "enum_values", ()):
        if _skipped_c_entry(value, source_path):
            continue
        name = str(value.name)
        number = getattr(value, "enum_int_value", None)
        values.append(
            _c_declaration(
                value,
                source_path,
                qualified_name=f"{member_parent or module_name}.{name}",
                kind="enumerator",
                signature=f"{name} = {number}" if number is not None else name,
                type_spelling=None,
                visibility=visibility,
                member_parent=member_parent,
                signature_key=(),
                value=str(number) if number is not None else None,
            )
        )
    return values


def _typedef_declaration(
    entry: Any, source_path: Path, module_name: str
) -> Declaration:
    """Build the declaration of a ``ctypedef`` alias."""
    type_spelling = str(entry.type.typedef_base_type)
    return _c_declaration(
        entry,
        source_path,
        qualified_name=f"{module_name}.{entry.name}",
        kind="ctypedef",
        signature=f"ctypedef {type_spelling} {entry.name}",
        type_spelling=type_spelling,
    )


def _fused_type_declaration(
    entry: Any, source_path: Path, module_name: str
) -> Declaration:
    """Build the declaration of a ``ctypedef fused`` type and its member types."""
    members = ", ".join(str(member) for member in getattr(entry.type, "types", ()))
    logger.debug("Fused type %s of %s", entry.name, members)
    return _c_declaration(
        entry,
        source_path,
        qualified_name=f"{module_name}.{entry.name}",
        kind="ctypedef",
        signature=f"ctypedef fused {entry.name}",
        type_spelling=None,
        value=members,
    )


def _c_declaration(
    entry: Any,
    source_path: Path,
    *,
    qualified_name: str,
    kind: str,
    signature: str,
    type_spelling: str | None,
    docstring: str | None = None,
    visibility: str | None = None,
    member_parent: str | None = None,
    signature_key: tuple[str, ...] | None = None,
    untyped_signature: str | None = None,
    value: str | None = None,
) -> Declaration:
    """Build one C-level declaration located at ``entry``'s position."""
    _, line = _entry_location(entry)
    logger.debug(
        "Extracted Cython %s %s from %s:%d", kind, qualified_name, source_path, line
    )
    if signature_key is None:
        signature_key = (type_spelling,) if type_spelling is not None else ()
    return Declaration(
        qualified_name=qualified_name,
        kind=kind,
        signature=signature,
        type_spelling=type_spelling,
        docstring=docstring,
        visibility=visibility if visibility is not None else str(entry.visibility),
        source_path=source_path,
        line=line,
        member_parent=member_parent,
        signature_key=signature_key,
        untyped_signature=untyped_signature,
        value=value,
    )


# Kinds of C declarations documented by a ``#:`` comment on their line. Python data
# reads its comments and docstrings in ``python_data``.
_DOC_COMMENT_KINDS = frozenset(
    {"variable", "struct", "union", "enum", "enumerator", "ctypedef", "field"}
)


def _with_doc_comment(declaration: Declaration, comments: DocComments) -> Declaration:
    """Use a ``#:`` doc comment as the docstring of an undocumented C declaration."""
    if declaration.docstring is not None or declaration.kind not in _DOC_COMMENT_KINDS:
        return declaration
    comment = comments.for_line(declaration.line)
    if comment is None:
        return declaration
    logger.debug(
        "Doc comment for %s from %s:%d",
        declaration.qualified_name,
        declaration.source_path,
        comment.line,
    )
    return replace(declaration, docstring=comment.text, docstring_line=comment.line)


# Statements that bind Python names; their right-hand sides hold no declarations.
_ASSIGNMENT_NODES = (SingleAssignmentNode, CascadedAssignmentNode, ParallelAssignmentNode)


def _declarations_from_tree(
    module_node: Any,
    source_path: Path,
    module_name: str,
    *,
    texts: AssignmentTexts,
    comments: DocComments,
    type_comments: TypeComments = TypeComments(),
    headers: FunctionHeaders = FunctionHeaders(),
) -> list[Declaration]:
    declarations: list[Declaration] = []
    # ``typing.overload`` stubs by qualified name, attached to the implementation.
    overload_stubs: dict[str, list[Declaration]] = {}
    collector = PythonDataCollector(
        source_path,
        module_name,
        texts,
        comments,
        spell=_python_expression_spelling,
        locate=_node_location,
        children=_child_nodes,
    )
    # Cython qualifies a class nested in a Python class by module only; Python's
    # __qualname__ (and so the documented name) also includes the enclosing class.
    python_classes: set[str] = set()
    exceptions: set[str] = set()
    names = _module_names(module_node)
    property_roles = _python_property_roles(module_node, names)
    method_decorators = _python_method_decorators(module_node, names)

    def nested_name(name: str, member_parent: str | None) -> str | None:
        if member_parent not in python_classes:
            return None
        qualified_name = f"{member_parent}.{name}"
        logger.debug("Qualifying nested Python member %s as %s", name, qualified_name)
        return qualified_name

    def python_def(node: Any, member_parent: str | None) -> Declaration | None:
        """Return a Python ``def`` as a function or property; None for others."""
        entry = getattr(node, "entry", None)
        position_path, line = _node_location(node)
        if entry is None or position_path != source_path or line is None:
            return None
        if getattr(node, "type", None) is not None:
            return None
        qualified_name = nested_name(str(node.name), member_parent) or str(
            entry.qualified_name
        )
        role = None
        if member_parent in python_classes:
            role = property_roles.get((line, node.pos[2], str(node.name)))
        decorators = method_decorators.get((line, node.pos[2], str(node.name)), frozenset())
        if role is not None:
            return _python_property(
                node,
                role,
                qualified_name,
                source_path,
                line,
                member_parent,
                markers=_python_property_markers(qualified_name, decorators),
            )
        markers = (
            _python_method_markers(qualified_name, node, decorators)
            if member_parent is not None
            else ()
        )
        logger.debug(
            "Extracted Python def %s from %s:%d (async: %s)",
            qualified_name,
            source_path,
            line,
            _is_async_def(node),
        )
        parameters, return_type = _python_parameters(node, str(node.name))
        header = _written_header(headers, str(node.name), line, parameters, qualified_name)
        if header is not None:
            parameters = _written_python_parameters(parameters, header)
            return_type = header.return_annotation
        comment = type_comments.for_function(str(node.name), line)
        if comment is not None:
            parameters, return_type = _with_type_comment(
                qualified_name,
                parameters,
                return_type,
                comment,
                is_method=member_parent is not None,
            )
        parameters = _without_receiver_parameter(
            qualified_name, parameters, member_parent=member_parent, markers=markers
        )
        logger.debug(
            "Parameters of %s: %s; return %s", qualified_name, parameters, return_type
        )
        parts = _python_signature_parts(node)
        docstring = _text(getattr(node, "doc", None))
        declaration = Declaration(
            qualified_name=qualified_name,
            kind="function",
            signature=format_signature(parts, parameters, return_type, typed=True),
            type_spelling=None,
            docstring=docstring,
            docstring_line=_docstring_line(headers, str(node.name), line, docstring),
            visibility=str(getattr(node, "visibility", "public")),
            source_path=source_path,
            line=line,
            member_parent=member_parent,
            signature_key=("python",),
            parameters=parameters,
            return_type=return_type,
            untyped_signature=format_signature(
                parts, parameters, return_type, typed=False
            ),
            markers=markers,
            signature_parts=parts,
        )
        if decorators & _OVERLOAD_DECORATORS:
            logger.debug("Overload of %s: %s", qualified_name, declaration.signature)
            overload_stubs.setdefault(qualified_name, []).append(declaration)
            return None
        return declaration

    def c_function(node: Any, member_parent: str | None) -> None:
        """Append the declaration of a ``cdef`` or ``cpdef`` function node."""
        entry = getattr(node, "entry", None)
        if entry is not None:
            collector.exclude(member_parent, str(entry.name).split("[", 1)[0])
        position_path, line = _node_location(node)
        if entry is None or position_path != source_path or line is None:
            return
        declarations.append(
            _function_declaration(
                qualified_name=str(entry.qualified_name),
                function_name=str(entry.name),
                function_type=node.type,
                docstring=_text(getattr(node, "doc", None)),
                visibility=str(node.visibility),
                source_path=source_path,
                line=line,
                member_parent=member_parent,
                markers=_c_method_markers(entry),
                headers=headers,
            )
        )

    def visit(node: Any, member_parent: str | None = None) -> None:
        current_parent = member_parent
        if isinstance(node, PyClassDefNode):
            collector.exclude(member_parent, str(node.name))
            entry = getattr(node, "entry", None)
            position_path, line = _node_location(node)
            if position_path == source_path and line is not None:
                qualified_name = nested_name(str(node.name), member_parent) or (
                    str(entry.qualified_name)
                    if entry is not None
                    else f"{module_name}.{node.name}"
                )
                python_classes.add(qualified_name)
                kind = (
                    "exception"
                    if _is_exception_class(
                        node, exceptions, qualified_name, names, module_name
                    )
                    else "python_class"
                )
                if kind == "exception":
                    exceptions.add(qualified_name)
                class_markers = _python_class_markers(qualified_name, node, names)
                declarations.append(
                    Declaration(
                        qualified_name=qualified_name,
                        kind=kind,
                        signature=f"class {node.name}",
                        type_spelling=None,
                        docstring=_text(getattr(node, "doc", None)),
                        visibility=str(getattr(node, "visibility", "public")),
                        source_path=source_path,
                        line=line,
                        member_parent=member_parent,
                        bases=_python_class_bases(node, qualified_name, module_name),
                        markers=class_markers,
                    )
                )
                current_parent = qualified_name
                logger.debug(
                    "Extracted Python class %s from %s:%d",
                    qualified_name,
                    source_path,
                    line,
                )
        elif isinstance(node, CClassDefNode):
            collector.exclude(member_parent, str(node.class_name))
            entry = getattr(node, "entry", None)
            position_path, line = _node_location(node)
            if entry is not None and position_path == source_path and line is not None:
                qualified_name = str(entry.qualified_name)
                declarations.append(
                    Declaration(
                        qualified_name=qualified_name,
                        kind=_extension_type_kind(entry),
                        signature=f"cdef class {node.class_name}",
                        type_spelling=str(entry.type),
                        docstring=_text(getattr(node, "doc", None)),
                        visibility=str(node.visibility),
                        source_path=source_path,
                        line=line,
                        bases=_extension_type_bases(entry, qualified_name),
                        markers=_extension_type_markers(qualified_name, entry),
                    )
                )
                current_parent = qualified_name
        elif isinstance(node, _PROPERTY_NODES):
            collector.exclude(member_parent, str(node.name))
            declaration = _extension_property(node, source_path, member_parent)
            if declaration is not None:
                declarations.append(declaration)
            return
        elif isinstance(node, FusedCFuncDefNode) and getattr(node, "node", None) is not None:
            # One declaration from the generic definition; its children are the
            # specializations (``twice[int]`` on Cython 3.3, ``__pyx_fuse_0twice`` before)
            # and the ``__pyx_fused_cpdef`` dispatcher.
            generic = node.node
            logger.debug(
                "Documenting fused function %s once (%d specialization(s))",
                getattr(generic, "name", None),
                len(getattr(node, "nodes", None) or ()),
            )
            if isinstance(generic, CFuncDefNode):
                c_function(generic, member_parent)
            elif isinstance(generic, DefNode):
                collector.exclude(member_parent, str(generic.name))
                declaration = python_def(generic, member_parent)
                if declaration is not None:
                    declarations.append(declaration)
            return
        elif isinstance(node, DefNode):
            collector.exclude(member_parent, str(node.name))
            if member_parent in python_classes and node.name == "__init__":
                collector.instance_attributes(node, member_parent)
            declaration = python_def(node, member_parent)
            if declaration is not None:
                declarations.append(declaration)
            return
        elif isinstance(node, _ASSIGNMENT_NODES):
            # A lambda on the right-hand side is not a documented ``def``.
            collector.assignment(node, member_parent)
            return
        elif isinstance(node, FromImportStatNode):
            for _, target in node.items:
                collector.exclude(member_parent, str(getattr(target, "name", target)))
        elif isinstance(node, CFuncDefNode):
            c_function(node, member_parent)
            # The body holds local variables, not members (as for a Python ``def``).
            logger.debug(
                "Not scanning the body of C function %s for data",
                getattr(getattr(node, "entry", None), "qualified_name", None),
            )
            return

        for child in _child_nodes(node):
            visit(child, current_parent)

    visit(module_node)
    declarations = _with_overloads(declarations, overload_stubs)
    declarations.extend(collector.declarations())
    return declarations


def _with_overloads(
    declarations: list[Declaration], overload_stubs: dict[str, list[Declaration]]
) -> list[Declaration]:
    """Attach ``typing.overload`` stubs to their implementation, else keep the first."""
    if not overload_stubs:
        return declarations
    result: list[Declaration] = []
    attached: set[str] = set()
    for declaration in declarations:
        stubs = overload_stubs.get(declaration.qualified_name)
        if stubs and declaration.kind == "function":
            declaration = replace(declaration, overloads=_overload_records(stubs))
            attached.add(declaration.qualified_name)
            logger.debug(
                "Attached %d overload(s) to %s", len(stubs), declaration.qualified_name
            )
        result.append(declaration)
    for name, stubs in overload_stubs.items():
        if name not in attached:
            logger.debug("Overloads of %s have no implementation; keeping the first", name)
            result.append(replace(stubs[0], overloads=_overload_records(stubs)))
    return result


def _overload_records(stubs: list[Declaration]) -> tuple[Overload, ...]:
    return tuple(
        Overload(
            signature=stub.signature or "",
            untyped_signature=stub.untyped_signature or "",
            parameters=stub.parameters or (),
            return_type=stub.return_type,
        )
        for stub in stubs
    )


def _with_type_comment(
    qualified_name: str,
    parameters: tuple[Parameter, ...],
    return_type: str | None,
    comment: TypeComment,
    *,
    is_method: bool,
) -> tuple[tuple[Parameter, ...], str | None]:
    """Apply a function type comment to a ``def`` that has no annotations.

    A method's comment may leave out ``self`` or ``cls``; any other count mismatch
    applies only the return type.
    """
    if return_type is not None or any(p.type_spelling for p in parameters):
        logger.debug("Annotations of %s win over its type comment", qualified_name)
        return parameters, return_type
    types = comment.argument_types
    targets = parameters
    if types is not None and is_method and len(types) == len(parameters) - 1:
        targets = parameters[1:]
    if types is not None and len(types) == len(targets):
        typed = {
            parameter.name: replace(parameter, type_spelling=spelling, annotated=True)
            for parameter, spelling in zip(targets, types)
        }
        parameters = tuple(typed.get(parameter.name, parameter) for parameter in parameters)
    elif types is not None:
        logger.debug(
            "Type comment of %s has %d type(s) for %d parameter(s); using its return only",
            qualified_name,
            len(types),
            len(parameters),
        )
    logger.debug("Type comment of %s: %s -> %s", qualified_name, types, comment.return_type)
    return parameters, comment.return_type


@dataclass(frozen=True)
class _ModuleNames:
    """Module-level names: simple aliases (``A = KeyError``, imports) and all bindings."""

    aliases: dict[str, str]
    bound: frozenset[str]

    def resolve(self, spelling: str) -> str:
        """Spell a dotted name through the module's aliases, e.g. ``b.X`` as ``builtins.X``."""
        for _ in range(_ALIAS_DEPTH):
            head, dot, rest = spelling.partition(".")
            target = self.aliases.get(head)
            if target is None or target == head:
                break
            spelling = f"{target}{dot}{rest}"
        return spelling


_ALIAS_DEPTH = 8
_SCOPE_NODES = (PyClassDefNode, CClassDefNode, DefNode, CFuncDefNode)


def _module_names(module_node: Any) -> _ModuleNames:
    """Collect the module's names bound once to another name or an imported module."""
    candidates: dict[str, str] = {}
    counts: dict[str, int] = {}

    def bind(name: str, target: str | None) -> None:
        counts[name] = counts.get(name, 0) + 1
        if target is not None:
            candidates[name] = target

    stack = list(_child_nodes(module_node))
    while stack:
        node = stack.pop()
        if isinstance(node, _SCOPE_NODES):
            name = getattr(node, "name", None) or getattr(node, "class_name", None)
            if name is not None:
                bind(str(name), None)
            continue
        if isinstance(node, SingleAssignmentNode) and type(node.lhs).__name__ == "NameNode":
            bind(str(node.lhs.name), _alias_target(str(node.lhs.name), node.rhs))
        elif isinstance(node, FromImportStatNode):
            module = _text(getattr(getattr(node.module, "module_name", None), "value", None))
            for imported, target in getattr(node, "items", ()):
                if type(target).__name__ == "NameNode" and module is not None:
                    bind(str(target.name), f"{module}.{imported}")
        stack.extend(_child_nodes(node))
    aliases = {
        name: target for name, target in candidates.items() if counts.get(name) == 1
    }
    scope_entries = getattr(getattr(module_node, "scope", None), "entries", None) or {}
    bound = frozenset(str(name) for name in scope_entries) | frozenset(counts)
    logger.debug("Module aliases: %s", aliases)
    return _ModuleNames(aliases, bound)


def _alias_target(name: str, value: Any) -> str | None:
    """Return what ``name = value`` names: a dotted name or an imported module."""
    if type(value).__name__ == "ImportNode":
        module = _text(getattr(getattr(value, "module_name", None), "value", None))
        if module is None:
            return None
        # ``import a.b`` binds ``a``; ``import a.b as c`` binds the submodule.
        top = module.partition(".")[0]
        return top if name == top else module
    return _dotted_spelling(value)


def _module_statements(module_node: Any) -> list[Any]:
    """Return the module's statement nodes, not descending into scopes, in source order."""
    statements: list[Any] = []
    stack = list(_child_nodes(module_node))
    while stack:
        node = stack.pop()
        if isinstance(node, _SCOPE_NODES):
            continue
        statements.append(node)
        stack.extend(_child_nodes(node))
    statements.sort(key=lambda node: tuple(getattr(node, "pos", (None, 0, 0))[1:3]))
    return statements


def _absolute_module(
    module_name: str, relative: str, level: int, is_package: bool
) -> str | None:
    """Make the module of a (possibly relative) import absolute; None if impossible."""
    if level == 0:
        return relative
    parts = module_name.split(".")
    package = parts if is_package else parts[:-1]
    up = level - 1
    if up > len(package) or (up == len(package) and not relative):
        logger.debug(
            "Cannot make %s (level %d) absolute in %s", relative, level, module_name
        )
        return None
    package = package[: len(package) - up]
    return ".".join([*package, relative] if relative else package)


def _imported_names(
    module_node: Any, *, module_name: str, is_package: bool
) -> tuple[ImportedName, ...]:
    """Return names bound by ``from m import X`` and ``from m cimport X``.

    ``import m`` binds a module, never a member, and star imports name nothing, so
    neither is recorded. The first binding of each local name is kept.
    """
    imports: dict[str, ImportedName] = {}
    for node in _module_statements(module_node):
        node_type = type(node).__name__
        if node_type == "FromCImportStatNode":
            module = _absolute_module(
                module_name,
                str(node.module_name or ""),
                int(getattr(node, "relative_level", 0) or 0),
                is_package,
            )
            if module is None:
                continue
            for position, name, as_name in getattr(node, "imported_names", ()) or ():
                local_name = str(as_name or name)
                imports.setdefault(
                    local_name,
                    ImportedName(local_name, module, str(name), "cimport", position[1]),
                )
        elif isinstance(node, FromImportStatNode):
            import_node = getattr(node, "module", None)
            relative = _text(getattr(getattr(import_node, "module_name", None), "value", None))
            module = _absolute_module(
                module_name,
                relative or "",
                int(getattr(import_node, "level", 0) or 0),
                is_package,
            )
            if module is None:
                continue
            for imported, target in getattr(node, "items", ()):
                if str(imported) == "*":
                    logger.debug("Ignoring a star import from %s", module)
                    continue
                if type(target).__name__ != "NameNode":
                    continue
                local_name = str(target.name)
                imports.setdefault(
                    local_name,
                    ImportedName(local_name, module, str(imported), "import", node.pos[1]),
                )
    return tuple(imports.values())


_MODULE_ALL = "__all__"
_ALL_SEQUENCE_NODES = frozenset({"ListNode", "TupleNode"})
_ALL_STRING_NODES = frozenset({"UnicodeNode", "StringNode"})


def _module_all(
    module_node: Any, source_path: Path, module_name: str
) -> tuple[tuple[str, ...] | None, ParseDiagnostic | None]:
    """Read a literal ``__all__``; warn when it is assigned more than once or computed.

    Only one assignment of a list or tuple of string literals is read. Augmented
    assignments and method calls on ``__all__`` (``append``, ``extend``) make it
    unreadable without running the module.
    """
    assignments: list[Any] = []
    mutations: list[Any] = []
    for node in _module_statements(module_node):
        if isinstance(node, SingleAssignmentNode):
            target = getattr(node, "lhs", None)
            if type(target).__name__ == "NameNode" and str(target.name) == _MODULE_ALL:
                assignments.append(node)
        elif type(node).__name__ == "ExprStatNode" and _mentions_module_all(node):
            mutations.append(node)
    if not assignments and not mutations:
        return None, None
    values = _literal_strings(assignments[0].rhs) if len(assignments) == 1 else None
    if values is not None and not mutations:
        return values, None
    first = min((*assignments, *mutations), key=lambda node: tuple(node.pos[1:3]))
    message = (
        f"Ignoring __all__ of module {module_name}: only one literal list or tuple of "
        "strings is supported"
    )
    logger.debug(
        "%s (%d assignment(s), %d mutation(s))",
        message,
        len(assignments),
        len(mutations),
    )
    diagnostic = ParseDiagnostic(
        code="unsupported-module-all",
        severity="warning",
        message=message,
        source_path=source_path,
        line=first.pos[1],
        column=first.pos[2],
        raw_message="",
    )
    return None, diagnostic


def _mentions_module_all(node: Any) -> bool:
    """Return whether an expression statement uses ``__all__`` (``__all__.append(x)``)."""
    stack = [node]
    while stack:
        current = stack.pop()
        if type(current).__name__ == "NameNode" and str(current.name) == _MODULE_ALL:
            return True
        stack.extend(_child_nodes(current))
    return False


def _literal_strings(expression: Any) -> tuple[str, ...] | None:
    """Return the strings of a list or tuple literal; None for anything else."""
    if type(expression).__name__ not in _ALL_SEQUENCE_NODES:
        return None
    values: list[str] = []
    for item in getattr(expression, "args", None) or ():
        if type(item).__name__ not in _ALL_STRING_NODES:
            return None
        value = getattr(item, "value", None)
        if value is None:
            return None
        values.append(value.decode() if isinstance(value, bytes) else str(value))
    return tuple(values)


def _python_property_roles(
    module_node: Any, names: _ModuleNames
) -> dict[tuple[int, int, str], str]:
    """Map Python-class property accessors to their role.

    ``property`` starts a property (``@property``, ``@a.setter def b``); ``getter``,
    ``setter`` and ``deleter`` add an accessor to the property of the same name.
    Cython turns a decorated Python method into a ``name = decorator(name)``
    assignment at the position of the ``def``; the key is that position and name.
    """
    roles: dict[tuple[int, int, str], str] = {}
    stack = [module_node]
    while stack:
        node = stack.pop()
        if isinstance(node, SingleAssignmentNode):
            role = _property_role(node, names)
            if role is not None:
                roles[(node.pos[1], node.pos[2], str(node.lhs.name))] = role
        stack.extend(_child_nodes(node))
    logger.debug("Python property accessors: %s", roles)
    return roles


def _child_nodes(node: Any) -> list[Any]:
    """Return the direct child nodes of a parse-tree node."""
    children: list[Any] = []
    for attribute in getattr(node, "child_attrs", ()):
        child = getattr(node, attribute, None)
        if isinstance(child, (list, tuple)):
            children.extend(item for item in child if item is not None)
        elif child is not None:
            children.append(child)
    return children


_PROPERTY_DECORATORS = frozenset(
    {"property", "builtins.property", "cached_property", "functools.cached_property"}
)
_ACCESSOR_ROLES = frozenset({"getter", "setter", "deleter"})


_NEW_PROPERTY = "property"


def _property_role(node: Any, names: _ModuleNames) -> str | None:
    """Return the property role of a ``name = decorator(name)`` assignment."""
    target = getattr(node, "lhs", None)
    if type(target).__name__ != "NameNode":
        return None
    function = getattr(getattr(node, "rhs", None), "function", None)
    spelling = _dotted_spelling(function)
    if spelling is not None and names.resolve(spelling) in _PROPERTY_DECORATORS:
        return _NEW_PROPERTY
    if type(function).__name__ != "AttributeNode":
        return None
    owner = getattr(function, "obj", None)
    attribute = str(getattr(function, "attribute", ""))
    if attribute not in _ACCESSOR_ROLES or type(owner).__name__ != "NameNode":
        return None
    if str(owner.name) != str(target.name):
        # ``@a.setter def b`` binds a new property ``b`` copied from ``a``.
        logger.debug("Accessor %s.%s defines property %s", owner.name, attribute, target.name)
        return _NEW_PROPERTY
    return attribute


_ABSTRACT_DECORATORS = frozenset({"abc.abstractmethod"})
_OVERLOAD_DECORATORS = frozenset({"typing.overload", "typing_extensions.overload"})
_FINAL_DECORATORS = frozenset({"typing.final", "typing_extensions.final"})
# Guards a malformed decorator chain; real chains are a few calls deep.
_MAX_DECORATOR_DEPTH = 32
_CALL_NODES = frozenset({"SimpleCallNode", "PyMethodCallNode", "GeneralCallNode"})


def _decorator_chain(expression: Any, names: _ModuleNames) -> frozenset[str]:
    """Return the resolved names of the calls wrapping a decorated definition.

    Cython turns ``@a @b def f`` into ``f = a(b(f))``; each call's first positional
    argument is the next call of the chain.
    """
    found: set[str] = set()
    for _ in range(_MAX_DECORATOR_DEPTH):
        if type(expression).__name__ not in _CALL_NODES:
            break
        spelling = _dotted_spelling(getattr(expression, "function", None))
        if spelling is not None:
            found.add(names.resolve(spelling))
        expression = _first_call_argument(expression)
    return frozenset(found)


def _first_call_argument(call: Any) -> Any:
    """Return the first positional argument of a call node, or None."""
    for attribute in ("args", "arg_tuple", "positional_args"):
        value = getattr(call, attribute, None)
        if value is None:
            continue
        arguments = value if isinstance(value, list) else getattr(value, "args", None)
        return arguments[0] if arguments else None
    return None


def _python_method_decorators(
    module_node: Any, names: _ModuleNames
) -> dict[tuple[int, int, str], frozenset[str]]:
    """Map decorated Python methods to their resolved decorator names.

    The key is the position and name of the ``name = decorator(name)`` assignment,
    which is the position of the method's ``DefNode``.
    """
    decorators: dict[tuple[int, int, str], frozenset[str]] = {}
    stack = [module_node]
    while stack:
        node = stack.pop()
        stack.extend(_child_nodes(node))
        if not isinstance(node, SingleAssignmentNode):
            continue
        target = getattr(node, "lhs", None)
        if type(target).__name__ != "NameNode":
            continue
        found = _decorator_chain(getattr(node, "rhs", None), names)
        if found:
            key = (node.pos[1], node.pos[2], str(target.name))
            decorators[key] = decorators.get(key, frozenset()) | found
    logger.debug("Python method decorators: %s", decorators)
    return decorators


def _ordered_markers(markers: Iterable[str]) -> tuple[DeclarationMarker, ...]:
    """Return ``markers`` in ``DECLARATION_MARKERS`` order."""
    present = set(markers)
    return tuple(marker for marker in DECLARATION_MARKERS if marker in present)


def _logged_markers(
    qualified_name: str, markers: Iterable[str]
) -> tuple[DeclarationMarker, ...]:
    """Order ``markers`` and log them when there are any."""
    ordered = _ordered_markers(markers)
    if ordered:
        logger.debug("Markers of %s: %s", qualified_name, ", ".join(ordered))
    return ordered


def _python_method_markers(
    qualified_name: str, node: Any, decorators: frozenset[str]
) -> tuple[DeclarationMarker, ...]:
    """Static and class methods from the compiler's flags; the rest from decorators."""
    markers: set[str] = set()
    if getattr(node, "is_staticmethod", False):
        markers.add("staticmethod")
    if getattr(node, "is_classmethod", False):
        markers.add("classmethod")
    if decorators & _ABSTRACT_DECORATORS:
        markers.add("abstractmethod")
    if decorators & _FINAL_DECORATORS:
        markers.add("final")
    return _logged_markers(qualified_name, markers)


def _python_property_markers(
    qualified_name: str, decorators: frozenset[str]
) -> tuple[DeclarationMarker, ...]:
    """A Python property is marked abstract by ``abc.abstractmethod``."""
    abstract = ("abstractmethod",) if decorators & _ABSTRACT_DECORATORS else ()
    return _logged_markers(qualified_name, abstract)


def _python_class_markers(
    qualified_name: str, node: Any, names: _ModuleNames
) -> tuple[DeclarationMarker, ...]:
    """A Python class is final when ``typing.final`` decorates it.

    Cython keeps a class's decorator calls in ``PyClassDefNode.class_result``.
    """
    decorators = _decorator_chain(getattr(node, "class_result", None), names)
    final = ("final",) if decorators & _FINAL_DECORATORS else ()
    return _logged_markers(qualified_name, final)


def _extension_type_markers(
    qualified_name: str, entry: Any
) -> tuple[DeclarationMarker, ...]:
    """An extension type is final when ``cython.final`` decorates it."""
    final = ("final",) if getattr(entry.type, "is_final_type", False) else ()
    return _logged_markers(qualified_name, final)


def _c_method_markers(entry: Any) -> tuple[DeclarationMarker, ...]:
    """Return the markers of a ``cdef`` or ``cpdef`` method; none for a function.

    Cython marks every method of a ``cython.final`` class final; only a method of a
    class that is not final itself carries the marker.
    """
    owner = getattr(getattr(entry, "scope", None), "parent_type", None)
    if owner is None:
        return ()
    markers: set[str] = set()
    if getattr(entry.type, "is_static_method", False):
        markers.add("staticmethod")
    if getattr(entry, "is_final_cmethod", False) and not getattr(
        owner, "is_final_type", False
    ):
        markers.add("final")
    return _logged_markers(str(entry.qualified_name), markers)


def _python_property(
    node: Any,
    role: str,
    qualified_name: str,
    source_path: Path,
    line: int,
    member_parent: str | None,
    *,
    markers: tuple[DeclarationMarker, ...] = (),
) -> Declaration | None:
    """Return the property a decorator starts; accessors of it add nothing."""
    if role != _NEW_PROPERTY:
        logger.debug(
            "Accessor %s of property %s is part of the property", role, qualified_name
        )
        return None
    logger.debug("Extracted property %s from %s:%d", qualified_name, source_path, line)
    return Declaration(
        qualified_name=qualified_name,
        kind="property",
        signature=_property_signature(
            str(node.name), getattr(node, "return_type_annotation", None)
        ),
        untyped_signature=f"property {node.name}",
        type_spelling=None,
        docstring=_text(getattr(node, "doc", None)),
        visibility=str(getattr(node, "visibility", "public")),
        source_path=source_path,
        line=line,
        member_parent=member_parent,
        signature_key=("python",),
        markers=markers,
    )


def _extension_property(
    node: Any, source_path: Path, member_parent: str | None
) -> Declaration | None:
    """Return the property declared by a ``PropertyNode`` of an extension type.

    The synthetic property of a ``cdef public``/``readonly`` attribute is skipped:
    the attribute is documented as a field.
    """
    entry = getattr(node, "entry", None)
    if getattr(entry, "is_variable", False):
        logger.debug("Skipping synthetic property of attribute %s", node.name)
        return None
    position_path, line = _node_location(node)
    if member_parent is None or position_path != source_path or line is None:
        return None
    getter = next(
        (
            statement
            for statement in getattr(getattr(node, "body", None), "stats", ())
            if isinstance(statement, DefNode) and str(statement.name) == "__get__"
        ),
        None,
    )
    qualified_name = f"{member_parent}.{node.name}"
    logger.debug("Extracted property %s from %s:%d", qualified_name, source_path, line)
    return Declaration(
        qualified_name=qualified_name,
        kind="property",
        signature=_property_signature(
            str(node.name), getattr(getter, "return_type_annotation", None)
        ),
        untyped_signature=f"property {node.name}",
        type_spelling=None,
        docstring=_text(getattr(node, "doc", None))
        or _text(getattr(getter, "doc", None)),
        visibility="public",
        source_path=source_path,
        line=line,
        member_parent=member_parent,
        signature_key=("python",),
    )


def _property_signature(name: str, annotation: Any) -> str:
    """Spell ``property <name>``, with the getter's return annotation if any."""
    spelling = _python_expression_spelling(annotation)
    return f"property {name}: {spelling}" if spelling else f"property {name}"


def _is_exception_class(
    node: Any,
    exceptions: set[str],
    qualified_name: str,
    names: _ModuleNames,
    module_name: str,
) -> bool:
    """Return whether a Python class derives from a builtin or known exception."""
    tuple_node = getattr(node, "orig_bases", None) or getattr(node, "bases", None)
    for expression in getattr(tuple_node, "args", None) or ():
        if _is_exception_base(expression, exceptions, names, module_name):
            logger.debug(
                "Class %s is an exception (base %s)",
                qualified_name,
                _dotted_spelling(expression),
            )
            return True
    return False


def _is_exception_base(
    expression: Any, exceptions: set[str], names: _ModuleNames, module_name: str
) -> bool:
    """Return whether one base expression names an exception class.

    The spelling is resolved through module aliases; a builtin name counts only
    when the module does not bind that name itself.
    """
    spelling = _dotted_spelling(expression)
    if spelling is not None:
        resolved = names.resolve(spelling)
        if f"{module_name}.{resolved}" in exceptions:
            return True
        if resolved.startswith("builtins."):
            name: str | None = resolved.removeprefix("builtins.")
        elif resolved.partition(".")[0] in names.bound:
            name = None
        else:
            name = resolved
        builtin = getattr(builtins, name, None) if name and "." not in name else None
        if isinstance(builtin, type) and issubclass(builtin, BaseException):
            return True
    entry = getattr(expression, "entry", None)
    if str(getattr(entry, "qualified_name", "")) in exceptions:
        return True
    # A name bound to an extension type keeps the type on ``type_entry``; its
    # ``entry`` is the module variable holding the type object.
    for candidate in (getattr(expression, "type_entry", None), entry):
        if _extends_exception_type(getattr(candidate, "type", None)):
            return True
    return False


def _extension_type_kind(entry: Any) -> DeclarationKind:
    """Return ``exception`` for a ``cdef class`` deriving from an exception, as autodoc.

    autodoc documents every ``BaseException`` subclass as an exception, compiled or not.
    """
    if _extends_exception_type(getattr(entry, "type", None)):
        logger.debug("Extension type %s is an exception", entry.qualified_name)
        return "exception"
    return "extension_type"


def _extends_exception_type(base_type: Any) -> bool:
    """Return whether an extension type derives from a builtin exception type."""
    if not getattr(base_type, "is_extension_type", False):
        return False
    while base_type is not None:
        if getattr(base_type, "is_exception_type", False):
            return True
        base_type = getattr(base_type, "base_type", None)
    return False


def _function_declaration(
    *,
    qualified_name: str,
    function_name: str,
    function_type: Any,
    docstring: str | None,
    visibility: str,
    source_path: Path,
    line: int,
    member_parent: str | None,
    markers: tuple[DeclarationMarker, ...] = (),
    headers: FunctionHeaders = FunctionHeaders(),
) -> Declaration:
    """Return a ``cdef``/``cpdef`` function spelled from its header as written.

    The compiler's analysed types give the structure (``signature_key``, the keyword);
    without a matching header the signature keeps the compiler's spelling.
    """
    return_type = str(function_type.return_type)
    argument_types = tuple(str(argument.type) for argument in function_type.args)
    parameters = tuple(
        Parameter(str(argument.name or ""), "c", str(argument.type), None, annotated=False)
        for argument in function_type.args
    )
    varargs = bool(function_type.has_varargs)
    prefix = "cpdef" if function_type.is_overridable else "cdef"

    header = _written_header(headers, function_name, line, parameters, qualified_name)
    if header is None:
        parts = _compiler_signature_parts(prefix, function_name, function_type)
        hint_return_type = None if return_type == "void" else return_type
    else:
        parameters = _written_c_parameters(parameters, header)
        written_return = header.return_text
        parts = SignatureParts(
            head=" ".join(part for part in (prefix, written_return, function_name) if part),
            untyped_head=f"{prefix} {function_name}",
            tail=f" {header.tail}" if header.tail else "",
            varargs=varargs,
        )
        hint_return_type = None if written_return in (None, "void") else written_return
    parameters = _without_receiver_parameter(
        qualified_name, parameters, member_parent=member_parent, markers=markers
    )
    signature = format_signature(parts, parameters, None, typed=True)
    untyped_signature = format_signature(parts, parameters, None, typed=False)
    logger.debug("Written signature of %s: %s", qualified_name, signature)
    logger.debug(
        "Parameters of %s: %s; return %s", qualified_name, parameters, hint_return_type
    )

    signature_key = (
        return_type,
        *argument_types,
        f"varargs:{varargs}",
        f"optional:{function_type.optional_arg_count}",
        f"nogil:{bool(function_type.nogil)}",
    )
    return Declaration(
        qualified_name=qualified_name,
        kind="function",
        signature=signature,
        type_spelling=return_type,
        docstring=docstring,
        docstring_line=_docstring_line(headers, function_name, line, docstring),
        visibility=visibility,
        source_path=source_path,
        line=line,
        member_parent=member_parent,
        signature_key=signature_key,
        parameters=parameters,
        return_type=hint_return_type,
        untyped_signature=untyped_signature,
        markers=markers,
        signature_parts=parts,
    )


def _without_receiver_parameter(
    qualified_name: str,
    parameters: tuple[Parameter, ...],
    *,
    member_parent: str | None,
    markers: tuple[DeclarationMarker, ...],
) -> tuple[Parameter, ...]:
    """Drop the receiver of an instance or class method, as autodoc does.

    Static methods and functions keep their first parameter, and so does a method whose
    first parameter is ``*args`` or ``**kwargs``.
    """
    if (
        member_parent is None
        or "staticmethod" in markers
        or not parameters
        or parameters[0].kind in ("var_positional", "var_keyword")
    ):
        return parameters
    logger.debug("Dropping receiver %s of %s", parameters[0].name, qualified_name)
    return parameters[1:]


def _compiler_signature_parts(
    prefix: str, function_name: str, function_type: Any
) -> SignatureParts:
    """Return signature parts spelled from the compiler's analysed function type."""
    suffix = ""
    exception_value = function_type.exception_value
    if function_type.exception_check == "+":
        suffix += " except +"
    elif exception_value is not None:
        exception_marker = "?" if function_type.exception_check else ""
        suffix += f" except{exception_marker} {exception_value}"
    elif function_type.exception_check:
        suffix += " except *"
    if function_type.nogil:
        suffix += " nogil"
    return SignatureParts(
        head=f"{prefix} {function_type.return_type} {function_name}",
        untyped_head=f"{prefix} {function_name}",
        tail=suffix,
        varargs=bool(function_type.has_varargs),
    )


def _docstring_line(
    headers: FunctionHeaders, name: str, line: int, docstring: str | None
) -> int | None:
    """Return the line where a function's docstring starts, read from its header."""
    if docstring is None:
        return None
    header = headers.for_function(name, line)
    if header is None or header.docstring_line is None:
        logger.debug("No docstring line of %s at line %d", name, line)
        return None
    return header.docstring_line


def _written_header(
    headers: FunctionHeaders,
    name: str,
    line: int,
    parameters: tuple[Parameter, ...],
    qualified_name: str,
) -> FunctionHeader | None:
    """Return the header of a function when it agrees with the compiler's parameters.

    The written parameters must match the compiler's by count, star kind, and name
    (an unnamed compiler parameter matches any); otherwise the function keeps its
    compiler spelling.
    """
    header = headers.for_function(name, line)
    reason = None
    if header is None:
        reason = "no header"
    elif len(header.parameters) != len(parameters):
        reason = (
            f"{len(header.parameters)} written vs {len(parameters)} compiler parameters"
        )
    else:
        reason = _parameter_mismatch(header.parameters, parameters)
    if reason is not None:
        logger.debug(
            "Signature of %s falls back to compiler spelling: %s", qualified_name, reason
        )
        return None
    return header


_STARS = {"var_positional": "*", "var_keyword": "**"}
# The defaults a .pxd writes for a value only its implementation knows.
_UNKNOWN_DEFAULTS = frozenset({"*", "?"})


def _parameter_mismatch(
    written: tuple[WrittenParameter, ...], parameters: tuple[Parameter, ...]
) -> str | None:
    for index, (item, parameter) in enumerate(zip(written, parameters)):
        if item.star != _STARS.get(parameter.kind, ""):
            return f"parameter {index} has star {item.star!r}"
        if parameter.name and item.name != parameter.name:
            return f"parameter {index} is written {item.name!r}, not {parameter.name!r}"
    return None


def _written_c_parameters(
    parameters: tuple[Parameter, ...], header: FunctionHeader
) -> tuple[Parameter, ...]:
    """Spell C function parameters as written.

    A .pxd's ``=*`` or ``=?`` is an unknown default, shown as ``...`` until the .pyx
    default fills it in.
    """
    result: list[Parameter] = []
    for parameter, item in zip(parameters, header.parameters):
        default = "..." if item.default in _UNKNOWN_DEFAULTS else item.default
        if item.annotation is not None:
            # ``x: list`` in a cdef or cpdef header: the annotation is the type.
            result.append(
                replace(
                    parameter,
                    type_spelling=item.annotation,
                    annotated=True,
                    default=default,
                    spelling=None,
                )
            )
            continue
        if item.declarator is not None:
            type_spelling, spelling = item.type_text, item.declarator
        elif not parameter.name:
            # An unnamed parameter written as one word is its type (``Point``).
            type_spelling, spelling = item.name, None
        else:
            type_spelling, spelling = None, None
        result.append(
            replace(
                parameter,
                name=parameter.name or "",
                type_spelling=type_spelling,
                default=default,
                spelling=spelling,
            )
        )
    return tuple(result)


def _written_python_parameters(
    parameters: tuple[Parameter, ...], header: FunctionHeader
) -> tuple[Parameter, ...]:
    """Spell ``def`` parameters as written: annotation, C type, and default."""
    result: list[Parameter] = []
    for parameter, item in zip(parameters, header.parameters):
        if item.annotation is not None:
            written = replace(
                parameter, type_spelling=item.annotation, annotated=True, spelling=None
            )
        elif item.declarator is not None:
            written = replace(
                parameter,
                type_spelling=item.type_text,
                annotated=False,
                spelling=item.declarator,
            )
        else:
            written = replace(parameter, type_spelling=None, annotated=True, spelling=None)
        result.append(replace(written, default=item.default))
    return tuple(result)


def _python_parameters(
    node: Any, function_name: str
) -> tuple[tuple[Parameter, ...], str | None]:
    """Return the parameters of a ``def`` in signature order, and its return annotation.

    The order is positional-only, positional, ``*args``, keyword-only, ``**kwargs``.
    A C-typed argument (``int a``) keeps its C type with ``annotated=False``.
    """
    positional: list[Parameter] = []
    keyword_only: list[Parameter] = []
    for argument in getattr(node, "args", ()) or ():
        name = _python_argument_name(argument)
        if not name:
            logger.debug("Skipping an unnamed argument of %s", function_name)
            continue
        annotation = _python_expression_spelling(getattr(argument, "annotation", None))
        annotated = True
        type_spelling: str | None = annotation or None
        if type_spelling is None:
            type_spelling = _declared_argument_type(argument)
            annotated = type_spelling is None
        default = getattr(argument, "default", None)
        if getattr(argument, "pos_only", False):
            kind = "positional_only"
        elif getattr(argument, "kw_only", False):
            kind = "keyword_only"
        else:
            kind = "positional_or_keyword"
        parameter = Parameter(
            name,
            kind,
            type_spelling,
            _python_expression_spelling(default) if default is not None else None,
            annotated=annotated,
        )
        (keyword_only if kind == "keyword_only" else positional).append(parameter)

    star: list[Parameter] = []
    for attribute, kind in (("star_arg", "var_positional"), ("starstar_arg", "var_keyword")):
        argument = getattr(node, attribute, None)
        if argument is None:
            continue
        annotation = _python_expression_spelling(getattr(argument, "annotation", None))
        star.append(
            Parameter(_python_argument_name(argument), kind, annotation or None, None)
        )

    var_positional = [item for item in star if item.kind == "var_positional"]
    var_keyword = [item for item in star if item.kind == "var_keyword"]
    parameters = (*positional, *var_positional, *keyword_only, *var_keyword)
    return_type = (
        _python_expression_spelling(getattr(node, "return_type_annotation", None)) or None
    )
    return parameters, return_type


def _declared_argument_type(argument: Any) -> str | None:
    """Return the Cython type written before a ``def`` argument (``int a``, ``Point p``).

    An untyped argument is a plain Python object and has none; neither has the
    receiver of an extension type method, whose type Cython infers.
    """
    if getattr(argument, "is_self_arg", False):
        return None
    argument_type = getattr(argument, "type", None)
    if argument_type is None:
        return None
    if getattr(argument_type, "is_builtin_type", False):
        return str(getattr(argument_type, "name", argument_type))
    if getattr(argument_type, "is_extension_type", False) or not getattr(
        argument_type, "is_pyobject", True
    ):
        return str(argument_type)
    return None


def _python_signature_parts(node: Any) -> SignatureParts:
    """Return the parts of a ``def`` signature; the untyped form has no return."""
    entry = getattr(node, "entry", None)
    function_name = str(getattr(node, "name", None) or getattr(entry, "name", ""))
    prefix = "async def" if _is_async_def(node) else "def"
    head = f"{prefix} {function_name}"
    return SignatureParts(head=head, untyped_head=head, python=True)


def _is_async_def(node: Any) -> bool:
    """Return whether a ``def`` node is an ``async def``.

    Cython replaces an ``async def`` with an ``AsyncDefNode`` (or ``AsyncGenNode``) that
    sets ``is_coroutine`` but not the parser's ``is_async_def`` flag.
    """
    return bool(getattr(node, "is_async_def", False) or getattr(node, "is_coroutine", False))


def _python_argument_name(argument: Any) -> str:
    name = getattr(argument, "name", None)
    if name is not None:
        return str(name)
    entry = getattr(argument, "entry", None)
    if entry is not None:
        return str(getattr(entry, "name", "") or "")
    return ""


# Cython's module name for builtin types such as ``list``.
_BUILTIN_MODULE = "__builtin__"


def _is_internal_scope(scope: Any) -> bool:
    """Whether Cython created this class for itself.

    Cython marks such scopes ``is_internal``: a ``__pyx_defaults`` class holds the
    runtime default values of a function's arguments, and a ``__pyx_scope_struct``
    class holds the variables of a closure, generator, or lambda.
    """
    return bool(
        getattr(scope, "is_internal", False)
        or getattr(scope, "is_defaults_class_scope", False)
    )


def _extension_type_bases(entry: Any, qualified_name: str) -> tuple[ClassBase, ...]:
    """Return the base of an extension type from its compiler type."""
    base_type = getattr(getattr(entry, "type", None), "base_type", None)
    if base_type is None:
        logger.debug("Bases of %s: none", qualified_name)
        return ()
    name = str(base_type.name)
    module_name = getattr(base_type, "module_name", None)
    if getattr(base_type, "is_builtin_type", False) or not module_name:
        base = ClassBase(name, None, None)
    else:
        module_name = str(module_name)
        cython_name = f"{module_name}.{name}"
        own_module = qualified_name.rpartition(".")[0]
        spelling = name if module_name == own_module else cython_name
        base = ClassBase(spelling, cython_name, module_name)
    logger.debug("Bases of %s: %s", qualified_name, [base])
    return (base,)


def _python_class_bases(
    node: Any, qualified_name: str, module_name: str
) -> tuple[ClassBase, ...]:
    """Return the bases of a Python class as written in its ``class`` statement."""
    # After analysis, ``bases`` may be a call building the tuple; ``orig_bases``
    # keeps the expressions as written.
    tuple_node = getattr(node, "orig_bases", None) or getattr(node, "bases", None)
    bases: list[ClassBase] = []
    for expression in getattr(tuple_node, "args", None) or ():
        spelling = _dotted_spelling(expression)
        if spelling is None:
            logger.debug(
                "Cannot spell a base expression %s of %s; skipping it",
                type(expression).__name__,
                qualified_name,
            )
            continue
        bases.append(_python_base(expression, spelling, module_name))
    logger.debug("Bases of %s: %s", qualified_name, bases)
    return tuple(bases)


def _python_base(expression: Any, spelling: str, module_name: str) -> ClassBase:
    entry = getattr(expression, "entry", None)
    entry_type = getattr(entry, "type", None)
    if getattr(entry_type, "is_extension_type", False) and not getattr(
        entry_type, "is_builtin_type", False
    ):
        type_module = str(getattr(entry_type, "module_name", "") or module_name)
        return ClassBase(spelling, f"{type_module}.{entry_type.name}", type_module)
    entry_name = str(getattr(entry, "qualified_name", "") or "")
    if entry_name.startswith(f"{module_name}.") and "." not in spelling:
        return ClassBase(spelling, entry_name, module_name)
    return ClassBase(spelling, None, None)


def _dotted_spelling(expression: Any) -> str | None:
    """Spell a name or a dotted attribute expression; None for anything else."""
    type_name = type(expression).__name__
    if type_name == "NameNode":
        return str(expression.name)
    if type_name == "AttributeNode":
        owner = _dotted_spelling(getattr(expression, "obj", None))
        attribute = getattr(expression, "attribute", None)
        if owner is None or attribute is None:
            return None
        return f"{owner}.{attribute}"
    return None


_STRING_NODES = frozenset({"UnicodeNode", "StringNode", "BytesNode"})


def _string_literal_spelling(expression: Any) -> str | None:
    """Spell a string or bytes literal with its quotes; None for other nodes."""
    if type(expression).__name__ == "DefaultLiteralArgNode":
        expression = getattr(expression, "arg", None)
    if type(expression).__name__ not in _STRING_NODES:
        return None
    value = getattr(expression, "value", None)
    if isinstance(value, bytes):
        return repr(bytes(value))
    if value is None:
        return None
    return repr(str(value))


def _python_expression_spelling(expression: Any) -> str:
    if expression is None:
        return ""
    literal = _string_literal_spelling(expression)
    if literal is not None:
        return literal
    for attribute in ("name", "value", "pymember"):
        value = getattr(expression, attribute, None)
        if value is not None:
            return str(value)
    string_node = getattr(expression, "string", None)
    if string_node is not None:
        return str(getattr(string_node, "value", string_node))
    for attribute in ("arg", "expr", "constant_result"):
        value = getattr(expression, attribute, None)
        if value is not None:
            spelling = _python_expression_spelling(value)
            if spelling:
                return spelling
    spelling = str(expression).strip()
    return "" if spelling in {"None", "<None>"} else spelling


def _entry_location(entry: Any) -> tuple[Path | None, int | None]:
    return _position_location(getattr(entry, "pos", None))


def _node_location(node: Any) -> tuple[Path | None, int | None]:
    return _position_location(getattr(node, "pos", None))


def _position_location(position: Any) -> tuple[Path | None, int | None]:
    if not position or position[0] is None:
        return None, None
    source = position[0]
    filename = getattr(source, "filename", None)
    if filename is None:
        return None, None
    return Path(filename).resolve(), position[1]


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


_DEFINITION_START = re.compile(r"^\s*(?:async\s+def|def|cpdef|cdef|class)\b")


def _at_definition_lines(
    declarations: list[Declaration], source_path: Path
) -> list[Declaration]:
    """Move decorated declarations from their first decorator to their definition line.

    Cython positions a decorated ``def`` or class at its first decorator; the
    docstring follows the ``def``/``class`` line, so that line is reported.
    """
    try:
        lines = source_path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as error:
        logger.debug("Cannot read %s to locate decorated definitions: %s", source_path, error)
        return declarations
    located: list[Declaration] = []
    for declaration in declarations:
        line = declaration.line
        if (
            declaration.source_path == source_path
            and 0 < line <= len(lines)
            and lines[line - 1].lstrip().startswith("@")
        ):
            definition = next(
                (
                    row
                    for row in range(line + 1, len(lines) + 1)
                    if _DEFINITION_START.match(lines[row - 1])
                ),
                None,
            )
            if definition is not None:
                logger.debug(
                    "Decorated %s starts at line %d, defined at line %d",
                    declaration.qualified_name,
                    line,
                    definition,
                )
                declaration = replace(declaration, line=definition)
        located.append(declaration)
    return located


def _deduplicate_declarations(
    declarations: list[Declaration],
) -> tuple[Declaration, ...]:
    unique: dict[tuple[object, ...], Declaration] = {}
    for declaration in declarations:
        key = (
            declaration.qualified_name,
            declaration.kind,
            declaration.signature_key,
            declaration.source_path,
            declaration.line,
        )
        existing = unique.get(key)
        if existing is None or (
            declaration.docstring is not None and existing.docstring is None
        ):
            unique[key] = declaration
    # The sort is stable: declarations sharing a line (``RED, GREEN``, ``int x, y``)
    # keep the order Cython declared them in, which is their source order.
    ordered = tuple(
        sorted(
            unique.values(),
            key=lambda declaration: (str(declaration.source_path), declaration.line),
        )
    )
    logger.debug(
        "Ordered %d declaration(s) by source position: %s",
        len(ordered),
        [declaration.qualified_name for declaration in ordered],
    )
    return ordered


def _with_implementation_defaults(
    api: Declaration, implementation: Declaration
) -> Declaration:
    """Fill the .pxd's unknown (``=*``) or missing defaults from the .pyx header.

    Types and names stay as the .pxd writes them.
    """
    if (
        api.parameters is None
        or implementation.parameters is None
        or api.signature_parts is None
        or api.signature_parts.python
        or len(api.parameters) != len(implementation.parameters)
    ):
        return api
    filled = 0
    parameters: list[Parameter] = []
    for parameter, written in zip(api.parameters, implementation.parameters):
        if parameter.default in (None, "...") and written.default is not None:
            parameter = replace(parameter, default=written.default)
            filled += 1
        parameters.append(parameter)
    if not filled:
        return api
    logger.debug(
        "Filled %d default(s) of %s from its implementation", filled, api.qualified_name
    )
    merged = tuple(parameters)
    return replace(
        api,
        parameters=merged,
        signature=format_signature(api.signature_parts, merged, None, typed=True),
        untyped_signature=format_signature(
            api.signature_parts, merged, None, typed=False
        ),
    )


def _merge_implementation_declarations(
    api_declarations: tuple[Declaration, ...],
    implementation_declarations: tuple[Declaration, ...],
    implementation_path: Path,
) -> tuple[list[Declaration], list[ParseDiagnostic]]:
    implementations_by_name: dict[str, list[Declaration]] = {}
    for declaration in implementation_declarations:
        implementations_by_name.setdefault(declaration.qualified_name, []).append(
            declaration
        )

    merged: list[Declaration] = []
    diagnostics: list[ParseDiagnostic] = []
    for declaration in api_declarations:
        candidates = [
            candidate
            for candidate in implementations_by_name.get(
                declaration.qualified_name, []
            )
            if candidate.kind == declaration.kind
        ]
        matches = [
            candidate
            for candidate in candidates
            if candidate.signature_key == declaration.signature_key
        ]
        if len(matches) == 1:
            implementation = matches[0]
            declaration = _with_implementation_defaults(declaration, implementation)
            if declaration.docstring and not implementation.docstring:
                # The docstring (or ``#:`` comment) is in the .pxd: keep its location.
                logger.debug(
                    "Keeping the .pxd location of %s, which holds its docstring",
                    declaration.qualified_name,
                )
                merged.append(declaration)
                continue
            merged.append(
                replace(
                    declaration,
                    docstring=implementation.docstring or declaration.docstring,
                    source_path=implementation.source_path,
                    line=implementation.line,
                    docstring_line=implementation.docstring_line,
                )
            )
        else:
            merged.append(declaration)
            if candidates:
                message = (
                    f"Could not unambiguously match the implementation of "
                    f"{declaration.qualified_name!r} to its .pxd declaration."
                )
                diagnostics.append(
                    ParseDiagnostic(
                        code="implementation-signature-mismatch",
                        severity="warning",
                        message=message,
                        source_path=implementation_path,
                        line=candidates[0].line,
                        column=None,
                        raw_message=message,
                    )
                )

    # A .pxd is the module's C API. Declarations that exist only in the .pyx are kept,
    # after the .pxd API and in .pyx source order, when Python code can see them.
    api_names = {declaration.qualified_name for declaration in api_declarations}
    candidates = [
        declaration
        for declaration in implementation_declarations
        if declaration.qualified_name not in api_names
    ]
    # Decide parents independently of order: the parser lists the inherited entries
    # of a `cdef class Sub(Base)` before `Sub` itself, and nested Python classes
    # have members whose parent is itself a member.
    by_name = {declaration.qualified_name: declaration for declaration in candidates}
    decided: dict[str, bool] = dict.fromkeys(api_names, True)

    def is_kept(name: str) -> bool:
        if name not in decided:
            declaration = by_name.get(name)
            decided[name] = (
                declaration is not None
                and _kept_from_implementation(declaration)
                and (
                    declaration.member_parent is None
                    or is_kept(declaration.member_parent)
                )
            )
        return decided[name]

    for declaration in candidates:
        if not _kept_from_implementation(declaration):
            logger.debug(
                "Dropped .pyx-only declaration %s (%s): not visible to Python",
                declaration.qualified_name,
                declaration.kind,
            )
            continue
        parent = declaration.member_parent
        if parent is not None and not is_kept(parent):
            logger.debug(
                "Dropped .pyx-only member %s: its parent %s is not documented",
                declaration.qualified_name,
                parent,
            )
            continue
        merged.append(declaration)
        logger.debug(
            "Kept .pyx-only declaration %s (%s) from %s:%d",
            declaration.qualified_name,
            declaration.kind,
            implementation_path,
            declaration.line,
        )
    return merged, diagnostics


_CPDEF_PREFIX = "cpdef "
_PYTHON_VISIBLE_FIELDS = frozenset({"public", "readonly"})


def _kept_from_implementation(declaration: Declaration) -> bool:
    """Return whether a .pyx-only declaration is kept when a .pxd exists.

    The .pxd is the module's C API, so a .pyx-only declaration is kept only when
    Python code can see it: Python data, `def` functions and classes, `cdef class`
    types, `cpdef` functions and enums, and `public` or `readonly` fields. Plain
    `cdef` functions, methods and fields, and C types, are private to the
    implementation. An enumerator is kept with its enum; the enumerators of an
    anonymous enum are dropped, because the record does not say whether it was
    `cdef` or `cpdef`.
    """
    kind = declaration.kind
    signature = declaration.signature or ""
    if kind in {"python_class", "exception", "property", "extension_type"}:
        return True
    if kind in {"function", "variable", "field"} and declaration.signature_key == (
        "python",
    ):
        return True
    if kind in {"function", "enum"}:
        return signature.startswith(_CPDEF_PREFIX)
    if kind == "field":
        # Only fields: a `cdef public` function is C-exported, not Python-visible.
        return declaration.visibility in _PYTHON_VISIBLE_FIELDS
    return kind == "enumerator" and declaration.member_parent is not None


def _parse_diagnostics(
    raw_text: str,
    source_path: Path,
    error_count: int,
    pipeline_error: Exception | None,
) -> tuple[ParseDiagnostic, ...]:
    diagnostics: list[ParseDiagnostic] = []
    matches = tuple(_DIAGNOSTIC_LOCATION.finditer(raw_text))
    has_unresolved_import = any(
        ".pxd" in match.group("message")
        and "not found" in match.group("message")
        for match in matches
    )
    for match in matches:
        prefix = match.group("prefix")
        message = match.group("message")
        missing_pxd = ".pxd" in message and "not found" in message
        unresolved_import = missing_pxd or (
            has_unresolved_import and "is not a type identifier" in message
        )
        severity: DiagnosticSeverity
        if prefix == "warning: " or unresolved_import:
            severity = "warning"
        elif prefix == "note: ":
            severity = "note"
        else:
            severity = "error"
        diagnostics.append(
            ParseDiagnostic(
                code=(
                    "unresolved-cimport"
                    if unresolved_import
                    else "cython-compiler-diagnostic"
                ),
                severity=severity,
                message=message,
                source_path=Path(match.group("path")).resolve(),
                line=int(match.group("line")),
                column=int(match.group("column")),
                raw_message=match.group(0),
            )
        )

    has_error = any(diagnostic.severity == "error" for diagnostic in diagnostics)
    if pipeline_error is not None and not has_error:
        position = getattr(pipeline_error, "position", None)
        error_path, line = _position_location(position)
        diagnostics.append(
            ParseDiagnostic(
                code="cython-compiler-error",
                severity="error",
                message=str(getattr(pipeline_error, "message_only", pipeline_error)),
                source_path=error_path or source_path,
                line=line,
                column=position[2] if position else None,
                raw_message=str(pipeline_error),
            )
        )
        has_error = True

    recoverable_error_count = sum(
        diagnostic.code == "unresolved-cimport" for diagnostic in diagnostics
    )
    if error_count > recoverable_error_count and not has_error:
        diagnostics.append(
            ParseDiagnostic(
                code="cython-compiler-error",
                severity="error",
                message=f"Cython reported {error_count} error(s) without a located diagnostic.",
                source_path=source_path,
                line=None,
                column=None,
                raw_message=raw_text,
            )
        )
    return tuple(diagnostics)


def _context_source_files(context: Any, primary_source: Path) -> tuple[Path, ...]:
    source_files = {primary_source.resolve()}
    for pxd_nodes, _scope in context.pxds.values():
        source_path, _line = _node_location(pxd_nodes)
        if source_path is not None:
            source_files.add(source_path)
    return tuple(sorted(source_files))


def _with_source_spans(declarations: list[Declaration]) -> list[Declaration]:
    """Add the source span of each declaration, reading each file once."""
    blocks: dict[Path, SourceBlocks] = {}
    result: list[Declaration] = []
    for declaration in declarations:
        path = declaration.source_path
        if path not in blocks:
            blocks[path] = read_source_blocks(path)
            logger.debug("Reading source spans of declarations from %s", path)
        span = blocks[path].span(declaration.line)
        result.append(replace(declaration, source_span=span))
    logger.debug(
        "Source spans of %d declaration(s) from %d file(s)", len(result), len(blocks)
    )
    return result


def _count_declarations(
    declarations: list[Declaration] | tuple[Declaration, ...],
) -> tuple[tuple[str, int], ...]:
    counts = {kind: 0 for kind in DECLARATION_KINDS}
    for declaration in declarations:
        counts[declaration.kind] += 1
    return tuple(sorted(counts.items()))
