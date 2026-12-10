"""A small product catalog, documented page by page with ``cython:autosummary``."""


cdef class Item:
    """A catalog entry with a name and a price."""

    cdef public str name
    cdef public double price

    def __init__(self, name, price=0.0):
        """Create an item called *name* that costs *price*."""
        self.name = name
        self.price = price

    cpdef double discounted(self, double rate):
        """Return the price after a discount of *rate*, between 0 and 1."""
        return self.price * (1 - rate)


class CatalogError(LookupError):
    """Raised when the catalog has no item with the requested name."""


def lookup(items, name):
    """Return the item called *name* from *items*.

    Raises :cython:exc:`catalog.CatalogError` when there is none.
    """
    for item in items:
        if item.name == name:
            return item
    raise CatalogError(name)
