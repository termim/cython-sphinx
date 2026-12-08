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

Members are sorted at each level: the module's members, and inside each class, that
class's members.

| `:member-order:` | Order                                                                 |
| ---------------- | --------------------------------------------------------------------- |
| `alphabetical`   | By name (the default)                                                 |
| `bysource`       | In source order                                                       |
| `groupwise`      | Classes, then functions, then methods, then fields; by name in groups |

Without `:member-order:`, the order is `autodoc_member_order` when autodoc is loaded and
`cython_inherit_autodoc_defaults` is `True`, otherwise `alphabetical`; see
[Configuration](configuration.md).

## Classes and Inheritance

The members of a class are rendered inside the class, after the class docstring and the
directive content, as autodoc does. Their targets keep their fully qualified names. A
method documented on its own with `cython:automethod` stays at the top level; it may be
a method the class inherits from a Cython base (`package.shapes.Circle.area`).

### Bases

`:show-inheritance:` starts each rendered class with a `Bases:` line:

| Base                                                     | Shown as                                                       |
| -------------------------------------------------------- | -------------------------------------------------------------- |
| Extension type or Python class found on the source paths | `:cython:base:` link; plain text when it is documented nowhere |
| Any other base, such as `Exception`                      | `:py:class:` reference, by its written name                    |
| No base in the class statement                           | `object`                                                       |

A base that is found but not documented on any page, such as a private `_Base`, is
shown as its qualified name without a link and without a warning, like autodoc's
`:py:class:` references.

The list goes through the `cython-process-bases` event before it is rendered; see
[Events and Extensions](events.md).

A base is found in the same module, or in the module it was cimported from. That module
is looked up in the source roots, then in the include directories, and parsed for its
docstrings and `def` methods; its sources become dependencies of the page. Bases are
looked up only for classes that can be rendered: a private class without
`:private-members:`, for example, causes no parsing.

### Inherited Members

`:inherited-members:` also renders the members a class inherits from its Cython bases,
under the class (`package.shapes.Circle.area`), with the base's signature, docstring,
and source location. A member defined in the class itself overrides a base member of
the same name. The value follows autodoc:

| Value                   | Inherited members left out                             |
| ----------------------- | ------------------------------------------------------ |
| No value                | Those of `object`                                      |
| `None`                  | None                                                   |
| Comma-separated classes | Those of the named classes, by short or qualified name |

A member is left out when a named class comes at or before the class that defines the
member in the method resolution order. The order is Python's C3 order over the bases
that were found; other bases have no bases of their own in it. With
`:member-order: bysource`, a class's own members come first, then inherited members in
base order.

The members of a base that is not a Cython class on the source paths cannot be read.
With `:inherited-members:`, such a base produces one warning per rendered class, naming
every base concerned, unless the option's value excludes it. Classes that are not
rendered, because of the member rules or a `cython-skip-member` handler, do not warn.
`object` never warns, and without `:inherited-members:` such bases are skipped
silently.

### Docstring Inheritance

A class or member with no docstring, or a blank one, takes the docstring of the same
member in the first base class, in method resolution order, that documents it. A class
takes the first documented base's class docstring. Set `cython_inherit_docstrings =
False` to turn this off; see [Configuration](configuration.md). Markup problems in an
inherited docstring are reported at its line in the base's source. The member rules use
the inherited docstring, including its `:meta:` fields, so a `_Private` class without a
docstring is public when its base's docstring has `:meta public:`.

### Class Signature

The class signature shows the constructor's parameters without the first one (`self`
or `cls`, typed or not): `cdef class package.shapes.Box(width, height=1)`.

| Class kind     | Constructor, first found     |
| -------------- | ---------------------------- |
| Python class   | `__new__`, then `__init__`   |
| Extension type | `__init__`, then `__cinit__` |

Cython does not allow `__new__` in a `cdef class`, and extension types often take their
arguments in `__cinit__`. A constructor inherited from a base counts. A class without a
constructor shows no parameter list. With `cython_class_signature = "separated"`, the
class signature has no parameters, and `__init__`, `__new__`, and `__cinit__` are added
to `:special-members:`, so a documented constructor is rendered as a member.

### Class Docstring

`cython:autoclass` takes `:class-doc-from:`; other classes use `cython_class_content`:

| Value   | Docstring                                                                                    |
| ------- | -------------------------------------------------------------------------------------------- |
| `class` | The class docstring (the default)                                                            |
| `init`  | The `__init__` docstring, else `__new__`, else `__cinit__`; without any, the class docstring |
| `both`  | The class docstring, a blank line, then the `init` docstring                                 |

`__cinit__` is used only for extension types. `autocython` does not accept
`:class-doc-from:`, as autodoc's `automodule` does not.

### Docstring Signatures

Leading docstring lines that look like a signature of the function or method itself,
such as the ones Cython's `embedsignature` directive writes, replace the declared
signature and are removed from the docstring. Several such lines give several
signatures, as for overloads:

```cython
cpdef double area(self):
    """area(self) -> double

    Return the area."""
```

The rendered signature keeps the declaration's keyword and qualified name:
`cpdef package.shapes.Shape.area(self) -> double`. Its target does not change. A line
naming another object, or without parentheses, is left in the docstring. Set
`cython_docstring_signature = False` to keep docstrings as written.

A class docstring works the same way, as in autodoc: a leading line naming the class,
`__init__`, or one of its bases, such as the `Box(width, height=1)` line that
`embedsignature` writes, becomes the class signature in place of the constructor
parameters, and a `-> None` return annotation is dropped. With
`cython_class_signature = "separated"` the class shows no signature, and the line stays
in the docstring.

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
Selection rules above, and with `:inherited-members:` also its inherited members. It
accepts the same member options and defaults as `autocython`, plus `:class-doc-from:`;
see Classes and Inheritance. The named target itself is always rendered, even when it is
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
