cdef class Point:
    cdef public double x
    cdef public double y

    cpdef double norm(self)


cpdef double distance(Point a, Point b)

cdef int _clamp(int value, int low, int high)
