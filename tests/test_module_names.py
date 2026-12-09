"""Parser tests: ``__all__`` and imported names."""

from __future__ import annotations

import pytest

from cython_sphinx_plugin.cython_core.model import ImportedName

GEO_PXD = "cdef class Shape:\n    pass\n\ncdef int helper(int x)\n"
GEO_PYX = (
    "cdef class Shape:\n"
    "    pass\n"
    "\n"
    "cdef int helper(int x):\n"
    "    return x\n"
    "\n"
    "class Py:\n"
    "    pass\n"
)


def _package(user_pyx: str, **extra: str) -> dict[str, str]:
    """Return the ``pkg`` sources with ``user_pyx`` as ``pkg/user.pyx``."""
    return {
        "pkg/__init__.pxd": "",
        "pkg/geo.pxd": GEO_PXD,
        "pkg/geo.pyx": GEO_PYX,
        "pkg/user.pyx": user_pyx,
        **extra,
    }


def _parse(parse_module, user_pyx: str, **extra: str):
    return parse_module(_package(user_pyx, **extra), module_name="pkg.user")


@pytest.mark.parametrize(
    "assignment",
    ['__all__ = ["f", "Shape"]\n', '__all__ = ("f", "Shape")\n'],
    ids=["list", "tuple"],
)
def test_literal_all_is_read(parse_module, assignment: str) -> None:
    result = _parse(parse_module, assignment + "def f():\n    pass\n")

    assert result.module_all == ("f", "Shape")
    assert not [item for item in result.diagnostics if item.code == "unsupported-module-all"]


def test_missing_all_is_none(parse_module) -> None:
    result = _parse(parse_module, "def f():\n    pass\n")

    assert result.module_all is None
    assert not [item for item in result.diagnostics if item.code == "unsupported-module-all"]


@pytest.mark.parametrize(
    "source",
    [
        '__all__ = ["a"]\n__all__ += ["b"]\n',
        "__all__ = names()\n",
        '__all__ = ["a", 1]\n',
        '__all__ = ["a"]\n__all__.append("b")\n',
    ],
    ids=["augmented", "call", "non-string", "append"],
)
def test_unsupported_all_warns(parse_module, source: str) -> None:
    result = _parse(parse_module, source)

    assert result.module_all is None
    diagnostics = [
        item for item in result.diagnostics if item.code == "unsupported-module-all"
    ]
    assert len(diagnostics) == 1
    diagnostic = diagnostics[0]
    assert diagnostic.severity == "warning"
    assert diagnostic.source_path is not None
    assert diagnostic.source_path.name == "user.pyx"
    assert diagnostic.line == 1
    assert diagnostic.message == (
        "Ignoring __all__ of module pkg.user: only one literal list or tuple of "
        "strings is supported"
    )


def test_imported_names_are_recorded(parse_module) -> None:
    result = _parse(
        parse_module,
        "from pkg.geo cimport Shape, helper as h\n"
        "from .geo import Py as P\n"
        "from . import geo\n"
        "import os.path\n"
        "from math import *\n",
    )

    assert result.imports == (
        ImportedName("Shape", "pkg.geo", "Shape", "cimport", 1),
        ImportedName("h", "pkg.geo", "helper", "cimport", 1),
        ImportedName("P", "pkg.geo", "Py", "import", 2),
        ImportedName("geo", "pkg", "geo", "import", 3),
    )


def test_pxd_cimports_are_recorded_once(parse_module) -> None:
    result = _parse(
        parse_module,
        '"""User module."""\nfrom pkg.geo cimport Shape\n',
        **{"pkg/user.pxd": "from pkg.geo cimport Shape\n"},
    )

    assert result.imports == (ImportedName("Shape", "pkg.geo", "Shape", "cimport", 1),)
