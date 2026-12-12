"""The ``cython:autosummary`` directive: a table of Cython objects with their summaries."""

from __future__ import annotations

import posixpath
import re
from typing import Any, ClassVar

from docutils import nodes
from docutils.parsers.rst import directives, states
from docutils.statemachine import StringList
from sphinx import addnodes
from sphinx.application import Sphinx
from sphinx.ext.autosummary import extract_summary, mangle_signature
from sphinx.util import logging, rst
from sphinx.util.docutils import SphinxDirective, switch_source_input
from sphinx.util.matching import Matcher
from sphinx.util.parsing import nested_parse_to_nodes
from sphinx.util.typing import OptionSpec

from cython_sphinx_plugin.services.autosummary import SummaryItem, summarize
from cython_sphinx_plugin.sphinx.config import (
    get_autosummary_settings,
    get_class_content,
    get_docstring_signature,
    get_inherit_docstrings,
    get_module_aliases,
    get_source_search_paths,
)
from cython_sphinx_plugin.sphinx.domains import CURRENT_MODULE_KEY
from cython_sphinx_plugin.sphinx.events import (
    CythonEventOptions,
    event_what,
    process_docstring,
)
from cython_sphinx_plugin.sphinx.rendering import parse_rst_into

logger = logging.getLogger(__name__)

SIGNATURE_STYLES = ("long", "short", "none")
# Sphinx's width for a row's name and signature together (``max_item_chars``).
_MAX_ITEM_CHARS = 50
_MIN_SIGNATURE_CHARS = 10
# A ``:meta <name>:`` docstring field line; autodoc removes these from the output.
_META_FIELD = re.compile(r"^\s*:meta\s+[^:\s]+\s*:")


class cython_autosummary_toc(nodes.comment):  # noqa: N801 (docutils node naming)
    """Wraps the hidden toctree of a table; builders skip it, the toctree collector not."""


def _skip_node(translator: Any, node: nodes.Node) -> None:
    raise nodes.SkipNode


def _depart_nothing(translator: Any, node: nodes.Node) -> None:
    pass


def _signatures_option(argument: str | None) -> str:
    return directives.choice(argument, SIGNATURE_STYLES)


def _module_option(argument: str | None) -> str:
    module_name = (argument or "").strip()
    if not module_name or not all(part.isidentifier() for part in module_name.split(".")):
        raise ValueError("The Cython module name must be a dotted identifier.")
    return module_name


class CythonAutosummary(SphinxDirective):
    """List Cython objects in a table with their signature and summary, like
    ``autosummary``, without importing anything."""

    required_arguments = 0
    optional_arguments = 0
    final_argument_whitespace = False
    has_content = True
    option_spec: ClassVar[OptionSpec] = {
        "caption": directives.unchanged_required,
        "class": directives.class_option,
        "toctree": directives.unchanged,
        "nosignatures": directives.flag,
        "recursive": directives.flag,
        "signatures": _signatures_option,
        "template": directives.unchanged,
        "module": _module_option,
    }

    def run_for_app(self, app: Sphinx) -> list[nodes.Node]:
        names = [
            line.strip().split()[0]
            for line in self.content
            if line.strip() and re.search(r"^[~a-zA-Z_]", line.strip()[0])
        ]
        current_module = self.env.ref_context.get(CURRENT_MODULE_KEY)
        logger.debug(
            "cython:autosummary in %s: names %s (module option %s, current module %s)",
            self.env.current_document.docname,
            names,
            self.options.get("module"),
            current_module,
        )
        summary = summarize(
            names,
            get_source_search_paths(app),
            module=self.options.get("module"),
            current_module=current_module,
            class_content=get_class_content(app),
            docstring_signature=get_docstring_signature(app),
            inherit_docstrings=get_inherit_docstrings(app),
            module_aliases=get_module_aliases(app),
        )
        for path in summary.sources:
            self.env.note_dependency(str(path))
        for issue in summary.issues:
            logger.warning(
                "cython:autosummary: %s",
                issue.message,
                location=self.get_location(),
                type="cython",
                subtype="autosummary",
            )
        rows = [self._row(app, item) for item in summary.items]
        result: list[nodes.Node] = self._table(rows)
        if "toctree" in self.options:
            result.extend(self._toctree(app, summary.items))
        elif "caption" in self.options:
            logger.warning(
                "A captioned cython:autosummary requires the :toctree: option; ignored.",
                location=self.get_location(),
                type="cython",
                subtype="autosummary",
            )
        return result

    def _signature_style(self) -> str:
        style = self.options.get("signatures")
        if style is None:
            style = "none" if "nosignatures" in self.options else "long"
        return style

    def _row(self, app: Sphinx, item: SummaryItem) -> tuple[str, str | None, str, str]:
        """Return the display name, signature, summary, and qualified name of a row."""
        style = self._signature_style()
        if style == "none":
            signature = None
        elif item.parameters is None:
            signature = ""
        elif style == "short":
            signature = "()" if not item.parameters else "(…)"
        else:
            max_chars = max(_MIN_SIGNATURE_CHARS, _MAX_ITEM_CHARS - len(item.display_name))
            signature = mangle_signature(f"({item.parameters})", max_chars=max_chars)
        what = event_what(item.declaration) if item.declaration is not None else "module"
        lines = process_docstring(
            app,
            what,
            item.qualified_name,
            CythonEventOptions(),
            (item.docstring or "").splitlines(),
        )
        lines = [line for line in lines if not _META_FIELD.match(line)]
        summary = extract_summary(lines, self.state.document.settings)
        logger.debug(
            "cython:autosummary row %s (%s): signature %r, summary of %d characters",
            item.qualified_name,
            item.kind,
            signature,
            len(summary),
        )
        return item.display_name, signature, summary, item.qualified_name

    def _table(self, rows: list[tuple[str, str | None, str, str]]) -> list[nodes.Node]:
        """Build the table as Sphinx's ``get_table`` does, with ``cython:obj`` links."""
        table_spec = addnodes.tabular_col_spec()
        table_spec["spec"] = r"\X{1}{2}\X{1}{2}"
        table = nodes.table(
            "", classes=["autosummary", "longtable", *self.options.get("class", ())]
        )
        group = nodes.tgroup("", cols=2)
        table.append(group)
        for width in (10, 90):
            group.append(nodes.colspec("", colwidth=width))
        body = nodes.tbody("")
        group.append(body)
        source, line = self.state_machine.get_source_and_line()
        for name, signature, summary, real_name in rows:
            first = f":cython:obj:`{name} <{real_name}>`"
            if signature is not None:
                first += f"\\ {rst.escape(signature)}"
            row = nodes.row("")
            for text in (first, summary):
                parsed = self._parse_cell(
                    StringList([text], f"{source}:{line}:<cython:autosummary>")
                )
                paragraph = (
                    parsed[0]
                    if parsed and isinstance(parsed[0], nodes.paragraph)
                    else nodes.paragraph("")
                )
                row.append(nodes.entry("", paragraph))
            body.append(row)
        return [table_spec, table]

    def _parse_cell(self, lines: StringList) -> list[nodes.Node]:
        """Parse one cell's reStructuredText, also on a Markdown (MyST) page."""
        if isinstance(self.state, states.RSTState):
            with switch_source_input(self.state, lines):
                return nested_parse_to_nodes(self.state, lines, allow_section_headings=False)
        # MyST parses nested content as Markdown; the cells are reStructuredText.
        container = nodes.container()
        container.document = self.state.document
        parse_rst_into(lines, container, self.state.document)
        return list(container.children)

    def _toctree(self, app: Sphinx, items: tuple[SummaryItem, ...]) -> list[nodes.Node]:
        """A hidden toctree of the stub documents, relative to this document's folder."""
        dirname = posixpath.dirname(self.env.current_document.docname)
        prefix = self.options["toctree"].strip()
        excluded = Matcher(self.config.exclude_patterns)
        filename_map = get_autosummary_settings(app).filename_map
        docnames: list[str] = []
        for item in items:
            real_name = filename_map.get(item.qualified_name, item.qualified_name)
            docname = posixpath.normpath(
                posixpath.join(dirname, posixpath.join(prefix, real_name))
            )
            if docname in self.env.found_docs:
                docnames.append(docname)
                continue
            if excluded(str(self.env.doc2path(docname, False))):
                message = "cython:autosummary references excluded document %r. Ignored."
            else:
                message = (
                    "cython:autosummary: stub file not found %r. "
                    "Check your cython_autosummary_generate setting."
                )
            logger.warning(
                message,
                real_name,
                location=self.get_location(),
                type="cython",
                subtype="autosummary",
            )
        logger.debug("cython:autosummary toctree documents: %s", docnames)
        if not docnames:
            return []
        tocnode = addnodes.toctree()
        tocnode["includefiles"] = docnames
        tocnode["entries"] = [(None, docname) for docname in docnames]
        tocnode["maxdepth"] = -1
        tocnode["glob"] = None
        tocnode["caption"] = self.options.get("caption")
        return [cython_autosummary_toc("", "", tocnode)]


def register_autosummary(app: Sphinx) -> None:
    """Register ``cython:autosummary`` and its hidden toctree node with ``app``."""
    logger.debug("Registering the cython:autosummary directive")
    skip = (_skip_node, _depart_nothing)
    app.add_node(
        cython_autosummary_toc,
        html=skip,
        latex=skip,
        text=skip,
        man=skip,
        texinfo=skip,
    )

    class AppBoundCythonAutosummary(CythonAutosummary):
        def run(self) -> list[nodes.Node]:
            return self.run_for_app(app)

    app.add_directive_to_domain("cython", "autosummary", AppBoundCythonAutosummary)
