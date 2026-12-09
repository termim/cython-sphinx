"""Measurements: C records, an enum, a property, and an exception."""

cdef int MAX_SAMPLES = 64


class MeasurementError(ValueError):
    """Raised when a measurement is outside its valid range."""


cdef class Series:
    """A series of samples."""

    def __init__(self):
        self.count = 0

    @property
    def empty(self) -> bool:
        """Whether the series holds no samples."""
        return self.count == 0
