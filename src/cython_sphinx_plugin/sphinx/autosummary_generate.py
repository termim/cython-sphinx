"""Generate stub pages for the ``cython:autosummary`` tables of a project."""

from __future__ import annotations

import codecs
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jinja2 import TemplateNotFound
from jinja2.sandbox import SandboxedEnvironment
from sphinx.application import Sphinx
from sphinx.util import logging, rst
from sphinx.util.template import SphinxTemplateLoader

from cython_sphinx_plugin.cython_core.model import Declaration
from cython_sphinx_plugin.services.autosummary import (
    SummaryItem,
    class_members,
    module_members,
    package_submodules,
    summarize,
)
from cython_sphinx_plugin.sphinx.config import (
    AutosummarySettings,
    get_autosummary_settings,
    get_class_content,
    get_docstring_signature,
    get_inherit_docstrings,
    get_module_aliases,
    get_source_search_paths,
)
from cython_sphinx_plugin.sphinx.events import (
    CythonEventOptions,
    event_what,
    skip_member_decision,
)

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).parent / "templates"
_TEMPLATE_FOLDER = "cython_autosummary"
_LOG_PREFIX = "[cython-autosummary]"


@dataclass(frozen=True)
class AutosummaryEntry:
    """One name of a ``cython:autosummary`` table found in a source file.

    ``name`` is completed with the table's module as Sphinx's autosummary does;
    generation resolves ``source_name`` with the table's own lookup order.
    """

    name: str
    path: str | None
    template: str
    recursive: bool
    source_name: str = field(default="", compare=False)
    module: str | None = field(default=None, compare=False)
    current_module: str | None = field(default=None, compare=False)
    document: str | None = field(default=None, compare=False)


# --- Scanning ---------------------------------------------------------------

_NAME = r"[A-Za-z_][\w.]*"
_RST_TABLE = re.compile(r"^(\s*)\.\.\s+cython:autosummary::\s*$")
_RST_MODULE = re.compile(
    rf"^\s*\.\.\s+(?:cython:(?:current)?module|cython:automodule|autocython)::\s*({_NAME})\s*$"
)
_RST_OPTION = re.compile(r"^\s+:([\w-]+):\s*(.*?)\s*$")
_ITEM = re.compile(rf"^\s*(~?{_NAME})")
_MYST_FENCE = re.compile(r"^(\s*)(`{3,}|:{3,})\{([\w:-]+)\}\s*(.*?)\s*$")
_MYST_OPTION = re.compile(r"^:([\w-]+):\s*(.*?)\s*$")
_MYST_YAML_OPTION = re.compile(r"^([\w-]+):\s*(.*?)\s*$")
_MODULE_DIRECTIVES = frozenset(
    {"cython:module", "cython:currentmodule", "cython:automodule", "autocython"}
)


@dataclass
class _Table:
    """The options and names of one table while it is scanned."""

    options: dict[str, str] = field(default_factory=dict)
    names: list[str] = field(default_factory=list)


def find_autosummary_entries(
    lines: Sequence[str],
    *,
    filename: Path,
    markdown: bool = False,
    document: str | None = None,
) -> list[AutosummaryEntry]:
    """Find the names of the ``cython:autosummary`` tables in a source file's lines."""
    scan = _scan_myst if markdown else _scan_rst
    entries: list[AutosummaryEntry] = []
    for table, current_module in scan(lines):
        entries.extend(_entries(table, current_module, filename, document))
    logger.debug("%s %s: %d names", _LOG_PREFIX, filename, len(entries))
    return entries


def _scan_rst(lines: Sequence[str]) -> Iterable[tuple[_Table, str | None]]:
    current_module: str | None = None
    table: _Table | None = None
    base_indent = ""
    for line in lines:
        if table is not None:
            if not line.strip():
                continue
            if line.startswith(base_indent + " "):
                option = _RST_OPTION.match(line)
                if option and not table.names:
                    table.options[option.group(1)] = option.group(2)
                    continue
                item = _ITEM.match(line)
                if item:
                    table.names.append(item.group(1))
                continue
            yield table, current_module
            table = None
        match = _RST_TABLE.match(line)
        if match:
            table = _Table()
            base_indent = match.group(1)
            continue
        match = _RST_MODULE.match(line)
        if match:
            current_module = _module_name(match.group(1))
    if table is not None:
        yield table, current_module


def _scan_myst(lines: Sequence[str]) -> Iterable[tuple[_Table, str | None]]:
    current_module: str | None = None
    index = 0
    while index < len(lines):
        match = _MYST_FENCE.match(lines[index])
        index += 1
        if not match:
            continue
        fence, directive, argument = match.group(2), match.group(3), match.group(4)
        body: list[str] = []
        while index < len(lines) and not _closes(lines[index], fence):
            body.append(lines[index])
            index += 1
        index += 1
        if directive in _MODULE_DIRECTIVES and argument:
            current_module = _module_name(argument)
        elif directive == "cython:autosummary":
            yield _myst_table(body), current_module


def _closes(line: str, fence: str) -> bool:
    stripped = line.strip()
    return len(stripped) >= len(fence) and set(stripped) == {fence[0]}


def _myst_table(body: list[str]) -> _Table:
    table = _Table()
    lines = list(body)
    if lines and lines[0].strip() == "---":
        end = next((i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), None)
        if end is not None:
            for line in lines[1:end]:
                option = _MYST_YAML_OPTION.match(line.strip())
                if option:
                    table.options[option.group(1)] = option.group(2)
            lines = lines[end + 1 :]
    else:
        while lines and (option := _MYST_OPTION.match(lines[0].strip())):
            table.options[option.group(1)] = option.group(2)
            lines.pop(0)
    for line in lines:
        item = _ITEM.match(line)
        if item:
            table.names.append(item.group(1))
    return table


def _module_name(argument: str) -> str | None:
    """The current module a module directive sets; ``None`` clears it."""
    name = argument.strip()
    return None if name == "None" else name


def _entries(
    table: _Table, current_module: str | None, filename: Path, document: str | None
) -> list[AutosummaryEntry]:
    toctree = table.options.get("toctree")
    path = str(filename.parent / toctree) if toctree is not None else None
    template = table.options.get("template", "").strip()
    recursive = "recursive" in table.options
    module = table.options.get("module", "").strip() or None
    prefix = module or current_module
    entries = []
    for raw in table.names:
        bare = raw.removeprefix("~")
        name = bare
        if prefix and not bare.startswith(prefix + "."):
            name = f"{prefix}.{bare}"
        entries.append(
            AutosummaryEntry(
                name,
                path,
                template,
                recursive,
                source_name=bare,
                module=module,
                current_module=current_module,
                document=document,
            )
        )
    return entries


# --- Generation -------------------------------------------------------------


def register_autosummary_generate(app: Sphinx) -> None:
    """Generate stub pages before the sources are read."""
    app.connect("builder-inited", generate_stubs)


def generate_stubs(app: Sphinx) -> None:
    """Write the stub pages of every ``cython:autosummary`` table with ``:toctree:``."""
    settings = get_autosummary_settings(app)
    documents = _documents(app, settings)
    if not documents:
        logger.debug("%s nothing to scan", _LOG_PREFIX)
        return
    suffix = _rst_suffix(app)
    if suffix is None:
        logger.warning(
            "%s cython:autosummary generates .rst files, but your source_suffix "
            "does not contain .rst. Skipped.",
            _LOG_PREFIX,
            type="cython",
            subtype="autosummary",
        )
        return
    logger.info(
        "%s generating stub pages for: %s",
        _LOG_PREFIX,
        ", ".join(sorted(documents)),
    )
    generator = _Generator(app, settings, suffix)
    generator.generate([app.srcdir / path for path in documents.values()])


def _documents(app: Sphinx, settings: AutosummarySettings) -> dict[str, Path]:
    """Map the docnames to scan to their source paths relative to the source dir."""
    env = app.env
    if settings.generate is False:
        return {}
    if settings.generate is True:
        return {
            docname: Path(env.doc2path(docname, base=False))
            for docname in sorted(env.found_docs)
            if env.doc2path(docname).is_file()
        }
    suffixes = tuple(app.config.source_suffix)
    documents: dict[str, Path] = {}
    for entry in settings.generate:
        filename = entry if str(entry).endswith(suffixes) else f"{entry}{suffixes[0]}"
        if not (app.srcdir / filename).is_file():
            logger.warning(
                "%s cython_autosummary_generate: file not found: %s",
                _LOG_PREFIX,
                filename,
                type="cython",
                subtype="autosummary",
            )
            continue
        documents[env.path2doc(str(app.srcdir / filename)) or str(entry)] = Path(filename)
    return documents


def _rst_suffix(app: Sphinx) -> str | None:
    """The first source suffix parsed as reStructuredText."""
    parsers = app.registry.get_source_parsers()
    for suffix, filetype in app.config.source_suffix.items():
        parser = parsers.get(filetype)
        supported = parser.supported if parser is not None else (filetype,)
        if "restructuredtext" in supported:
            return suffix
    return None


class _Generator:
    """Write stub pages, then those of the tables in newly written pages."""

    def __init__(self, app: Sphinx, settings: AutosummarySettings, suffix: str) -> None:
        self.app = app
        self.settings = settings
        self.suffix = suffix
        self.search_paths = get_source_search_paths(app)
        self.module_aliases = get_module_aliases(app)
        # Stub path → source module of the item written there in this run: several
        # source modules may share one public name, and only the first gets the stub.
        self._written: dict[Path, str] = {}
        self.templates = _templates(app)
        self.markdown_suffixes = tuple(
            suffix
            for suffix, filetype in app.config.source_suffix.items()
            if filetype == "markdown"
        )

    def generate(self, files: list[Path]) -> None:
        while files:
            entries = sorted(set(self._scan(files)), key=repr)
            files = [path for entry in entries if (path := self._write(entry)) is not None]
            if files:
                logger.debug("%s descending into %d new pages", _LOG_PREFIX, len(files))

    def _scan(self, files: list[Path]) -> list[AutosummaryEntry]:
        entries: list[AutosummaryEntry] = []
        for path in files:
            text = path.read_text(encoding=self.app.config.source_encoding, errors="ignore")
            entries.extend(
                find_autosummary_entries(
                    text.splitlines(),
                    filename=path,
                    markdown=path.name.endswith(self.markdown_suffixes),
                    document=self.app.env.path2doc(str(path)),
                )
            )
        return entries

    def _write(self, entry: AutosummaryEntry) -> Path | None:
        """Write one stub page; return it when it is new or changed."""
        if entry.path is None:
            return None
        item = self._resolve(entry)
        if item is None:
            return None
        filename_map: dict[str, str] = self.settings.filename_map
        directory = Path(entry.path)
        stub = directory / (
            filename_map.get(item.qualified_name, item.qualified_name) + self.suffix
        )
        if not self._claim(stub, item, entry):
            return None
        content = self._render(entry, item)
        directory.mkdir(parents=True, exist_ok=True)
        encoding = self.app.config.source_encoding
        # ``utf-8-sig`` (Sphinx's default) reads files with or without a BOM; write none.
        write_encoding = "utf-8" if codecs.lookup(encoding).name == "utf-8-sig" else encoding
        if stub.is_file():
            if stub.read_text(encoding=encoding) == content:
                logger.debug("%s unchanged: %s", _LOG_PREFIX, stub)
                return None
            if not self.settings.generate_overwrite:
                logger.debug("%s kept (overwrite is off): %s", _LOG_PREFIX, stub)
                return None
        stub.write_text(content, encoding=write_encoding)
        logger.debug("%s wrote %s", _LOG_PREFIX, stub)
        return stub

    def _claim(self, stub: Path, item: SummaryItem, entry: AutosummaryEntry) -> bool:
        """Reserve ``stub`` for ``item``; False when another source module has it."""
        first = self._written.setdefault(stub, item.source_module_name)
        if first == item.source_module_name:
            return True
        logger.warning(
            "%s %s and %s are both documented as %s; the stub page %s is written for "
            "%s only.",
            _LOG_PREFIX,
            first,
            item.source_module_name,
            item.qualified_name,
            stub,
            first,
            location=entry.document,
            type="cython",
            subtype="autosummary",
        )
        return False

    def _resolve(self, entry: AutosummaryEntry) -> SummaryItem | None:
        """Resolve a name as its table does: module option, current module, absolute."""
        summary = summarize(
            [entry.source_name or entry.name],
            self.search_paths,
            module=entry.module,
            current_module=entry.current_module,
            class_content=get_class_content(self.app),
            docstring_signature=get_docstring_signature(self.app),
            inherit_docstrings=get_inherit_docstrings(self.app),
            module_aliases=self.module_aliases,
        )
        for issue in summary.issues:
            logger.warning(
                "%s %s",
                _LOG_PREFIX,
                issue.message,
                location=entry.document,
                type="cython",
                subtype="autosummary",
            )
        return summary.items[0] if summary.items else None

    def _render(self, entry: AutosummaryEntry, item: SummaryItem) -> str:
        context: dict[str, Any] = {**self.settings.context, **self._context(entry, item)}
        objtype = item.directive_kind
        for template in (entry.template, f"{_TEMPLATE_FOLDER}/{objtype}.rst"):
            if not template:
                continue
            try:
                return self.templates.get_template(template).render(context)
            except TemplateNotFound:
                logger.debug("%s template not found: %s", _LOG_PREFIX, template)
        return self.templates.get_template(f"{_TEMPLATE_FOLDER}/base.rst").render(context)

    def _context(self, entry: AutosummaryEntry, item: SummaryItem) -> dict[str, Any]:
        fullname = item.qualified_name
        module = item.module_name
        objname = fullname if item.directive_kind == "module" else fullname[len(module) + 1 :]
        context: dict[str, Any] = {
            "fullname": fullname,
            "module": module,
            "objname": objname,
            "name": fullname.rsplit(".", maxsplit=1)[-1],
            "objtype": item.directive_kind,
            # The module whose sources are parsed: ``module`` unless it has an alias.
            "source_module": item.source_module_name or module,
        }
        if item.directive_kind == "module":
            context.update(
                self._module_context(item.source_module_name or fullname, entry.recursive)
            )
        elif item.directive_kind in ("class", "exception"):
            context.update(self._class_context(fullname))
        return context

    def _module_context(self, name: str, recursive: bool) -> dict[str, Any]:
        members = module_members(
            name,
            self.search_paths,
            ignore_module_all=self.settings.ignore_module_all,
            imported_members=self.settings.imported_members,
            skip=self._skip,
            inherit_docstrings=get_inherit_docstrings(self.app),
        )
        self._log_issues(members.issues)
        context: dict[str, Any] = {
            "members": [member for member, _ in members.kinds],
            "functions": list(members.functions),
            "all_functions": list(members.all_functions),
            "classes": list(members.classes),
            "all_classes": list(members.all_classes),
            "exceptions": list(members.exceptions),
            "all_exceptions": list(members.all_exceptions),
            "attributes": list(members.attributes),
            "all_attributes": list(members.all_attributes),
            "types": list(members.types),
            "all_types": list(members.all_types),
            "modules": [],
            "all_modules": [],
        }
        if recursive:
            submodules = package_submodules(name, self.search_paths)
            for issue in submodules.issues:
                logger.debug("%s %s", _LOG_PREFIX, issue.message)
            context["modules"] = [f"{name}.{module}" for module in submodules.modules]
            context["all_modules"] = [f"{name}.{module}" for module in submodules.all_modules]
        logger.debug("%s members of module %s: %r", _LOG_PREFIX, name, context)
        return context

    def _class_context(self, name: str) -> dict[str, Any]:
        members = class_members(
            name,
            self.search_paths,
            skip=self._skip,
            inherit_docstrings=get_inherit_docstrings(self.app),
            module_aliases=self.module_aliases,
        )
        self._log_issues(members.issues)
        context: dict[str, Any] = {
            "members": [member for member, _ in members.kinds],
            "methods": list(members.methods),
            "all_methods": list(members.all_methods),
            "attributes": list(members.attributes),
            "all_attributes": list(members.all_attributes),
            "inherited_members": list(members.inherited_members),
        }
        logger.debug("%s members of class %s: %r", _LOG_PREFIX, name, context)
        return context

    def _skip(self, declaration: Declaration, default_skip: bool) -> bool | None:
        # As Sphinx's autosummary, ``what`` is the member's own type, not its parent's.
        return skip_member_decision(
            self.app, event_what(declaration), declaration, default_skip, CythonEventOptions()
        )

    def _log_issues(self, issues: Iterable[Any]) -> None:
        for issue in issues:
            logger.debug("%s %s", _LOG_PREFIX, issue.message)


def _templates(app: Sphinx) -> SandboxedEnvironment:
    """A template environment: ``templates_path`` (against confdir), then the package."""
    loader = SphinxTemplateLoader(app.confdir, app.config.templates_path, [TEMPLATES_DIR])
    environment = SandboxedEnvironment(loader=loader, extensions=["jinja2.ext.i18n"])
    environment.filters["escape"] = rst.escape
    environment.filters["e"] = rst.escape
    environment.filters["underline"] = _underline
    translator = getattr(app, "translator", None)
    if translator is not None:
        environment.install_gettext_translations(translator)  # type: ignore[attr-defined]
    else:
        environment.install_null_translations()  # type: ignore[attr-defined]
    return environment


def _underline(title: str, line: str = "=") -> str:
    if "\n" in title:
        raise ValueError("Can only underline single lines")
    return title + "\n" + line * len(title)

