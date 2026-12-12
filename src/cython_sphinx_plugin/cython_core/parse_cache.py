"""Reuse module parse results until their files change or the cache is cleared."""

from __future__ import annotations

import logging
from collections.abc import Callable, Hashable, Iterable
from pathlib import Path

from cython_sphinx_plugin.cython_core.model import ModuleParseResult, ParseCacheStats

logger = logging.getLogger(__name__)

# (resolved path, st_mtime_ns, st_size); both None when the file does not exist.
_FileStamp = tuple[Path, int | None, int | None]


class _ParseCache:
    """Parse results keyed by module sources, with the stamps of the files read."""

    def __init__(self) -> None:
        self.entries: dict[
            Hashable, tuple[tuple[_FileStamp, ...], ModuleParseResult]
        ] = {}
        self.parses = 0
        self.reuses = 0
        self.stale = 0


_CACHE = _ParseCache()


def cached_parse(
    key: Hashable,
    source_paths: Iterable[Path],
    parse: Callable[[], ModuleParseResult],
) -> ModuleParseResult:
    """Return the cached result for ``key`` while every file it read is unchanged.

    ``source_paths`` are the files the parse was asked for, present or not; the
    result's ``source_files`` (including cimported ``.pxd`` files) are checked too.
    """
    entry = _CACHE.entries.get(key)
    if entry is not None:
        stamps, result = entry
        current = _stamps(path for path, _, _ in stamps)
        if current == stamps:
            _CACHE.reuses += 1
            logger.debug("Reusing the parse of %s", result.module_name)
            return result
        _CACHE.stale += 1
        logger.debug(
            "Parsing %s again; changed since the last parse: %s",
            result.module_name,
            [str(old[0]) for old, new in zip(stamps, current) if old != new],
        )
    result = parse()
    _CACHE.parses += 1
    stamps = _stamps((*source_paths, *result.source_files))
    _CACHE.entries[key] = (stamps, result)
    logger.debug(
        "Parsed %s; reused until one of %d file(s) changes",
        result.module_name,
        len(stamps),
    )
    return result


def parse_cache_stats() -> ParseCacheStats:
    """Return the parse and reuse counts since the cache was last cleared."""
    return ParseCacheStats(
        parses=_CACHE.parses,
        reuses=_CACHE.reuses,
        stale=_CACHE.stale,
        entries=len(_CACHE.entries),
    )


def clear_parse_cache() -> ParseCacheStats:
    """Drop every cached result and reset the counts; return the counts before."""
    previous = parse_cache_stats()
    _CACHE.entries.clear()
    _CACHE.parses = _CACHE.reuses = _CACHE.stale = 0
    logger.debug("Cleared the parse cache: %s", previous)
    return previous


def _stamps(paths: Iterable[Path]) -> tuple[_FileStamp, ...]:
    """Stamp each distinct resolved path, in sorted order."""
    stamps: list[_FileStamp] = []
    for path in sorted({path.resolve() for path in paths}):
        try:
            status = path.stat()
        except OSError:
            stamps.append((path, None, None))
        else:
            stamps.append((path, status.st_mtime_ns, status.st_size))
    return tuple(stamps)
