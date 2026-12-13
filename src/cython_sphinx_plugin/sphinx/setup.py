"""Sphinx extension registration."""

from __future__ import annotations

from sphinx.application import Sphinx
from sphinx.util import logging

from cython_sphinx_plugin._metadata import __version__
from cython_sphinx_plugin.sphinx.autosummary import register_autosummary
from cython_sphinx_plugin.sphinx.autosummary_generate import register_autosummary_generate
from cython_sphinx_plugin.sphinx.config import register_config
from cython_sphinx_plugin.sphinx.directives import register_directives
from cython_sphinx_plugin.sphinx.domains import register_domain
from cython_sphinx_plugin.sphinx.events import register_events
from cython_sphinx_plugin.sphinx.linkcode import register_linkcode
from cython_sphinx_plugin.sphinx.parse_cache import register_parse_cache
from cython_sphinx_plugin.sphinx.python_domain import register_python_domain_bridge
from cython_sphinx_plugin.sphinx.source_links import register_source_links
from cython_sphinx_plugin.sphinx.typehints import register_typehints

logger = logging.getLogger(__name__)


def setup(app: Sphinx) -> dict[str, object]:
    """Register the Cython documentation extension."""
    logger.debug("Registering the Cython Sphinx extension")
    register_config(app)
    register_parse_cache(app)
    register_events(app)
    register_domain(app)
    register_python_domain_bridge(app)
    register_source_links(app)
    register_linkcode(app)
    register_typehints(app)
    register_directives(app)
    register_autosummary(app)
    register_autosummary_generate(app)
    metadata: dict[str, object] = {
        "version": __version__,
        "parallel_read_safe": True,
    }
    logger.debug("Registered the Cython Sphinx extension: %s", metadata)
    return metadata
