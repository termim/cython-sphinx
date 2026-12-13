"""Register Python-visible Cython objects in Sphinx's Python domain too.

``py`` roles (``:func:``, ``:class:``, ...) and ``objects.inv`` then find what
autocython documented. The bridge runs once after all pages are read
(``env-updated``), so parallel and incremental builds see the same result. Entries
the Python domain already has are kept, and bridge entries are aliased, so a ``py``
directive for the same name replaces them without a warning.
"""

from __future__ import annotations

from typing import Any

from sphinx.application import Sphinx
from sphinx.domains.python import ModuleEntry, ObjectEntry, PythonDomain
from sphinx.environment import BuildEnvironment
from sphinx.util import logging

from cython_sphinx_plugin.sphinx.domains import CythonDomain

logger = logging.getLogger(__name__)


def bridge_python_objects(app: Sphinx, env: BuildEnvironment) -> list[str]:
    """Copy the Python-visible Cython objects and modules into the py domain."""
    cython: CythonDomain = env.get_domain("cython")  # type: ignore[assignment]
    python: PythonDomain = env.get_domain("py")  # type: ignore[assignment]

    removed = 0
    for (kind, name), entry in cython.python_bridge.items():
        store: dict[str, Any] = python.modules if kind == "module" else python.objects
        # A ``py`` directive may have replaced the entry, or ``clear_doc`` purged it.
        if store.get(name) == entry:
            del store[name]
            removed += 1

    bridge: dict[tuple[str, str], Any] = {}
    kept = 0
    for name in sorted(cython.modules):
        module = cython.module_entry(name)
        if not module.python:
            continue
        if name in python.modules:
            logger.debug("Python module %s is already in the Python domain", name)
            kept += 1
        else:
            entry = ModuleEntry(
                module.docname,
                module.anchor,
                module.synopsis,
                module.platform,
                module.deprecated,
            )
            python.modules[name] = entry
            bridge[("module", name)] = entry
        if name not in python.objects:
            # The py domain resolves ``:mod:`` through its objects and links it
            # through its modules, so a module needs both.
            entry = ObjectEntry(module.docname, module.anchor, "module", True)
            python.objects[name] = entry
            bridge[("object", name)] = entry

    # Documented names before aliases, so an alias never takes a documented name.
    candidates = sorted(
        cython.objects.values(),
        key=lambda obj: (
            obj.aliased,
            obj.qualified_name,
            obj.object_type,
            obj.signature,
            obj.docname,
            obj.anchor,
        ),
    )
    for obj in candidates:
        if obj.python_type is None or obj.object_type == "module":
            continue
        if obj.qualified_name in python.objects:
            if ("object", obj.qualified_name) not in bridge:
                logger.debug(
                    "%s is already in the Python domain; kept", obj.qualified_name
                )
                kept += 1
            continue
        entry = ObjectEntry(obj.docname, obj.anchor, obj.python_type, True)
        python.objects[obj.qualified_name] = entry
        bridge[("object", obj.qualified_name)] = entry

    cython.data["python_bridge"] = bridge
    logger.debug(
        "Python domain bridge: %d object(s), %d module(s) registered, %d kept, "
        "%d stale removed",
        sum(kind == "object" for kind, _ in bridge),
        sum(kind == "module" for kind, _ in bridge),
        kept,
        removed,
    )
    return []


def register_python_domain_bridge(app: Sphinx) -> None:
    """Register the bridge that copies Python-visible objects into the py domain."""
    logger.debug("Registering the Python domain bridge")
    app.connect("env-updated", bridge_python_objects)
