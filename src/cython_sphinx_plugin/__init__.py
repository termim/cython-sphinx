"""Sphinx extension for documenting Cython declarations."""

from ._metadata import __version__
from .sphinx.setup import setup

__all__ = ["__version__", "setup"]
