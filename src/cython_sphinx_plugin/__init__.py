"""Sphinx extension for documenting Cython declarations."""

from cython_sphinx_plugin._metadata import __version__
from cython_sphinx_plugin.sphinx.setup import setup

__all__ = ["__version__", "setup"]
