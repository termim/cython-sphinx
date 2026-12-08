from geometry cimport Point


cdef class Circle:
    cdef public double radius

    cpdef double area(self)


cpdef double scale(double value, double factor)


cdef class Marker(Point):
    cdef public str label
