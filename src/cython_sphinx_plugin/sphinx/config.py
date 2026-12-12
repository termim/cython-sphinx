"""Sphinx configuration for Cython source discovery."""

from __future__ import annotations

from dataclasses import dataclass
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

# cython_autosummary_<name>: (autosummary_<name>, accepted types, Sphinx's default,
# Sphinx's rebuild scope for it, description).
AUTOSUMMARY_SETTINGS: dict[str, tuple[str, tuple[type, ...], object, str, str]] = {
    "cython_autosummary_generate": (
        "autosummary_generate",
        (bool, list, tuple),
        True,
        "env",
        "Generate stub pages for cython:autosummary tables: True, False, or documents.",
    ),
    "cython_autosummary_generate_overwrite": (
        "autosummary_generate_overwrite",
        (bool,),
        True,
        "",
        "Rewrite existing stub pages whose generated content changed.",
    ),
    "cython_autosummary_context": (
        "autosummary_context",
        (dict,),
        {},
        "env",
        "Extra variables for the stub page templates.",
    ),
    "cython_autosummary_filename_map": (
        "autosummary_filename_map",
        (dict,),
        {},
        "html",
        "Stub file names for qualified names, without the suffix.",
    ),
    "cython_autosummary_imported_members": (
        "autosummary_imported_members",
        (bool,),
        False,
        "",
        "List imported names in generated module pages.",
    ),
    "cython_autosummary_ignore_module_all": (
        "autosummary_ignore_module_all",
        (bool,),
        True,
        "env",
        "Ignore __all__ when listing members in generated module pages.",
    ),
}


@dataclass(frozen=True)
class AutosummarySettings:
    """The effective ``cython_autosummary_*`` settings."""

    generate: bool | list[str] | tuple[str, ...]
    generate_overwrite: bool
    context: dict[str, object]
    filename_map: dict[str, str]
    imported_members: bool
    ignore_module_all: bool


@dataclass(frozen=True)
class SourceLinkSettings:
    """Whether ``[source]`` links are on, and the viewcode settings they follow."""

    enabled: bool = False
    line_numbers: bool = False
    enable_epub: bool = False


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
        description=(
            "Also emit autodoc-process-docstring, autodoc-skip-member, "
            "autodoc-process-signature, and autodoc-process-bases."
        ),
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
    app.add_config_value(
        "cython_type_aliases",
        None,
        "env",
        types=(dict, type(None)),
        description=(
            "Map type names in Python annotations to the text shown; "
            "defaults to autodoc_type_aliases."
        ),
    )
    app.add_config_value(
        "cython_module_aliases",
        {},
        "env",
        types=(dict,),
        description=(
            "Map source module names to the public module names they are "
            "documented under."
        ),
    )
    app.add_config_value(
        "cython_viewcode",
        None,
        "env",
        types=(bool, type(None)),
        description=(
            "Add [source] links and highlighted source pages for Cython objects; "
            "None follows sphinx.ext.viewcode."
        ),
    )
    for name, (_, _, _, description) in _AUTODOC_SETTINGS.items():
        app.add_config_value(name, None, "env", description=description)
    for name, (_, _, _, scope, description) in AUTOSUMMARY_SETTINGS.items():
        app.add_config_value(name, None, scope, description=description)
    app.connect("config-inited", _validate_default_options)
    app.connect("config-inited", _validate_autodoc_settings)
    app.connect("config-inited", _validate_autosummary_settings)
    app.connect("config-inited", _validate_type_aliases)
    app.connect("config-inited", _validate_module_aliases)
    app.connect("config-inited", _validate_viewcode)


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


def _validate_autosummary_settings(app: Sphinx, config: Config) -> None:
    """Report ``cython_autosummary_*`` values of the wrong type once, at ``conf.py``."""
    for name, (_, types, _, _, _) in AUTOSUMMARY_SETTINGS.items():
        value = getattr(config, name)
        if value is None or _has_type(value, types):
            continue
        logger.warning(
            "Invalid %s %r; expected None or a value of type %s. Using the fallback value.",
            name,
            value,
            " or ".join(kind.__name__ for kind in types),
            location=_config_location(app, name),
            type="cython",
            subtype="config",
        )
    logger.debug("Effective Cython autosummary settings: %r", get_autosummary_settings(app))


_TYPE_ALIASES_MESSAGE = "cython_type_aliases must map names to strings; it is ignored."
_MODULE_ALIASES_MESSAGE = (
    "cython_module_aliases must map module names to module names; it is ignored."
)
_VIEWCODE_MESSAGE = "cython_viewcode must be True, False or None; source links are off."


def _validate_type_aliases(app: Sphinx, config: Config) -> None:
    """Report a ``cython_type_aliases`` with non-string entries once, at ``conf.py``."""
    value = config.cython_type_aliases
    if value is not None and not _is_string_mapping(value):
        logger.warning(
            _TYPE_ALIASES_MESSAGE,
            location=_config_location(app, "cython_type_aliases"),
            type="cython",
            subtype="config",
        )
    logger.debug("Effective Cython type aliases: %r", get_type_aliases(app))


def _validate_module_aliases(app: Sphinx, config: Config) -> None:
    """Report a ``cython_module_aliases`` that is not a module name map, at ``conf.py``."""
    value = config.cython_module_aliases
    if not _is_module_name_mapping(value):
        logger.warning(
            _MODULE_ALIASES_MESSAGE,
            location=_config_location(app, "cython_module_aliases"),
            type="cython",
            subtype="config",
        )
        return
    logger.debug("Cython module aliases: %r", value)


def _validate_viewcode(app: Sphinx, config: Config) -> None:
    """Report a ``cython_viewcode`` that is not True, False or None, at ``conf.py``."""
    value = config.cython_viewcode
    if not (value is None or isinstance(value, bool)):
        logger.warning(
            _VIEWCODE_MESSAGE,
            location=_config_location(app, "cython_viewcode"),
            type="cython",
            subtype="config",
        )


def get_source_link_settings(app: Sphinx) -> SourceLinkSettings:
    """Return the effective source link settings.

    ``cython_viewcode = None`` turns links on exactly when ``sphinx.ext.viewcode`` is
    loaded; line numbers and epub pages follow viewcode's settings when registered.
    """
    value = app.config.cython_viewcode
    if value is None:
        enabled = "sphinx.ext.viewcode" in app.extensions
    else:
        enabled = value is True
    settings = SourceLinkSettings(
        enabled=enabled,
        line_numbers=bool(_optional_config(app, "viewcode_line_numbers")),
        enable_epub=bool(_optional_config(app, "viewcode_enable_epub")),
    )
    logger.debug("Cython source link settings (cython_viewcode=%r): %s", value, settings)
    return settings


def source_roots(app: Sphinx) -> tuple[Path, ...]:
    """Return the resolved ``cython_source_roots``; the directives report path issues."""
    return _resolve_search_paths(app).source_roots


def get_type_aliases(app: Sphinx) -> dict[str, str]:
    """Return ``cython_type_aliases``, else ``autodoc_type_aliases``, else no aliases.

    ``autodoc_type_aliases`` is used only when ``cython_inherit_autodoc_defaults`` is
    on; a mapping with a non-string key or value is ignored.
    """
    value = app.config.cython_type_aliases
    source = "cython"
    if value is None and app.config.cython_inherit_autodoc_defaults:
        value = _optional_config(app, "autodoc_type_aliases")
        source = "autodoc"
    if value is None or not _is_string_mapping(value):
        logger.debug("Type aliases from %s ignored or unset: %r", source, value)
        return {}
    logger.debug("Type aliases from %s: %r", source, value)
    return dict(value)


def get_module_aliases(app: Sphinx) -> dict[str, str]:
    """Return ``cython_module_aliases`` as a new dict; ``{}`` when it is invalid.

    Entries that map a module to itself change nothing and are left out.
    """
    value = app.config.cython_module_aliases
    if not _is_module_name_mapping(value):
        logger.debug("Cython module aliases ignored: %r", value)
        return {}
    aliases: dict[str, str] = {}
    for source, public in value.items():
        if source == public:
            logger.debug(
                "Cython module alias %s -> %s changes nothing; dropped", source, public
            )
            continue
        aliases[source] = public
    return aliases


def _is_module_name_mapping(value: object) -> bool:
    return isinstance(value, dict) and all(
        _is_dotted_name(key) and _is_dotted_name(item) for key, item in value.items()
    )


def _is_dotted_name(name: object) -> bool:
    return (
        isinstance(name, str)
        and bool(name)
        and all(part.isidentifier() for part in name.split("."))
    )


def _is_string_mapping(value: object) -> bool:
    return isinstance(value, dict) and all(
        isinstance(key, str) and isinstance(item, str) for key, item in value.items()
    )


def get_autosummary_settings(app: Sphinx) -> AutosummarySettings:
    """Return the effective ``cython_autosummary_*`` settings.

    ``None`` takes the matching ``autosummary_*`` value when ``sphinx.ext.autosummary``
    is loaded and ``cython_inherit_autodoc_defaults`` is on, else Sphinx's default.
    """
    values: dict[str, object] = {}
    for name, (autosummary_name, types, default, _, _) in AUTOSUMMARY_SETTINGS.items():
        key = name.removeprefix("cython_autosummary_")
        value = getattr(app.config, name)
        source = "cython"
        if value is None or not _has_type(value, types):
            value, source = default, "default"
            if app.config.cython_inherit_autodoc_defaults:
                fallback = _optional_config(app, autosummary_name)
                if fallback is not None and _has_type(fallback, types):
                    value, source = fallback, autosummary_name
        logger.debug("%s = %r (source: %s)", name, value, source)
        values[key] = value
    return AutosummarySettings(**values)  # type: ignore[arg-type]


def _has_type(value: object, types: tuple[type, ...]) -> bool:
    # ``bool`` is an ``int``; ``type() in`` keeps 1 from passing as a bool setting.
    return type(value) in types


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
    paths = _resolve_search_paths(app)

    logger.debug("Resolved Cython source roots: %s", paths.source_roots)
    logger.debug("Resolved Cython include directories: %s", paths.include_dirs)
    for issue in paths.issues:
        location = f"{Path(app.confdir) / 'conf.py'}:" if app.confdir else None
        logger.error(issue.message, location=location)
    return paths


def _resolve_search_paths(app: Sphinx) -> SourceSearchPaths:
    return resolve_search_paths(
        app.config.cython_source_roots,
        app.config.cython_include_dirs,
        project_root=Path(app.confdir or app.srcdir),
        default_source_dir=Path(app.srcdir),
    )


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
