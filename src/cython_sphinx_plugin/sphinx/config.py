"""Sphinx configuration for Cython source discovery."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from sphinx.application import Sphinx
from sphinx.util import logging

from cython_sphinx_plugin.services.source_resolver import (
    ModuleResolution,
    SourceSearchPaths,
    resolve_search_paths,
)

logger = logging.getLogger(__name__)

SignatureStyle = Literal["qualified", "short"]
SIGNATURE_STYLES: tuple[SignatureStyle, ...] = ("qualified", "short")


def register_config(app: Sphinx) -> None:
    """Register source-discovery and signature-display settings."""
    app.add_config_value(
        "cython_source_roots",
        (),
        "env",
        types=(list, tuple),
        description="Directories searched for Cython module sources.",
    )
    app.add_config_value(
        "cython_include_dirs",
        (),
        "env",
        types=(list, tuple),
        description="Directories used to resolve Cython cimports.",
    )
    app.add_config_value(
        "cython_signature_style",
        "qualified",
        "env",
        types=(str,),
        description="Display qualified or shortened Cython declaration names.",
    )
    app.add_config_value(
        "cython_autodoc_events",
        True,
        "env",
        types=(bool,),
        description="Also emit autodoc-process-docstring and autodoc-skip-member.",
    )


def get_source_search_paths(app: Sphinx) -> SourceSearchPaths:
    """Resolve configured paths relative to Sphinx's configuration directory."""
    project_root = Path(app.confdir or app.srcdir)
    paths = resolve_search_paths(
        app.config.cython_source_roots,
        app.config.cython_include_dirs,
        project_root=project_root,
        default_source_dir=Path(app.srcdir),
    )

    logger.debug("Resolved Cython source roots: %s", paths.source_roots)
    logger.debug("Resolved Cython include directories: %s", paths.include_dirs)
    for issue in paths.issues:
        location = f"{Path(app.confdir) / 'conf.py'}:" if app.confdir else None
        logger.error(issue.message, location=location)
    return paths


def log_module_resolution(
    module_name: str,
    search_paths: SourceSearchPaths,
    result: ModuleResolution,
    *,
    location: str | tuple[str | None, int | None] | None = None,
) -> None:
    """Log resolver output at the Sphinx boundary, with directive location."""
    logger.debug(
        "Resolving Cython module %s with include directories %s",
        module_name,
        search_paths.include_dirs,
    )
    if result.sources is not None:
        logger.debug(
            "Selected Cython sources for %s: .pxd=%s, .pyx=%s",
            module_name,
            result.sources.pxd_path,
            result.sources.pyx_path,
        )

    for issue in result.issues:
        if issue.severity == "error":
            logger.error(issue.message, location=location)
        else:
            logger.warning(issue.message, location=location)
