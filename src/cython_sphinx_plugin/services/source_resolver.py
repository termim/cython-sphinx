"""Resolve qualified Cython modules to source files."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

IssueSeverity = Literal["warning", "error"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResolutionIssue:
    """A source-resolution problem suitable for reporting at the Sphinx edge."""

    code: str
    message: str
    severity: IssueSeverity = "error"
    # The declaration the issue is about; the Sphinx layer reports it only when that
    # declaration is rendered (event handlers may still skip it).
    subject: str | None = None


@dataclass(frozen=True)
class SourceSearchPaths:
    """Validated directories used for Cython source and include lookup."""

    source_roots: tuple[Path, ...]
    include_dirs: tuple[Path, ...]
    issues: tuple[ResolutionIssue, ...] = ()


@dataclass(frozen=True)
class ModuleSources:
    """The matching declaration and implementation files for one module."""

    module_name: str
    source_root: Path
    pxd_path: Path | None
    pyx_path: Path | None


@dataclass(frozen=True)
class ModuleResolution:
    """Resolved module sources or structured issues explaining why not."""

    module_name: str
    include_dirs: tuple[Path, ...]
    sources: ModuleSources | None
    issues: tuple[ResolutionIssue, ...] = ()


def _resolve_directories(
    values: object,
    setting_name: str,
    project_root: Path,
) -> tuple[tuple[Path, ...], tuple[ResolutionIssue, ...]]:
    if not isinstance(values, (list, tuple)):
        return (), (
            ResolutionIssue(
                "invalid-path-setting",
                f"{setting_name} must be a list of directory paths.",
            ),
        )

    directories: list[Path] = []
    issues: list[ResolutionIssue] = []
    for index, value in enumerate(values):
        if not isinstance(value, str) or not value.strip():
            issues.append(
                ResolutionIssue(
                    "invalid-path-entry",
                    f"{setting_name}[{index}] must be a non-empty path string.",
                )
            )
            continue

        path = Path(value)
        if not path.is_absolute():
            path = project_root / path
        try:
            path = path.resolve()
        except (OSError, RuntimeError) as error:
            issues.append(
                ResolutionIssue(
                    "invalid-directory",
                    f"Unable to resolve {setting_name}[{index}] {value!r}: {error}",
                )
            )
            continue
        if not path.is_dir():
            issues.append(
                ResolutionIssue(
                    "directory-not-found",
                    f"{setting_name}[{index}] is not an existing directory: {path}",
                )
            )
            continue
        directories.append(path)

    return tuple(dict.fromkeys(directories)), tuple(issues)


def resolve_search_paths(
    source_roots: object,
    include_dirs: object,
    *,
    project_root: Path,
    default_source_dir: Path,
) -> SourceSearchPaths:
    """Validate configured directories and apply the source-root default."""
    project_root = project_root.resolve()
    default_source_dir = default_source_dir.resolve()

    if isinstance(source_roots, (list, tuple)) and not source_roots:
        roots = (default_source_dir,)
        root_issues: tuple[ResolutionIssue, ...] = ()
    else:
        roots, root_issues = _resolve_directories(
            source_roots, "cython_source_roots", project_root
        )

    resolved_includes, include_issues = _resolve_directories(
        include_dirs, "cython_include_dirs", project_root
    )
    return SourceSearchPaths(
        source_roots=roots,
        include_dirs=resolved_includes,
        issues=root_issues + include_issues,
    )


def _valid_module_name(module_name: str) -> bool:
    if not isinstance(module_name, str):
        return False
    parts = module_name.split(".")
    return bool(parts) and all(part.isidentifier() for part in parts)


def resolve_module_source(
    module_name: str,
    search_paths: SourceSearchPaths,
    *,
    search_include_dirs: bool = False,
) -> ModuleResolution:
    """Find one unambiguous `.pxd`/`.pyx` pair for a qualified module.

    With ``search_include_dirs``, the include directories are searched when no source
    root contains the module, with the same single-match rule.
    """
    if search_paths.issues:
        return ModuleResolution(
            module_name=module_name,
            include_dirs=search_paths.include_dirs,
            sources=None,
            issues=search_paths.issues,
        )

    if not _valid_module_name(module_name):
        return ModuleResolution(
            module_name=module_name,
            include_dirs=search_paths.include_dirs,
            sources=None,
            issues=(
                ResolutionIssue(
                    "invalid-module-name",
                    f"Invalid Cython module name: {module_name!r}",
                ),
            ),
        )

    module_path = Path(*module_name.split("."))
    candidates = _module_candidates(module_name, module_path, search_paths.source_roots)
    if not candidates and search_include_dirs:
        candidates = _module_candidates(
            module_name, module_path, search_paths.include_dirs
        )
        logger.debug(
            "Searched include directories for %s: %d candidate(s)",
            module_name,
            len(candidates),
        )

    if not candidates:
        searched_roots = ", ".join(str(root) for root in search_paths.source_roots)
        return ModuleResolution(
            module_name=module_name,
            include_dirs=search_paths.include_dirs,
            sources=None,
            issues=(
                ResolutionIssue(
                    "module-not-found",
                    f"No .pxd or .pyx source found for {module_name!r} "
                    f"in configured source roots: {searched_roots}",
                ),
            ),
        )

    if len(candidates) > 1:
        candidate_paths = [
            str(path)
            for candidate in candidates
            for path in (candidate.pxd_path, candidate.pyx_path)
            if path is not None
        ]
        return ModuleResolution(
            module_name=module_name,
            include_dirs=search_paths.include_dirs,
            sources=None,
            issues=(
                ResolutionIssue(
                    "ambiguous-module",
                    f"Multiple source roots contain {module_name!r}: "
                    + ", ".join(candidate_paths),
                ),
            ),
        )

    return ModuleResolution(
        module_name=module_name,
        include_dirs=search_paths.include_dirs,
        sources=candidates[0],
    )


def _module_candidates(
    module_name: str, module_path: Path, roots: tuple[Path, ...]
) -> list[ModuleSources]:
    """Return the module's sources under each root that contains them.

    A package (a directory with ``__init__.pxd`` or ``__init__.pyx``) is the module of
    its ``__init__`` files when no ``<name>.pxd``/``<name>.pyx`` exists next to it.
    """
    candidates: list[ModuleSources] = []
    for root in roots:
        base_path = root / module_path
        existing_pxd, existing_pyx = _existing_pair(base_path)
        if existing_pxd is None and existing_pyx is None:
            existing_pxd, existing_pyx = _existing_pair(base_path / "__init__")
            if existing_pxd is not None or existing_pyx is not None:
                logger.debug("Module %s is the package %s", module_name, base_path)
        if existing_pxd is not None or existing_pyx is not None:
            candidates.append(
                ModuleSources(
                    module_name=module_name,
                    source_root=root,
                    pxd_path=existing_pxd,
                    pyx_path=existing_pyx,
                )
            )
    return candidates


def _existing_pair(base_path: Path) -> tuple[Path | None, Path | None]:
    """Return the resolved ``.pxd`` and ``.pyx`` next to ``base_path``, if they exist."""
    pxd_path = base_path.with_suffix(".pxd")
    pyx_path = base_path.with_suffix(".pyx")
    return (
        pxd_path.resolve() if pxd_path.is_file() else None,
        pyx_path.resolve() if pyx_path.is_file() else None,
    )


_SOURCE_SUFFIXES = (".pxd", ".pyx")


@dataclass(frozen=True)
class PackageListing:
    """The direct submodules and subpackages of a Cython package, sorted by name."""

    package_name: str
    names: tuple[str, ...]
    issues: tuple[ResolutionIssue, ...] = ()


def list_package_modules(
    package_name: str, search_paths: SourceSearchPaths
) -> PackageListing:
    """List a package's Cython submodules (``.pxd``/``.pyx``) and subpackages.

    A package is a directory under a source root with ``__init__.pxd`` or
    ``__init__.pyx``; a ``.pxd``/``.pyx`` pair is one module.
    """
    if search_paths.issues:
        return PackageListing(package_name, (), search_paths.issues)
    if not _valid_module_name(package_name):
        return PackageListing(
            package_name,
            (),
            (
                ResolutionIssue(
                    "invalid-module-name",
                    f"Invalid Cython module name: {package_name!r}",
                ),
            ),
        )
    package_path = Path(*package_name.split("."))
    directories = [
        root / package_path
        for root in search_paths.source_roots
        if _is_package(root / package_path)
    ]
    if not directories:
        logger.debug(
            "%s is not a Cython package in %s", package_name, search_paths.source_roots
        )
        return PackageListing(
            package_name,
            (),
            (
                ResolutionIssue(
                    "not-a-package",
                    f"{package_name!r} is not a Cython package: no directory with "
                    "__init__.pxd or __init__.pyx in the configured source roots",
                    severity="warning",
                ),
            ),
        )
    names: set[str] = set()
    for directory in directories:
        for path in directory.iterdir():
            if path.is_file() and path.suffix in _SOURCE_SUFFIXES:
                if path.stem != "__init__" and path.stem.isidentifier():
                    names.add(path.stem)
            elif path.is_dir() and path.name.isidentifier() and _is_package(path):
                names.add(path.name)
    listed = tuple(sorted(names))
    logger.debug("Package %s in %s lists %s", package_name, directories, listed)
    return PackageListing(package_name, listed)


def _is_package(directory: Path) -> bool:
    return directory.is_dir() and any(
        (directory / f"__init__{suffix}").is_file() for suffix in _SOURCE_SUFFIXES
    )
