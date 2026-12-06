"""Package metadata: the installed distribution version."""

from __future__ import annotations

import logging
from importlib.metadata import PackageNotFoundError, version

logger = logging.getLogger(__name__)

DISTRIBUTION = "cython-sphinx-plugin"
UNKNOWN_VERSION = "0+unknown"


def resolve_version(distribution: str = DISTRIBUTION) -> str:
    """Return the installed version of ``distribution``, or ``0+unknown``."""
    try:
        resolved = version(distribution)
    except PackageNotFoundError:
        logger.debug(
            "%s is not installed; using version %s", distribution, UNKNOWN_VERSION
        )
        return UNKNOWN_VERSION
    logger.debug("Resolved %s version %s", distribution, resolved)
    return resolved


__version__ = resolve_version()
