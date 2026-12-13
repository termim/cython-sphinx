"""Which documented declarations Python code can see.

The Sphinx layer registers these in the Python domain as well, so that ``py`` roles
(``:func:``, ``:class:``, ...) and ``objects.inv`` find them.
"""

from __future__ import annotations

from cython_sphinx_plugin.cython_core.model import Declaration

# Kinds that are always Python objects.
_PYTHON_KINDS = frozenset({"python_class", "extension_type", "exception", "property"})
# ``cdef class`` attributes that Python code can read.
_PYTHON_FIELD_VISIBILITIES = frozenset({"public", "readonly"})
_PYTHON_FUNCTION_PREFIXES = ("def ", "async def ", "cpdef ")
_PYTHON_KEY = ("python",)


def is_python_visible(declaration: Declaration, c_type_names: frozenset[str]) -> bool:
    """Return whether Python code can see ``declaration``.

    Python classes, ``cdef class`` types, exceptions and properties; ``def`` and
    ``cpdef`` functions and methods; Python data; and the ``public`` or ``readonly``
    attributes of a ``cdef class``. Plain ``cdef`` functions, methods, variables and
    attributes, C types (structs, unions, enums, ctypedefs), their fields and
    enumerators are C-only. ``c_type_names`` holds the qualified names of the
    module's structs, unions and enums, whose fields are never Python attributes.

    Unlike ``inheritance.is_python_visible`` (which decides where ``__all__``
    applies), this covers class members too.
    """
    kind = declaration.kind
    if kind in _PYTHON_KINDS:
        return True
    if kind == "function":
        return declaration.signature_key == _PYTHON_KEY or (
            declaration.signature or ""
        ).startswith(_PYTHON_FUNCTION_PREFIXES)
    if kind == "variable":
        return declaration.signature_key == _PYTHON_KEY
    if kind == "field":
        if declaration.member_parent in c_type_names:
            return False
        return (
            declaration.signature_key == _PYTHON_KEY
            or declaration.visibility in _PYTHON_FIELD_VISIBILITIES
        )
    return False
