"""Parse cache controls for the Sphinx layer, which may not import the core."""

from __future__ import annotations

from cython_sphinx_plugin.cython_core import (
    ParseCacheStats,
    clear_parse_cache,
    parse_cache_stats,
)

__all__ = ["ParseCacheStats", "clear_parse_cache", "parse_cache_stats"]
