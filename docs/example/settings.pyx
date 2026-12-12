"""Settings for the example application, written as plain Python data."""

import enum

#: Seconds to wait for a reply.
DEFAULT_TIMEOUT: float = 30.0

LEVELS = ("debug", "info", "error")
"""Log levels, from the most to the least verbose."""

_CACHE = {}  #: Private cache; hidden without ``:private-members:``.


class Mode(enum.Enum):
    """How requests are sent."""

    FAST = 1  #: Send without waiting for an acknowledgement.
    SAFE = 2  #: Wait for every acknowledgement.


#: The mode used when a connection does not choose one.
DEFAULT_MODE = Mode.FAST


class Options:
    """Options of one connection."""

    retries = 3  #: Attempts before giving up.

    def __init__(self, name):
        #: Name shown in log messages.
        self.name: str = name
        self.scratch = None
