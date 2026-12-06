:doc:`← Previous Page <using-autocython>` · `Back to README
<https://github.com/termim/cython-sphinx#readme>`_ · :doc:`Next Page → <diagnostics>`

Live Example
============

This page documents a small Cython module with the extension itself. The output below is
not a screenshot: it is rendered by ``autocython`` every time these docs are built.

The page is written in reStructuredText. ``autocython`` generates reStructuredText, so in
a Markdown (MyST) page wrap the directive in an ``{eval-rst}`` block, as with Sphinx
autodoc.

The Sources
-----------

The example module ``geometry`` has a ``.pxd`` that declares the Cython API:

.. literalinclude:: example/geometry.pxd
   :language: cython

and a ``.pyx`` that implements it, adds docstrings, and defines Python-level functions and
classes that a ``.pxd`` cannot declare:

.. literalinclude:: example/geometry.pyx
   :language: cython

The docs configuration points the extension at the example directory:

.. code-block:: python

   cython_source_roots = ["example"]
   cython_include_dirs = ["example"]

The Directive
-------------

The next section is produced by one directive with no options:

.. code-block:: rst

   .. autocython:: geometry

Rendered Output
---------------

.. autocython:: geometry

``_clamp`` is missing from the output because underscore-prefixed names are private by
default. The ``.pxd`` supplies the Cython declarations, the ``.pyx`` supplies their
docstrings, and ``centroid`` and ``Polygon`` come from the ``.pyx`` alone.

Cross-References
----------------

Every rendered declaration is a link target. For example,
:cython:func:`geometry.distance` takes two :cython:type:`geometry.Point` objects,
:cython:field:`geometry.Point.x` is one of their fields, and
:cython:class:`geometry.Polygon` is a Python class. The source of that sentence is:

.. code-block:: rst

   :cython:func:`geometry.distance` takes two :cython:type:`geometry.Point` objects,
   :cython:field:`geometry.Point.x` is one of their fields, and
   :cython:class:`geometry.Polygon` is a Python class.

Changing the Output
-------------------

Directive options change what this page would show; see :doc:`using-autocython` for the
full description:

- ``:members: distance, Point`` would render only ``distance`` and ``Point`` with its
  members.
- ``:private-members:`` would add ``_clamp``.
- ``:signature-style: short`` would display ``distance`` instead of ``geometry.distance``
  in signatures, while the link targets stay fully qualified.

Document each module once: a second ``autocython`` call for ``geometry`` would register
the same targets again, and Sphinx would warn about duplicates.

See Also
--------

- :doc:`using-autocython` — directive options and cross-reference roles
- :doc:`configuration` — source roots, include directories, and pairing
- :doc:`diagnostics` — warnings, errors, and incremental rebuilds
