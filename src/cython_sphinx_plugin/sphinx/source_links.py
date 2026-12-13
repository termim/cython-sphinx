"""[source] links from Cython objects to their highlighted source."""

from __future__ import annotations

import html
from collections import defaultdict
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from docutils import nodes
from sphinx.application import Sphinx
from sphinx.builders import Builder
from sphinx.highlighting import PygmentsBridge
from sphinx.locale import _
from sphinx.util import logging
from sphinx.util.nodes import make_refnode

from cython_sphinx_plugin.sphinx.config import get_source_link_settings

if TYPE_CHECKING:
    from cython_sphinx_plugin.sphinx.domains import CythonSource

logger = logging.getLogger(__name__)

OUTPUT_DIRNAME = "_cython_modules"


class cython_source_anchor(nodes.Element):
    """Placeholder for a [source] link; resolved or removed per builder.

    ``reftarget`` is the source page name and ``refid`` the block id on it.
    """


def source_relative_name(path: Path, source_roots: Sequence[Path]) -> str | None:
    """Return the path under the first source root that contains it, in POSIX form."""
    resolved = path.resolve()
    for root in source_roots:
        try:
            relative = resolved.relative_to(root.resolve())
        except ValueError:
            continue
        return relative.as_posix()
    return None


def source_page_name(path: Path, source_roots: Sequence[Path]) -> str:
    """Return ``_cython_modules/<path relative to its root>``, with POSIX separators.

    A file outside every source root (an include directory) goes to ``_other/``.
    """
    relative = source_relative_name(path, source_roots)
    if relative is not None:
        return f"{OUTPUT_DIRNAME}/{relative}"
    logger.debug("%s is outside the Cython source roots; using its file name", path)
    return f"{OUTPUT_DIRNAME}/_other/{path.name}"


def is_supported_builder(builder: Builder, enable_epub: bool) -> bool:
    """HTML builders except ``singlehtml``; epub only when ``enable_epub``."""
    return (
        builder.format == "html"
        and builder.name != "singlehtml"
        and (not builder.name.startswith("epub") or enable_epub)
    )


def resolve_source_anchors(app: Sphinx, doctree: nodes.document, docname: str) -> None:
    """Turn source anchors into ``[source]`` links, or remove them for other builders.

    Anchors exist only when links were on while reading, so there is no enabled check.
    """
    anchors = list(doctree.findall(cython_source_anchor))
    if not anchors:
        return
    settings = get_source_link_settings(app)
    if not is_supported_builder(app.builder, settings.enable_epub):
        for anchor in anchors:
            anchor.parent.remove(anchor)
        logger.debug(
            "Removed %d Cython source anchor(s) from %s for the %s builder",
            len(anchors),
            docname,
            app.builder.name,
        )
        return
    for anchor in anchors:
        label = nodes.inline("", _("[source]"), classes=["viewcode-link"])
        anchor.replace_self(
            make_refnode(app.builder, docname, anchor["reftarget"], anchor["refid"], label)
        )
    logger.debug("Resolved %d Cython source link(s) in %s", len(anchors), docname)


def wrap_blocks(lines: list[str], blocks: Sequence[tuple[int, int, str, str]]) -> list[str]:
    """Wrap source lines in ``viewcode-block`` divs with a ``[docs]`` back-link.

    ``lines`` is highlighted HTML whose first and last items are the ``<pre>`` opening
    and closing, so source line N is ``lines[N]``. Each block is ``(start, end, element
    id, back-link href)``. Blocks may nest; for one start line the outer block opens
    first because the inner block's tag is prepended before it.
    """
    wrapped = list(lines)
    last = len(wrapped) - 2
    for start, end, name, href in sorted(blocks, key=lambda block: block[:2]):
        if not 1 <= start <= last:
            logger.debug("Skipping source block %s at lines %d-%d", name, start, end)
            continue
        wrapped[start] = (
            f'<div class="viewcode-block" id="{html.escape(name)}">\n'
            f'<a class="viewcode-back" href="{html.escape(href)}">{_("[docs]")}</a>\n'
            + wrapped[start]
        )
        wrapped[min(end, last)] += "</div>\n"
    return wrapped


def _highlight(highlighter: PygmentsBridge, code: str, line_numbers: bool) -> str:
    """Highlight Cython code; ``force`` skips unreadable tokens instead of warning."""
    return highlighter.highlight_block(
        code, "cython", force=True, linenos="inline" if line_numbers else False
    )


def collect_source_pages(app: Sphinx) -> Iterator[tuple[str, dict[str, Any], str]]:
    """Yield one highlighted page per source file with documented objects, and an index."""
    settings = get_source_link_settings(app)
    if not (settings.enabled and is_supported_builder(app.builder, settings.enable_epub)):
        return
    by_page: dict[str, list[CythonSource]] = defaultdict(list)
    for record in app.env.get_domain("cython").sources.values():
        by_page[record.page].append(record)
    written: list[str] = []
    for page in sorted(by_page):
        context = _source_page(app, page, settings.line_numbers, by_page[page])
        if context is not None:
            written.append(page)
            yield page, context, "page.html"
    if written:
        yield _index_page(app, written)


def _source_page(
    app: Sphinx, page: str, line_numbers: bool, records: list[CythonSource]
) -> dict[str, Any] | None:
    path = records[0].path
    try:
        code = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        logger.warning(
            "Cannot read %s for its Cython source page: %s",
            path,
            error,
            type="cython",
            subtype="source",
        )
        return None
    highlighted = _highlight(app.builder.highlighter, code, line_numbers)
    owners: dict[str, CythonSource] = {}
    for record in sorted(records, key=lambda record: record.docname):
        owners.setdefault(record.qualified_name, record)
    uri = app.builder.get_relative_uri
    blocks = [
        (*owner.lines, name, f"{uri(page, owner.docname)}#{owner.anchor}")
        for name, owner in owners.items()
    ]
    relative = page.removeprefix(OUTPUT_DIRNAME + "/")
    heading = "<h1>" + _("Source code for %s") % html.escape(relative) + "</h1>\n"
    logger.debug("Cython source page %s with %d block(s)", page, len(blocks))
    return {
        "parents": [
            {"link": uri(page, OUTPUT_DIRNAME + "/index"), "title": _("Cython source code")}
        ],
        "title": relative,
        "body": heading + _wrap_highlighted(highlighted, blocks, page),
    }


def _wrap_highlighted(
    highlighted: str, blocks: Sequence[tuple[int, int, str, str]], page: str
) -> str:
    """Split the highlighted ``<pre>`` into one item per source line, as viewcode does.

    Pygments output without ``<pre>`` on its first line is kept as it is, without
    blocks, rather than breaking the build.
    """
    lines = highlighted.splitlines()
    if not lines or "<pre>" not in lines[0]:
        logger.debug("Highlighted %s has no <pre> on its first line; no blocks", page)
        return highlighted
    before, after = lines[0].split("<pre>", 1)
    lines[0:1] = [before + "<pre>", after]
    return "\n".join(wrap_blocks(lines, blocks))


def _index_page(app: Sphinx, pages: list[str]) -> tuple[str, dict[str, Any], str]:
    index = OUTPUT_DIRNAME + "/index"
    items = [
        f'<li><a href="{app.builder.get_relative_uri(index, page)}">'
        f"{html.escape(page.removeprefix(OUTPUT_DIRNAME + '/'))}</a></li>"
        for page in pages
    ]
    body = (
        "<h1>" + _("All Cython sources with documented objects") + "</h1>\n"
        "<ul>" + "\n".join(items) + "</ul>"
    )
    logger.debug("Cython source index with %d page(s)", len(pages))
    return index, {"title": _("Overview: Cython source code"), "body": body}, "page.html"


def register_source_links(app: Sphinx) -> None:
    """Connect the source link handlers."""
    app.connect("doctree-resolved", resolve_source_anchors)
    app.connect("html-collect-pages", collect_source_pages)
    logger.debug("Registered Cython source links")
