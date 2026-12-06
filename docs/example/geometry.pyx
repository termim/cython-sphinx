"""Small geometry helpers used as the documentation's live example."""

from libc.math cimport sqrt


cdef class Point:
    """A point in the plane."""

    def __init__(self, double x=0.0, double y=0.0):
        self.x = x
        self.y = y

    cpdef double norm(self):
        """Return the distance from the origin."""
        return sqrt(self.x * self.x + self.y * self.y)


cpdef double distance(Point a, Point b):
    """Return the Euclidean distance between two points."""
    cdef double dx = a.x - b.x
    cdef double dy = a.y - b.y
    return sqrt(dx * dx + dy * dy)


cdef int _clamp(int value, int low, int high):
    """Clamp ``value`` into ``[low, high]``; private, so not documented by default."""
    if value < low:
        return low
    if value > high:
        return high
    return value


def centroid(points):
    """Return the centroid of an iterable of ``Point`` objects as a new ``Point``."""
    cdef double sx = 0.0
    cdef double sy = 0.0
    cdef Py_ssize_t count = 0
    for point in points:
        sx += point.x
        sy += point.y
        count += 1
    if count == 0:
        raise ValueError("centroid() needs at least one point")
    return Point(sx / count, sy / count)


class Polygon:
    """A simple polygon given by its vertices in order."""

    def __init__(self, vertices):
        self.vertices = list(vertices)

    def area(self):
        """Return the polygon's area using the shoelace formula."""
        total = 0.0
        count = len(self.vertices)
        for index in range(count):
            current = self.vertices[index]
            following = self.vertices[(index + 1) % count]
            total += current.x * following.y - following.x * current.y
        return abs(total) / 2.0
