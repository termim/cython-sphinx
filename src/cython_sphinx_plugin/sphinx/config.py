"""Sphinx configuration for Cython source discovery."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from sphinx.application import Sphinx
from sphinx.config import Config
from sphinx.util import logging

from cython_sphinx_plugin.services.class_content import CLASS_CONTENTS, ClassContent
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
ClassSignature = Literal["mixed", "separated"]
CLASS_SIGNATURES: tuple[ClassSignature, ...] = ("mixed", "separated")
TypeHintsMode = Literal["signature", "description", "none", "both"]
TYPEHINTS: tuple[TypeHintsMode, ...] = ("signature", "description", "none", "both")
TypeHintsTarget = Literal["all", "documented", "documented_params"]
TYPEHINTS_TARGETS: tuple[TypeHintsTarget, ...] = ("all", "documented", "documented_params")

# cython_<name>: (autodoc_<name>, accepted values, autodoc's default, description).
_AUTODOC_SETTINGS: dict[str, tuple[str, tuple[object, ...], object, str]] = {
    "cython_class_signature": (
        "autodoc_class_signature",
        CLASS_SIGNATURES,
        "mixed",
        "Show constructor parameters after the class name ('mixed') or as a member.",
    ),
    "cython_class_content": (
        "autoclass_content",
        CLASS_CONTENTS,
        "class",
        "Class docstring from the class, __init__, or both.",
    ),
    "cython_inherit_docstrings": (
        "autodoc_inherit_docstrings",
        (True, False),
        True,
        "Take blank docstrings from the same member of the resolved base classes.",
    ),
    "cython_docstring_signature": (
        "autodoc_docstring_signature",
        (True, False),
        True,
        "Read signatures from the first lines of function and method docstrings.",
    ),
    "cython_typehints": (
        "autodoc_typehints",
        TYPEHINTS,
        "signature",
        "How type hints are shown: in signatures, in descriptions, both, or not at all.",
    ),
    "cython_typehints_description_target": (
        "autodoc_typehints_description_target",
        TYPEHINTS_TARGETS,
        "all",
        "Which parameters and return types get type fields.",
    ),
}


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
    for name, (_, _, _, description) in _AUTODOC_SETTINGS.items():
        app.add_config_value(name, None, "env", description=description)
    app.connect("config-inited", _validate_default_options)
    app.connect("config-inited", _validate_autodoc_settings)


def _validate_default_options(app: Sphinx, config: Config) -> None:
    """Report invalid ``cython_default_options`` once, at ``conf.py``."""
    defaults = get_default_options(app)
    location = _config_location(app, "cython_default_options")
    for issue in defaults.issues:
        logger.warning(issue.message, location=location, type="cython", subtype="config")
    logger.debug("Effective Cython default options: %r", defaults.as_dict())


def _validate_autodoc_settings(app: Sphinx, config: Config) -> None:
    """Report invalid autodoc-fallback settings once, at ``conf.py``."""
    for name, (_, accepted, _, _) in _AUTODOC_SETTINGS.items():
        value = getattr(config, name)
        if value is None or _is_accepted(value, accepted):
            continue
        choices = ", ".join(repr(choice) for choice in accepted)
        logger.warning(
            "Invalid %s %r; expected None or one of: %s. Using the fallback value.",
            name,
            value,
            choices,
            location=_config_location(app, name),
            type="cython",
            subtype="config",
        )
    for name in _AUTODOC_SETTINGS:
        logger.debug("Effective %s: %r", name, _autodoc_setting(app, name))


def _is_accepted(value: object, accepted: tuple[object, ...]) -> bool:
    # ``True == 1``: compare types as well, so that 1 is not a valid bool setting.
    return any(type(value) is type(choice) and value == choice for choice in accepted)


def _autodoc_setting(app: Sphinx, name: str) -> object:
    """Return a setting: its cython value, the autodoc value, else the default."""
    autodoc_name, accepted, default, _ = _AUTODOC_SETTINGS[name]
    value = getattr(app.config, name)
    if value is not None and _is_accepted(value, accepted):
        logger.debug("%s = %r (source: cython)", name, value)
        return value
    if app.config.cython_inherit_autodoc_defaults:
        autodoc_value = _optional_config(app, autodoc_name)
        if autodoc_value is not None and _is_accepted(autodoc_value, accepted):
            logger.debug("%s = %r (source: %s)", name, autodoc_value, autodoc_name)
            return autodoc_value
    logger.debug("%s = %r (source: default)", name, default)
    return default


def get_class_signature(app: Sphinx) -> ClassSignature:
    """Return the effective ``cython_class_signature``."""
    return _autodoc_setting(app, "cython_class_signature")  # type: ignore[return-value]


def get_class_content(app: Sphinx) -> ClassContent:
    """Return the effective ``cython_class_content``."""
    return _autodoc_setting(app, "cython_class_content")  # type: ignore[return-value]


def get_inherit_docstrings(app: Sphinx) -> bool:
    """Return the effective ``cython_inherit_docstrings``."""
    return bool(_autodoc_setting(app, "cython_inherit_docstrings"))


def get_docstring_signature(app: Sphinx) -> bool:
    """Return the effective ``cython_docstring_signature``."""
    return bool(_autodoc_setting(app, "cython_docstring_signature"))


def get_typehints(app: Sphinx) -> TypeHintsMode:
    """Return the effective ``cython_typehints``."""
    return _autodoc_setting(app, "cython_typehints")  # type: ignore[return-value]


def get_typehints_description_target(app: Sphinx) -> TypeHintsTarget:
    """Return the effective ``cython_typehints_description_target``."""
    return _autodoc_setting(  # type: ignore[return-value]
        app, "cython_typehints_description_target"
    )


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
