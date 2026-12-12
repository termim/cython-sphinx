"""Colors for the shapes, implemented in a private module."""

cdef class Color:
    """An RGB color."""
    cdef public int red, green, blue

    def __init__(self, int red=0, int green=0, int blue=0):
        self.red, self.green, self.blue = red, green, blue

cpdef Color mix(Color a, Color b):
    """Return the average of ``a`` and ``b``."""
    return Color((a.red + b.red) // 2, (a.green + b.green) // 2, (a.blue + b.blue) // 2)
