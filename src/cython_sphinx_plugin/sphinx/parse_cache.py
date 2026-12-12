"""Start each build with an empty Cython parse cache and report its use."""

from __future__ import annotations

from sphinx.application import Sphinx
from sphinx.util import logging

from cython_sphinx_plugin.services.parse_cache import (
    clear_parse_cache,
    parse_cache_stats,
)

logger = logging.getLogger(__name__)

# Lower runs first: clear before autosummary stub generation (priority 500) parses.
_CLEAR_PRIORITY = 100


def register_parse_cache(app: Sphinx) -> None:
    """Clear the parse cache when a build starts and report it when it ends."""
    app.connect("builder-inited", start_build, priority=_CLEAR_PRIORITY)
    app.connect("build-finished", report_parse_cache)


def start_build(app: Sphinx) -> None:
    """Drop parse results of an earlier build in the same process."""
    previous = clear_parse_cache()
    logger.debug(
        "[cython] Parse cache cleared at build start (%d entries)", previous.entries
    )


def report_parse_cache(app: Sphinx, exception: Exception | None) -> None:
    """Log how many modules this process parsed and how often it reused them."""
    stats = parse_cache_stats()
    logger.verbose(
        "Cython parse cache: %d module parse(s), %d reuse(s), "
        "%d parsed again after a source change",
        stats.parses,
        stats.reuses,
        stats.stale,
    )
