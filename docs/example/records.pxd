#: Largest number of samples one series holds.
cdef int MAX_SAMPLES

#: A measured value and the time it was taken.
cdef struct Sample:
    double value  #: The measured value.
    long time  #: Seconds since the epoch.

#: Either a whole or a real reading.
cdef union Reading:
    long whole  #: A whole reading.
    double real  #: A real reading.

cpdef enum Unit:
    """The unit of a measurement."""
    METRE = 1  #: Length in metres.
    SECOND = 2  #: Time in seconds.

#: A number of samples.
ctypedef long SampleCount

cdef class Series:
    cdef readonly SampleCount count
    """Number of samples in the series."""
