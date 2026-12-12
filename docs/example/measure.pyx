"""Measurements: a fused type, overloads, and a type comment."""

from typing import overload

#: The numeric types the measuring functions accept.
ctypedef fused number:
    int
    double


cpdef number clamp(number value, number low, number high):
    """Limit ``value`` to the range from ``low`` to ``high``."""
    if value < low:
        return low
    if value > high:
        return high
    return value


@overload
def parse(text: str) -> float: ...
@overload
def parse(text: bytes) -> float: ...
def parse(text):
    """Read a number from ``text``."""
    return float(text)


def ratio(part, whole):  # type: (float, float) -> float
    """Return ``part`` divided by ``whole``."""
    return part / whole
