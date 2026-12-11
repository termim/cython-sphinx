"""A small plugin registry: method kinds and a decorator."""

import abc
import typing
cimport cython

_REGISTRY = {}


def register(cls):
    """Add a plugin class to the registry and return it unchanged."""
    _REGISTRY[cls.__name__] = cls
    return cls


class Plugin(abc.ABC):
    """Base class of every plugin."""

    @abc.abstractmethod
    def run(self, data):
        """Process ``data`` and return the result."""

    @classmethod
    def create(cls):
        """Return a new plugin of this class."""
        return cls()

    @staticmethod
    def describe():
        """Return a one-line description of plugins."""
        return "A plugin."


@register
@typing.final
class Upper(Plugin):
    """Upper-case the input."""

    def run(self, data):
        """Return ``data`` in upper case."""
        return data.upper()


cdef class Counter:
    """Count processed items."""

    cdef public long total

    @cython.final
    cdef long add(self, long count):
        """Add ``count`` to the total and return it."""
        self.total += count
        return self.total
