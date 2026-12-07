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

## Single-Object Directives

`autocython` documents a whole module in one place. To document one declaration where the
text needs it, use the single-object directives of the `cython` domain:

```rst
.. cython:autofunction:: package.geometry.distance

.. cython:autoclass:: package.geometry.Point
   :members: x, norm

.. cython:automethod:: package.geometry.Point.norm
```

- `cython:autofunction` documents one module-level function.
- `cython:automethod` documents one method of an extension type or Python class.
- `cython:autoclass` documents one extension type or Python class.

The argument is the exact dotted name of the declaration. The extension finds the module
as the longest leading part of the name that has a `.pxd` or `.pyx` source. Name the
module explicitly with `:module:`; the argument may then be relative to it:

```rst
.. cython:automethod:: Point.norm
   :module: package.geometry
```

Unlike `autocython`, `cython:autoclass` renders only the class unless `:members:` is
given. `:members:` with no value, or `*`, adds every eligible direct member; a
comma-separated list adds only those members. `:private-members:` and `:extern-members:`
add underscore-prefixed and `extern` members. The named target itself is always rendered,
even when it is private or `extern`.

All three accept `:signature-style:`, report diagnostics, and rebuild with their sources
exactly as `autocython` does. In a MyST page, write them as fenced blocks:

````md
```{cython:autoclass} package.geometry.Point
:members:
```
````

A missing target or a target of the wrong kind, such as a field given to
`cython:automethod`, produces one warning at the directive, and nothing is rendered. Each
declaration can be documented once; do not combine a single-object directive with an
`autocython` call that already renders the same declaration. The
[Live Example](example.rst) shows all three directives.

## Use with Sphinx autodoc

Keep autodoc for Python objects that can be imported. Add `autocython` for the Cython
declaration surface; the two directives may document the same module:

```rst
.. automodule:: package.geometry
   :members:

.. autocython:: package.geometry
```

`automodule` documents the runtime-visible Python API. `autocython` reads the configured
`.pxd`/`.pyx` sources and does not replace or customize autodoc. The same holds for the
single-object directives: `cython:autoclass` and autodoc's `autoclass` are separate
directives and can be used on the same page.

## See Also

- [Getting Started](getting-started.md) — install and enable the extension
- [Configuration](configuration.md) — source paths and signature display
- [Diagnostics](diagnostics.md) — warnings, errors, and incremental rebuilds
