:doc:`← Previous Page <events>` · `Back to README
<https://github.com/termim/cython-sphinx#readme>`_ · :doc:`Next Page → <diagnostics>`

Live Example
============

This page documents a small Cython module with the extension itself. The output below is
not a screenshot: it is rendered by ``autocython`` every time these docs are built.

This page is written in reStructuredText; the directive works the same way in a Markdown
(MyST) page, see :doc:`using-autocython`.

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

The next section is produced by one directive:

.. code-block:: rst

   .. autocython:: geometry
      :members:
      :undoc-members:
      :member-order: bysource

Rendered Output
---------------

.. autocython:: geometry
   :members:
   :undoc-members:
   :member-order: bysource

The options work as in autodoc's ``automodule``. Without ``:members:`` only the module
docstring would be rendered. ``:undoc-members:`` adds the ``x`` and ``y`` fields, which
have no docstring, and ``:member-order: bysource`` keeps the source order instead of the
alphabetical default. ``_clamp`` is missing from the output because underscore-prefixed
names are private by default. The ``.pxd`` supplies the Cython declarations, the ``.pyx``
supplies their docstrings, and ``centroid`` and ``Polygon`` come from the ``.pyx`` alone.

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

C Types, Properties, and Exceptions
-----------------------------------

A third module, ``records``, shows the other declaration kinds. Its ``.pxd`` declares a
module variable, a struct, a union, an enum, a ``ctypedef``, and an extension type with a
``readonly`` attribute. Cython keeps no docstrings for most C declarations, so they are
documented by ``#:`` comments, either on the lines above them or at the end of their line:

.. literalinclude:: example/records.pxd
   :language: cython

The ``.pyx`` adds a property and a Python exception:

.. literalinclude:: example/records.pyx
   :language: cython

The next section is produced by ``cython:automodule``, which is an alias of
``autocython``:

.. code-block:: rst

   .. cython:automodule:: records
      :members:
      :member-order: bysource
      :synopsis: C records, an enum, a property, and an exception.

.. cython:automodule:: records
   :members:
   :member-order: bysource
   :synopsis: C records, an enum, a property, and an exception.

Every declaration has a docstring or a ``#:`` comment, so ``:undoc-members:`` is not
needed. Struct and union fields and enum values are always rendered with their type. The
``count`` attribute is documented by a docstring instead; when a declaration has both, the
docstring wins. The directive also registers the module itself, which is listed in the
:ref:`cython-modindex` with its synopsis.

The new kinds have their own roles: the module :cython:mod:`records`, the variable
:cython:data:`records.MAX_SAMPLES`, the struct :cython:struct:`records.Sample`, the union
:cython:union:`records.Reading`, the enum :cython:enum:`records.Unit` and its value
:cython:enumerator:`records.Unit.METRE`, the typedef
:cython:ctypedef:`records.SampleCount`, the property :cython:prop:`records.Series.empty`,
and the exception :cython:exc:`records.MeasurementError`.

Re-exported Names and ``__all__``
---------------------------------

A fourth module, ``api``, is a facade: it re-exports classes of the other example modules
and lists its public names in ``__all__``:

.. literalinclude:: example/api.pyx
   :language: cython

As in autodoc, ``__all__`` selects the Python names that ``:members:`` renders, so
``internal_count`` is left out, and ``:member-order: bysource`` follows its order. ``__all__`` does not govern C declarations: the
module variable ``calls`` is still documented.

``Point``, ``Canvas``, and ``RecordError`` are listed in ``__all__``, so they are
documented under ``api`` with their members, read from their own modules. They are new
targets, such as :cython:type:`api.Point`, and do not collide with the originals.

.. code-block:: rst

   .. cython:automodule:: api
      :members:
      :member-order: bysource
      :synopsis: The example API, re-exported.

.. cython:automodule:: api
   :members:
   :member-order: bysource
   :synopsis: The example API, re-exported.

Public Module Names
-------------------

Packages often implement their API in a private module and import it into the public
one. ``_palette`` is such a module; ``conf.py`` maps it to its public name:

.. code-block:: python

   cython_module_aliases = {"_palette": "palette"}

.. literalinclude:: example/_palette.pyx
   :language: cython

``autocython`` still takes the module with the sources, but documents its objects under
``palette``: the module :cython:mod:`palette`, the type :cython:type:`palette.Color`, and
the function :cython:func:`palette.mix`. The private names still resolve to the same
objects: :cython:func:`_palette.mix` links to ``palette.mix``.

.. code-block:: rst

   .. autocython:: _palette
      :members:
      :undoc-members:

.. autocython:: _palette
   :members:
   :undoc-members:

Single-Object Directives
------------------------

``cython:autoclass``, ``cython:automethod``, and ``cython:autofunction`` document one
declaration each, so a page can place them where its text needs them. They are shown on a
second module, ``shapes``, because each target may be documented only once: the
``autocython`` output above already owns every ``geometry`` target. Its ``.pxd`` declares
the Cython API:

.. literalinclude:: example/shapes.pxd
   :language: cython

and its ``.pyx`` implements it and adds a Python class:

.. literalinclude:: example/shapes.pyx
   :language: cython

A module-level function, by its qualified name:

.. code-block:: rst

   .. cython:autofunction:: shapes.scale

.. cython:autofunction:: shapes.scale

An extension type without ``:members:`` renders only the class, so the ``radius`` field
is left out:

.. code-block:: rst

   .. cython:autoclass:: shapes.Circle

.. cython:autoclass:: shapes.Circle

One method, named relative to the module given by ``:module:``:

.. code-block:: rst

   .. cython:automethod:: Circle.area
      :module: shapes

.. cython:automethod:: Circle.area
   :module: shapes

A Python class with ``:members:`` adds its public methods. ``_redraw`` is missing because
underscore-prefixed members are private by default:

.. code-block:: rst

   .. cython:autoclass:: shapes.Canvas
      :members:

.. cython:autoclass:: shapes.Canvas
   :members:

An extension type derived from ``geometry.Point``, which ``shapes`` cimports.
``:show-inheritance:`` adds the ``Bases`` line, which links to the ``geometry`` output
above, and ``:inherited-members:`` adds ``norm``, inherited from ``geometry.Point`` with
its docstring. The signature shows the constructor parameters of the inherited
``__init__``:

.. code-block:: rst

   .. cython:autoclass:: shapes.Marker
      :members:
      :show-inheritance:
      :inherited-members:

.. cython:autoclass:: shapes.Marker
   :members:
   :show-inheritance:
   :inherited-members:

``:no-value:`` hides the value, as in autodoc:

.. code-block:: rst

   .. cython:autoattribute:: records.Unit.SECOND
      :no-value:
      :no-index:

.. cython:autoattribute:: records.Unit.SECOND
   :no-value:
   :no-index:

These targets work with the same roles as the ``autocython`` output: the source of
:cython:func:`shapes.Circle.area` is ``:cython:func:`shapes.Circle.area```.

Python Data
-----------

Another module, ``settings``, holds plain Python data: module variables, an enum, and a
class with a class attribute and an instance attribute.

.. literalinclude:: example/settings.pyx
   :language: cython

As in autodoc, a variable or attribute is documented by a ``#:`` comment or by a
docstring right after the assignment. Values are shown as written in the source. A value
that names a documented object links to it: ``DEFAULT_MODE`` links to ``Mode.FAST``.
``_CACHE`` is private, and ``scratch`` has no comment, so neither is rendered:

.. code-block:: rst

   .. cython:automodule:: settings
      :members:
      :member-order: bysource

.. cython:automodule:: settings
   :members:
   :member-order: bysource

The variables and attributes link like any other declaration:
:cython:data:`settings.DEFAULT_TIMEOUT`, :cython:attr:`settings.Options.retries`.

Method Kinds and Decorators
---------------------------

The ``plugins`` module has static, class and abstract methods, a final class, a final
``cdef`` method, and a decorator:

.. literalinclude:: example/plugins.pyx
   :language: cython

Signatures show the kind of each method, as the Python domain does. Methods leave out
their ``self`` or ``cls`` parameter, as autodoc does; static methods keep their first
parameter.
``register`` is documented as a decorator with ``cython:autodecorator``:

.. code-block:: rst

   .. cython:automodule:: plugins
      :members:
      :member-order: bysource
      :exclude-members: register

   .. cython:autodecorator:: plugins.register

.. cython:automodule:: plugins
   :members:
   :member-order: bysource
   :exclude-members: register

.. cython:autodecorator:: plugins.register

Link to a decorator with ``:cython:deco:``: :cython:deco:`plugins.register`.

Fused Types, Overloads, and Type Comments
-----------------------------------------

The ``measure`` module has a fused type, a function that uses it, overloaded signatures,
and a type comment:

.. literalinclude:: example/measure.pyx
   :language: cython

A fused function is documented once, with its fused signature; ``number`` itself is
documented with its member types. ``parse`` shows its two ``typing.overload``
signatures, and ``ratio`` takes its types from its ``# type:`` comment:

.. code-block:: rst

   .. cython:automodule:: measure
      :members:
      :member-order: bysource

.. cython:automodule:: measure
   :members:
   :member-order: bysource

The ``any`` role finds Cython objects too: :any:`measure.clamp`.

Summary Tables
--------------

``cython:autosummary`` lists declarations in a table with their signature and the first
sentence of their docstring. Nothing is imported: names are resolved in the Cython
sources, like everything else on this page. A table links to the targets that the
directives above register, so it adds none of its own:

.. code-block:: rst

   .. cython:autosummary::

      geometry.distance
      geometry.centroid
      geometry.Point
      geometry.Polygon

.. cython:autosummary::

   geometry.distance
   geometry.centroid
   geometry.Point
   geometry.Polygon

With ``:toctree:``, the extension also writes one page per name before the sources are
read, as ``sphinx.ext.autosummary`` does with ``autosummary_generate``, and adds those
pages to a hidden table of contents. The ``catalog`` module below is documented only by
these generated pages: each name in the table links to its own page.

.. literalinclude:: example/catalog.pyx
   :language: cython

.. code-block:: rst

   .. cython:autosummary::
      :toctree: generated

      catalog
      catalog.Item
      catalog.lookup
      catalog.CatalogError

.. cython:autosummary::
   :toctree: generated

   catalog
   catalog.Item
   catalog.lookup
   catalog.CatalogError

The pages are written to ``docs/generated/``, next to this page, from the packaged
templates; ``templates_path`` and the ``:template:`` option replace them.

Changing the Output
-------------------

Directive options change what this page would show; see :doc:`using-autocython` for the
full description:

- ``:members: distance, Point`` would render only ``distance`` and ``Point`` with its
  members.
- ``:private-members:`` would add ``_clamp``.
- ``:signature-style: short`` would display ``distance`` instead of ``geometry.distance``
  in signatures, while the link targets stay fully qualified.

Document each declaration once: a second ``autocython`` call for ``geometry``, or a
single-object directive for one of its declarations, would register the same targets
again, and Sphinx would warn about duplicates. That is why ``shapes`` is documented only
by the single-object directives.

See Also
--------

- :doc:`using-autocython` — directive options and cross-reference roles
- :doc:`configuration` — source roots, include directories, and pairing
- :doc:`diagnostics` — warnings, errors, and incremental rebuilds
