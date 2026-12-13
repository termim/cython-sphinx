"""Which documented declarations Python code can see (the py domain bridge)."""

from __future__ import annotations

MOD_PYX = """\
VERSION = 1
cdef int counter
cdef public double ratio

def connect(dsn):
    pass

cpdef int ping():
    return 0

cdef int helper():
    return 0

class Error(Exception):
    pass

class Plain:
    limit = 5

cdef struct Point:
    int x

cdef public struct Shared:
    int y

cdef enum Colour:
    RED

ctypedef int handle_t

cdef class Connection:
    cdef public int timeout
    cdef readonly int port
    cdef int secret
    def close(self):
        pass
    cpdef int fileno(self):
        return 0
    cdef int raw(self):
        return 0
    @staticmethod
    def make():
        pass
    @classmethod
    def default(cls):
        pass
    @property
    def host(self):
        return ""
"""

VISIBLE = (
    "mod.VERSION",
    "mod.connect",
    "mod.ping",
    "mod.Error",
    "mod.Plain",
    "mod.Plain.limit",
    "mod.Connection",
    "mod.Connection.timeout",
    "mod.Connection.port",
    "mod.Connection.close",
    "mod.Connection.fileno",
    "mod.Connection.make",
    "mod.Connection.default",
    "mod.Connection.host",
)
C_ONLY = (
    "mod.counter",
    "mod.ratio",
    "mod.helper",
    "mod.Point",
    "mod.Point.x",
    "mod.Shared",
    "mod.Shared.y",
    "mod.Colour",
    "mod.Colour.RED",
    "mod.handle_t",
    "mod.Connection.secret",
    "mod.Connection.raw",
)


def _visible(result) -> dict[str, bool]:
    """Map each entry's qualified name to its Python visibility."""
    names = [entry.declaration.qualified_name for entry in result.entries]
    assert len(names) == len(set(names)), f"duplicate entries: {names}"
    return {entry.declaration.qualified_name: entry.python_visible for entry in result.entries}


def _assert_visibility(visible: dict[str, bool], expected: dict[str, bool]) -> None:
    missing = sorted(name for name in expected if name not in visible)
    assert not missing, f"not documented: {missing}; documented: {sorted(visible)}"
    wrong = {name: visible[name] for name, value in expected.items() if visible[name] != value}
    assert not wrong, f"wrong Python visibility: {wrong}"


def test_python_visibility_of_each_declaration_kind(document_module) -> None:
    result = document_module({"mod.pyx": MOD_PYX}, module_name="mod", include_private=True)
    expected = {name: True for name in VISIBLE} | {name: False for name in C_ONLY}
    _assert_visibility(_visible(result), expected)


def test_python_visibility_of_a_pxd_declared_class(document_module) -> None:
    pxd = (
        "cdef class Box:\n"
        "    cdef public int size\n"
        "    cdef int hidden\n"
        "    cpdef int area(self)\n"
    )
    pyx = (
        "cdef class Box:\n"
        "    cpdef int area(self):\n"
        "        return 0\n"
        "    def open(self):\n"
        "        pass\n"
    )
    result = document_module(
        {"mod.pxd": pxd, "mod.pyx": pyx}, module_name="mod", include_private=True
    )
    _assert_visibility(
        _visible(result),
        {
            "mod.Box": True,
            "mod.Box.size": True,
            "mod.Box.area": True,
            "mod.Box.open": True,
            "mod.Box.hidden": False,
        },
    )
