"""Shapes documented one object at a time in the documentation's live example."""

from geometry cimport Point

# A plain constant: M_PI is POSIX, not standard C, and MSVC needs _USE_MATH_DEFINES.
cdef double PI = 3.141592653589793


cdef class Circle:
    """A circle given by its radius."""

    def __init__(self, double radius=1.0):
        self.radius = radius

    cpdef double area(self):
        """Return the area enclosed by the circle."""
        return PI * self.radius * self.radius


cpdef double scale(double value, double factor):
    """Return ``value`` multiplied by ``factor``."""
    return value * factor


class Canvas:
    """A drawing surface that collects shapes."""

    def __init__(self):
        self.shapes = []

    def add(self, shape):
        """Add ``shape`` to the canvas and redraw it."""
        self.shapes.append(shape)
        self._redraw()

    def _redraw(self):
        """Redraw every shape; private, so ``:members:`` leaves it out."""


cdef class Marker(Point):
    """A point with a text label, derived from a type of another module."""

    def describe(self):
        """Return the label and the coordinates as text."""
        return f"{self.label} ({self.x}, {self.y})"
