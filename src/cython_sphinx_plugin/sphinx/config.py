"""Sphinx configuration for Cython source discovery."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from sphinx.application import Sphinx
from sphinx.config import Config
from sphinx.util import logging

from cython_sphinx_plugin.services.cython_documentation_service import MemberOrder
from cython_sphinx_plugin.services.option_defaults import (
    DefaultOptions,
    resolve_default_options,
)
from cython_sphinx_plugin.services.source_resolver import (
    ModuleResolution,
    SourceSearchPaths,
    resolve_search_paths,
)

logger = logging.getLogger(__name__)

SignatureStyle = Literal["qualified", "short"]
SIGNATURE_STYLES: tuple[SignatureStyle, ...] = ("qualified", "short")
MEMBER_ORDERS: tuple[MemberOrder, ...] = ("alphabetical", "bysource", "groupwise")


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
    app.add_config_value(
        "cython_default_options",
        {},
        "env",
        types=(dict,),
        description="Default directive options for autocython and cython:auto*.",
    )
    app.add_config_value(
        "cython_inherit_autodoc_defaults",
        True,
        "env",
        types=(bool,),
        description="Start from autodoc_default_options and autodoc_member_order.",
    )
    app.connect("config-inited", _validate_default_options)


def _validate_default_options(app: Sphinx, config: Config) -> None:
    """Report invalid ``cython_default_options`` once, at ``conf.py``."""
    defaults = get_default_options(app)
    location = _config_location(app, "cython_default_options")
    for issue in defaults.issues:
        logger.warning(issue.message, location=location, type="cython", subtype="config")
    logger.debug("Effective Cython default options: %r", defaults.as_dict())


def _config_location(app: Sphinx, name: str) -> str | None:
    """Return ``conf.py:<line>`` of the assignment to ``name``, else line 1.

    The location must contain a line: before the environment exists, Sphinx
    treats a location without ``:`` as a document name.
    """
    if not app.confdir:
        return None
    conf_py = Path(app.confdir) / "conf.py"
    line = 1
    try:
        for number, text in enumerate(conf_py.read_text(encoding="utf-8").splitlines(), 1):
            if text.lstrip().startswith(name):
                line = number
                break
    except (OSError, UnicodeError) as error:
        logger.debug("Cannot read %s to locate %s: %s", conf_py, name, error)
    return f"{conf_py}:{line}"


def get_default_options(app: Sphinx) -> DefaultOptions:
    """Resolve ``autodoc_default_options`` and ``cython_default_options``."""
    return resolve_default_options(
        _optional_config(app, "autodoc_default_options"),
        app.config.cython_default_options,
        inherit=bool(app.config.cython_inherit_autodoc_defaults),
    )


def get_default_member_order(app: Sphinx) -> MemberOrder:
    """Return ``autodoc_member_order`` when inherited and valid, else alphabetical."""
    if app.config.cython_inherit_autodoc_defaults:
        order = _optional_config(app, "autodoc_member_order")
        if order in MEMBER_ORDERS:
            logger.debug("Cython member order fallback from autodoc_member_order: %s", order)
            return order  # type: ignore[return-value]
        if order is not None:
            logger.debug("Ignoring unsupported autodoc_member_order %r", order)
    return "alphabetical"


def _optional_config(app: Sphinx, name: str) -> object:
    """Return a config value another extension may not have registered."""
    try:
        return getattr(app.config, name)
    except AttributeError:
        logger.debug("Config value %s is not registered", name)
        return None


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
