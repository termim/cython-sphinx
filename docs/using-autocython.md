[← Previous Page](configuration.md) · [Back to README](../README.md) ·
[Next Page →](events.md)

# Using `autocython`

## Supported Declarations

The parser-backed directive documents Cython `cdef` and `cpdef` functions, extension
types, and fields. It also documents module-level Python `def` functions, Python classes
and their methods, and Python `def` methods declared inside `cdef` classes in `.pyx`
sources. It runs Cython's parser and analysis stages on the source files and stops before
C code generation. The module is never imported, and no `.c` files are written.

`autocython` works like autodoc's `automodule`. Without options it renders only the
module docstring; `:members:` adds the documented public members:

```rst
.. autocython:: package.geometry
   :members:
```

The module docstring comes from the `.pyx`, or from the `.pxd` when the `.pyx` has none.
It is rendered before the members. A module without a docstring and without `:members:`
renders nothing and produces no warning.

## Member Selection

The member options have the same names, values, and rules as autodoc's options:

| Option              | Value                                      | Effect                                                     |
| ------------------- | ------------------------------------------ | ---------------------------------------------------------- |
| `:members:`         | Empty, `*`, or comma-separated names       | Empty or `*` selects every member; names select only those |
| `:undoc-members:`   | Flag                                       | Also render members without a docstring                    |
| `:private-members:` | Flag, or comma-separated names             | Render `_private` members: all, or only the named ones     |
| `:special-members:` | Flag, or comma-separated names             | Render `__special__` members: all, or only the named ones  |
| `:exclude-members:` | Comma-separated names                      | Never render these members                                 |
| `:member-order:`    | `alphabetical`, `bysource`, or `groupwise` | Order of the members; see Member Order below               |
| `:extern-members:`  | Flag                                       | Render declarations marked `extern` (Cython only)          |

```rst
.. autocython:: package.geometry
   :members: distance, Point
   :undoc-members:
```

Each member is checked by these rules, in order, as autodoc's `automodule` does:

1. A name in `:exclude-members:` is skipped.
2. A declaration marked `extern` is skipped unless `:extern-members:` is given.
3. A member named in `:members:` is rendered when it is documented.
4. A `__special__` name is rendered when `:special-members:` selects it and it is
   documented.
5. A `_private` name is rendered when `:private-members:` selects it and it is
   documented.
6. Any other member is rendered when it is documented.

A member is documented when its docstring has text besides `:meta:` fields, or when
`:undoc-members:` is given. A `:meta private:` field in a docstring makes a public name
private, and `:meta public:` makes a `_private` name public. The `:meta:` fields
themselves are not rendered.

A class named in `:members:` brings its members, which follow rules 1, 2, and 4-6. The
members of a class that is not rendered are not rendered either.
[Events and Extensions](events.md) describes how an extension can change these
decisions.

## Member Order

Members are sorted at each level: module members first, then each class's members
directly after the class.

| `:member-order:` | Order                                                                 |
| ---------------- | --------------------------------------------------------------------- |
| `alphabetical`   | By name (the default)                                                 |
| `bysource`       | In source order                                                       |
| `groupwise`      | Classes, then functions, then methods, then fields; by name in groups |

Without `:member-order:`, the order is `autodoc_member_order` when autodoc is loaded and
`cython_inherit_autodoc_defaults` is `True`, otherwise `alphabetical`; see
[Configuration](configuration.md).

## Default Options

Options that a page does not give can come from `autodoc_default_options` and
`cython_default_options` in `conf.py`, exactly as the Sphinx documentation describes for
autodoc:

- A directive's own value overrides the default.
- `:members: +name` adds `name` to a default list of names.
- `:no-members:` (and `:no-<option>:` for every option above) cancels the default.

[Configuration](configuration.md) lists the settings.

## Directive Content

Text inside the directive is parsed as reStructuredText and rendered after the module
docstring, before the members:

```rst
.. autocython:: package.geometry
   :members:

   Everything here is read as reStructuredText, also in a Markdown page.
```

## Index Entries

`:no-index:` renders the declarations without cross-reference targets or index entries,
for example when a module is shown twice. `:no-index-entry:` keeps the targets and omits
only the index entries. `:noindex:` is accepted as an alias of `:no-index:`.

## Markdown (MyST) Pages

With [MyST](https://myst-parser.readthedocs.io/) enabled, use the directive in a Markdown
page as a fenced block, with options as `:name:` lines:

````md
```{autocython} package.geometry
:members: distance, Point
```
````

The rendered declarations, targets, and cross-references are the same as in a
reStructuredText page. Docstrings and directive content are always read as
reStructuredText, also in Markdown pages.

## Signature Display

By default, declaration signatures display fully qualified names. Set the global
`cython_signature_style` configuration value to `"short"` to omit the module path.
Module-level declarations show their own names, while members retain their class name (for
example, `Connection.close`).

Override the global style for an individual directive with `:signature-style:`:

```rst
.. autocython:: package.geometry
   :members:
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

`cython:autoclass` renders only the class unless `:members:` is given, like autodoc's
`autoclass`. With `:members:` it adds the class's direct members, chosen by the Member
Selection rules above; it accepts the same member options and
defaults as `autocython`. The named target itself is always rendered, even when it is
private, undocumented, or `extern`.

All three accept `:signature-style:`, `:no-index:`, `:no-index-entry:`, and directive
content, which is rendered inside the documented object after its docstring. They report
diagnostics and rebuild with their sources exactly as `autocython` does. In a MyST page,
write them as fenced blocks:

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
   :members:
```

`automodule` documents the runtime-visible Python API. `autocython` reads the configured
`.pxd`/`.pyx` sources and never imports the module. The single-object directives are
separate from autodoc's `autoclass`, `automethod`, and `autofunction`, and can be used on
the same page. Extensions that handle autodoc's events, such as napoleon, also apply to
Cython declarations; see [Events and Extensions](events.md).

## See Also

- [Configuration](configuration.md) — source paths, default options, and display
- [Events and Extensions](events.md) — change docstrings and member selection
- [Diagnostics](diagnostics.md) — warnings, errors, and incremental rebuilds
