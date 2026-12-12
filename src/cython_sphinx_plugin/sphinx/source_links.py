"""[source] links from Cython objects to their highlighted source."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from docutils import nodes
from sphinx.application import Sphinx
from sphinx.builders import Builder
from sphinx.locale import _
from sphinx.util import logging
from sphinx.util.nodes import make_refnode

from cython_sphinx_plugin.sphinx.config import get_source_link_settings

logger = logging.getLogger(__name__)

OUTPUT_DIRNAME = "_cython_modules"


class cython_source_anchor(nodes.Element):
    """Placeholder for a [source] link; resolved or removed per builder.

    ``reftarget`` is the source page name and ``refid`` the block id on it.
    """


def source_page_name(path: Path, source_roots: Sequence[Path]) -> str:
    """Return ``_cython_modules/<path relative to its root>``, with POSIX separators.

    A file outside every source root (an include directory) goes to ``_other/``.
    """
    resolved = path.resolve()
    for root in source_roots:
        try:
            relative = resolved.relative_to(root.resolve())
        except ValueError:
            continue
        return f"{OUTPUT_DIRNAME}/{relative.as_posix()}"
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


def register_source_links(app: Sphinx) -> None:
    """Connect the source link handlers."""
    app.connect("doctree-resolved", resolve_source_anchors)
    logger.debug("Registered Cython source links")
