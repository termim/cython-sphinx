"""sphinx.ext.linkcode for Cython objects: the keys of its info.

``linkcode_resolve`` cannot import compiled Cython modules to find their source, so
each Cython signature carries its module, name and source location for it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sphinx.util import logging

if TYPE_CHECKING:
    from sphinx.application import Sphinx

logger = logging.getLogger(__name__)

# The ``desc_signature`` attributes ``linkcode_resolve`` receives for the ``cython``
# domain; a missing one reaches it as ``''``.
LINKCODE_KEYS: tuple[str, ...] = (
    "module",
    "fullname",
    "source_file",
    "source_path",
    "lineno",
    "end_lineno",
)


def is_linkcode_enabled(app: Sphinx) -> bool:
    """Whether ``sphinx.ext.linkcode`` is loaded."""
    return "sphinx.ext.linkcode" in app.extensions


def register_linkcode(app: Sphinx) -> None:
    """Tell ``sphinx.ext.linkcode`` which signature attributes Cython objects carry.

    A registration a project made earlier is kept. Registering is harmless when
    linkcode is not loaded.
    """
    from sphinx.ext.linkcode import add_linkcode_domain

    add_linkcode_domain("cython", list(LINKCODE_KEYS))
    logger.debug("Registered linkcode keys for the cython domain: %s", LINKCODE_KEYS)
