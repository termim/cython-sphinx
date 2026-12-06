[← Previous Page](configuration.md) · [Back to README](../README.md) ·
[Next Page →](example.rst)

# Using `autocython`

## Supported Declarations

The parser-backed directive documents Cython `cdef` and `cpdef` functions, extension
types, and fields. It also documents module-level Python `def` functions, Python classes
and their methods, and Python `def` methods declared inside `cdef` classes in `.pyx`
sources. It runs Cython's parser and analysis stages on the source files and stops before
C code generation. The module is never imported, and no `.c` files are written.

```rst
.. autocython:: package.geometry
```

This emits all eligible declarations from the resolved source. Use `:members:` to select
comma-separated names; a selected extension type or Python class includes its documentable
members. `*` selects all declarations:

```rst
.. autocython:: package.geometry
   :members: distance, Point
```

## Markdown (MyST) Pages

With [MyST](https://myst-parser.readthedocs.io/) enabled, use the directive in a Markdown
page as a fenced block, with options as `:name:` lines:

````md
```{autocython} package.geometry
:members: distance, Point
```
````

The rendered declarations, targets, and cross-references are the same as in a
reStructuredText page. Docstrings are always read as reStructuredText, also in Markdown
pages.

## Visibility

By default, underscore-prefixed names and declarations marked `extern` are excluded. The
two options are independent:

```rst
.. autocython:: package.geometry
   :private-members:
   :extern-members:
```

Use only the option needed for a page. Enabling one does not enable the other.

## Signature Display

By default, declaration signatures display fully qualified names. Set the global
`cython_signature_style` configuration value to `"short"` to omit the module path.
Module-level declarations show their own names, while members retain their class name (for
example, `Connection.close`).

Override the global style for an individual directive with `:signature-style:`:

```rst
.. autocython:: package.geometry
   :signature-style: short
```

Use `qualified` or `short` for the global setting or directive option. Short display
changes only the visible label: declarations keep fully qualified targets, and
cross-references should continue to use names such as `package.geometry.Point.distance`.

## Cross-References

The `cython` domain provides function, Python class, extension type, and field targets.
Link to fully qualified names with these roles:

```rst
See :cython:func:`package.geometry.distance`,
:cython:class:`package.geometry.Shape`,
:cython:type:`package.geometry.Point`, and
:cython:field:`package.geometry.Point.x`.
```

Duplicate targets and unresolved or ambiguous references produce Sphinx warnings.

## Use with Sphinx autodoc

Keep autodoc for Python objects that can be imported. Add `autocython` for the Cython
declaration surface; the two directives may document the same module:

```rst
.. automodule:: package.geometry
   :members:

.. autocython:: package.geometry
```

`automodule` documents the runtime-visible Python API. `autocython` reads the configured
`.pxd`/`.pyx` sources and does not replace or customize autodoc.

## See Also

- [Getting Started](getting-started.md) — install and enable the extension
- [Configuration](configuration.md) — source paths and signature display
- [Diagnostics](diagnostics.md) — warnings, errors, and incremental rebuilds
