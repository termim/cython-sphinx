"""The example API in one module: names re-exported from the other examples."""

from geometry cimport Point
from shapes import Canvas
from records import MeasurementError as RecordError

__all__ = ["Point", "Canvas", "RecordError", "describe"]

#: How many points :cython:func:`api.describe` has described.
cdef int calls = 0


def describe(Point point) -> str:
    """Return a short description of ``point``."""
    global calls
    calls += 1
    return f"Point({point.x}, {point.y})"


cpdef int internal_count():
    """Not in ``__all__``, so ``autocython`` leaves it out."""
    return calls
