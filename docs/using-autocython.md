[← Previous Page](configuration.md) · [Back to README](../README.md) ·
[Next Page →](events.md)

# Using `autocython`

## Supported Declarations

The parser-backed directive runs Cython's parser and analysis stages on the source files
and stops before C code generation. The module is never imported, and no `.c` files are
written. It documents these declarations:

| Declaration                                                                 | Domain object type                 |
| --------------------------------------------------------------------------- | ---------------------------------- |
| `cdef`, `cpdef`, and Python `def` functions and methods                     | `cython:function`                  |
| Extension types (`cdef class`)                                              | `cython:type`                      |
| Python classes                                                              | `cython:class`                     |
| Exception classes (Python classes and `cdef class`)                         | `cython:exception`                 |
| Fields of extension types, structs, and unions                              | `cython:field`                     |
| Python class attributes, `Enum` members, and documented instance attributes | `cython:field`                     |
| Properties of extension types and Python classes                            | `cython:property`                  |
| Module-level `cdef` variables                                               | `cython:data`                      |
| Module-level Python variables                                               | `cython:data`                      |
| Structs and unions                                                          | `cython:struct`, `cython:union`    |
| Enums and their values                                                      | `cython:enum`, `cython:enumerator` |
| `ctypedef` types and `ctypedef fused` types                                 | `cython:ctypedef`                  |

Python functions, classes, and data (module variables and class and instance attributes)
come from the `.pyx`, even when the module has a `.pxd`. When a module has a `.pxd`, it is
the module's C API. A declaration that appears only in the `.pyx` is documented when
Python code can see it, as `import` would:

- `def` functions, Python classes, exceptions, and Python data;
- `cdef class` types, `cpdef` functions, and `cpdef enum` types with their values;
- in such a class: `def` and `cpdef` methods, properties, class attributes, and
  `cdef public` and `cdef readonly` fields.

The other `.pyx`-only declarations are private to the module and are not documented:
`cdef` functions (also `cdef public` ones, which are exported to C, not to Python),
`cdef` methods, plain `cdef` fields, `cdef` variables, structs, unions, `cdef enum`
types, and ctypedefs. The values of an anonymous `cpdef enum:` that appears only in
the `.pyx` are not documented either, because they cannot be told apart from those of
an anonymous `cdef enum:`; declare it in the `.pxd` to document them.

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

| Option                | Value                                      | Effect                                                     |
| --------------------- | ------------------------------------------ | ---------------------------------------------------------- |
| `:members:`           | Empty, `*`, or comma-separated names       | Empty or `*` selects every member; names select only those |
| `:undoc-members:`     | Flag                                       | Also render members without a docstring                    |
| `:private-members:`   | Flag, or comma-separated names             | Render `_private` members: all, or only the named ones     |
| `:special-members:`   | Flag, or comma-separated names             | Render `__special__` members: all, or only the named ones  |
| `:exclude-members:`   | Comma-separated names                      | Never render these members                                 |
| `:member-order:`      | `alphabetical`, `bysource`, or `groupwise` | Order of the members; see Member Order below               |
| `:extern-members:`    | Flag                                       | Render declarations marked `extern` (Cython only)          |
| `:ignore-module-all:` | Flag                                       | Ignore the module's `__all__`; see Module `__all__` below  |
| `:imported-members:`  | Flag                                       | Also render imported names; see Imported Names below       |

```rst
.. autocython:: package.geometry
   :members: distance, Point
   :undoc-members:
```

Each member is checked by these rules, in order, as autodoc's `automodule` does:

1. A Python-visible module member that the module's `__all__` does not list is skipped,
   when `:members:` selects every member (see Module `__all__` below).
2. A name in `:exclude-members:` is skipped.
3. A declaration marked `extern` is skipped unless `:extern-members:` is given.
4. A member named in `:members:` is rendered when it is documented.
5. A `__special__` name is rendered when `:special-members:` selects it and it is
   documented.
6. A `_private` name is rendered when `:private-members:` selects it and it is
   documented.
7. Any other member is rendered when it is documented.

A member is documented when its docstring has text besides `:meta:` fields, or when
`:undoc-members:` is given. A `:meta private:` field in a docstring makes a public name
private, and `:meta public:` makes a `_private` name public. The `:meta:` fields
themselves are not rendered.

A class named in `:members:` brings its members, which follow rules 2, 3, and 5-7. The
members of a class that is not rendered are not rendered either.
[Events and Extensions](events.md) describes how an extension can change these
decisions.

### Module `__all__`

When a module assigns `__all__` once, to a literal list or tuple of strings, `:members:`
renders only the Python-visible members it lists, as autodoc does: `def` and `cpdef`
functions, classes, extension types, exceptions, `cpdef enum`s, and Python module
variables. C-level
declarations (`cdef` functions and variables, structs, unions, `cdef enum`s, and
ctypedefs) cannot be imported from Python, so `__all__` does not apply to them.

- A name in `__all__` still follows the other rules: a `_private` name also needs
  `:private-members:`. Names in `__all__` that the module does not define or import are
  ignored.
- `:members: name` selects by name and ignores `__all__` for the selection.
- `:ignore-module-all:` documents the members as if there were no `__all__`.
- A member skipped for `__all__` reaches `cython-skip-member` handlers with `skip` set to
  `True`, so a handler can still render it; see [Events and Extensions](events.md).
- An `__all__` that is built in any other way (`+=`, `.append()`, a call) cannot be read
  without running the module: it produces one warning at its line and is ignored.

Modules that define `__all__` therefore render fewer members than before this was
supported; add `:ignore-module-all:` to keep the earlier output.

### Imported Names

`:imported-members:` also renders the names a module binds with `from m import X` or
`from m cimport X`, including `as` names, relative imports, and names that `m` itself
re-exports. An imported name is also rendered when `__all__` lists it, or when
`:members:` names it. It is documented under the importing module, such as
`package.api.Point`, with its members, read from the module that defines it.

Only Cython modules found on the configured source paths are read, as for base classes;
names from Cython's bundled `.pxd` files (`libc`, `cpython`, ...) and from plain Python
modules are not documented.
`import m` binds a module and adds no member. A declaration of the module itself wins
over an imported name of the same name. The defining modules' sources become rebuild
dependencies of the page.

## Member Order

Members are sorted at each level: the module's members, and inside each class, that
class's members. The fields of a struct or union and the values of an enum are part of
their type's definition and always keep their source order.

| `:member-order:` | Order                                                |
| ---------------- | ---------------------------------------------------- |
| `alphabetical`   | By name (the default)                                |
| `bysource`       | In source order; members listed in `__all__` first   |
| `groupwise`      | By group, then by name inside each group (see below) |

With `bysource`, the module members that `__all__` lists come first, in the order of
`__all__`, as in autodoc; the others follow in source order.

The `groupwise` groups follow autodoc: exceptions; classes and C types (structs, unions,
enums, and ctypedefs); functions; module data (variables and values of anonymous enums);
methods; and attributes (fields, properties, and enum values).

Without `:member-order:`, the order is `autodoc_member_order` when autodoc is loaded and
`cython_inherit_autodoc_defaults` is `True`, otherwise `alphabetical`; see
[Configuration](configuration.md).

## Doc Comments

Cython keeps no docstrings for most C declarations. Document them with `#:` comments, as
autodoc does for module attributes:

```cython
#: Largest number of samples one series holds.
cdef int MAX_SAMPLES

cdef struct Sample:
    double value  #: The measured value.
    long time  #: Seconds since the epoch.
```

- A comment is a block of `#:` lines directly above the declaration, or a trailing `#:`
  on the declaration's own line. A trailing comment wins over a block above it.
- A blank line or a plain `#` comment between the block and the declaration breaks the
  link.
- A docstring wins over a comment. Enums and `cdef class` attributes may have a string
  docstring after the declaration.
- Comments apply to module variables, structs, unions, enums, enum values, ctypedefs, and
  fields.

### Python Data

Python module variables, class attributes, and instance attributes are documented as in
autodoc, by a `#:` comment or by a string right after the assignment:

```cython
#: Seconds to wait for a reply.
DEFAULT_TIMEOUT: float = 30.0

LEVELS = ("debug", "info", "error")
"""Log levels, from the most to the least verbose."""

class Options:
    retries = 3  #: Attempts before giving up.

    def __init__(self, name):
        #: Name shown in log messages.
        self.name: str = name
```

This renders `DEFAULT_TIMEOUT: float = 30.0`, `LEVELS = ("debug", "info", "error")`,
`Options.retries = 3`, and `Options.name: str`. The source file is read, never imported:

- The value is the right-hand side as written in the source. The annotation is the
  variable's type.
- A docstring right after the assignment wins over a `#:` comment. A trailing `#:` on
  the last line of a multi-line assignment documents it too.
- Instance attributes are the attributes that `__init__` assigns to its first argument.
  Only documented ones are shown, as in autodoc; they are shown without a value.
- A name bound more than once in the same scope is shown once, at its first binding,
  without a value. A name bound by tuple unpacking (`a, b = 1, 2`) has no value.
- Names bound by `import`, `def`, `class`, or `cdef` are not data, and `__all__` is never
  documented.
- Assignments in the body of a `def`, `cdef`, or `cpdef` function or method are local
  variables, not data. Only the `__init__` of a Python class is read, for its instance
  attributes.
- An annotation without a value (`x: int`) is not documented: Cython drops it before the
  extension can read it.
- Undocumented, private, and special names follow the Member Selection rules, like
  functions.

## C Types

Structs, unions, enums, and ctypedefs are module members like functions and classes.
Their fields and enum values always render with them: the visibility options do not
filter them, but `:exclude-members:` and `cython-skip-member` handlers do. Each field and
value shows its type or value (`double Sample.value`, `Unit.METRE = 1`). Types are spelled
as in the source: `cdef tuple names` shows `tuple names`, and an untyped `cdef` attribute
shows `object`; the same holds for module-level `cdef` variables and `cdef class`
attributes.

The values of an anonymous `cdef enum:` have no enclosing type, so they are module
members (`cython:enumerator` targets named `module.VALUE`, which `cython:data` also links
to). C++ `cpdef enum class`
declarations are not supported and are skipped.

### Fused Functions and Types

A fused function is documented once, with the signature written in the source; the
specializations Cython generates for each member type (`clamp[int]`) and the dispatcher
of a `cpdef` function are not documented. A `ctypedef fused` type is a `cython:ctypedef`
target, and its member types follow its name:

```text
ctypedef fused package.measure.number (int, double)
cpdef number package.measure.clamp(number value, number low, number high)
```

A `#:` comment before the `ctypedef fused` line is its docstring.

## Properties and Exceptions

Properties render as `cython:property` with the getter's docstring and return
annotation. The parser detects:

- `@property` getters, with their `.getter`, `.setter` and `.deleter` accessors (one
  property);
- an accessor under a new name, such as `@a.setter` on `def b`, which defines a second
  property `b`;
- the legacy `property name:` block of a `cdef class`;
- `functools.cached_property`, also when imported under another name.

An assignment such as `x = property(f)` is not detected. `cdef public` and `cdef
readonly` attributes stay fields.

A class that derives from an exception renders as `cython:exception`, as autodoc
documents it, whether it is a Python class or a `cdef class`. The bases recognized are
builtin exceptions (also spelled `builtins.KeyError`, or through a module-level alias such
as `Error = KeyError`), exception classes of the same module (also nested ones, such as
`Outer.Error`), and cimported `cdef class` types that derive from an exception. A module
name that shadows a builtin, such as a class `Warning`, is not the builtin. A base
imported from another Python module is not resolved, so its subclasses stay classes.
Link to an exception with `cython:exc` (or `cython:class`, as for any class); like
autodoc's `py:class` and `py:exc`, `cython:type` does not resolve an exception, even one
declared with `cdef class`.

## Method Kinds

Signatures show a method's kind and a class's finality before the signature, as the
Python domain does:

```text
static def package.Plugin.describe()
classmethod def package.Plugin.create()
abstractmethod def package.Plugin.run(data)
final cdef long package.Counter.add(long count)
abstract property package.Plugin.name
final class package.Upper
```

| Prefix           | On                                       | Comes from                                                         |
| ---------------- | ---------------------------------------- | ------------------------------------------------------------------ |
| `static`         | Methods                                  | `@staticmethod`                                                    |
| `classmethod`    | Methods                                  | `@classmethod`                                                     |
| `abstractmethod` | Methods                                  | `@abc.abstractmethod`                                              |
| `abstract`       | Python properties                        | `@abc.abstractmethod` under `@property`                            |
| `final`          | Methods, classes, extension types        | `@typing.final` or `@typing_extensions.final`; `@cython.final`     |

- Decorators are found through imports and aliases (`from abc import abstractmethod as
  am`); nothing is imported.
- `@cython.final` marks a `cdef class` or a `cdef` method. Cython allows a final `cpdef`
  method only in a final class; a method of a final class is not marked itself, because
  the class carries the marker.
- `async def` keeps its keyword in the signature: `async def package.Client.fetch()`.
- Methods leave out their `self` or `cls` parameter, as autodoc does, also for `cdef`
  and `cpdef` methods (`cpdef double norm()`). A static method keeps its first parameter.
- The prefix is shown only; event handlers, link targets, and the inventory see the
  signature without it.

Hand-written directives take the same flags: `:final:`, `:abstractmethod:`,
`:classmethod:`, and `:staticmethod:`. A flag on an object type that does not take it
produces one warning and is ignored.

```rst
.. cython:function:: def package.Plugin.describe()
   :staticmethod:
```

## Module Targets and the Module Index

`autocython` and its alias `cython:automodule` start with a `cython:module` target for
the module, so `` :cython:mod:`package.geometry` `` links to it. The options
`:synopsis:`, `:platform:`, and `:deprecated:` describe the module in the Cython Module
Index:

```rst
.. cython:automodule:: package.geometry
   :members:
   :synopsis: Points and polygons.
```

A module may be documented by several `autocython` directives, on one page or on
several. The first directive for a module owns its target and index entry. A later one
adds no target; its `:synopsis:`, `:platform:`, and `:deprecated:` only fill in what the
first left empty. Write `cython:module` by hand to register a module without rendering
it. A hand-written `cython:module` takes the target over from an `autocython` directive
on any page; two hand-written ones for the same module warn `Duplicate Cython target ...
(module)`.

The index page is `cython-modindex`, like Python's `py-modindex`. Link to it with
`` {ref}`cython-modindex` `` in a MyST page or `` :ref:`cython-modindex` `` in
reStructuredText, or add `cython-modindex` to a toctree. It is not written when no module
is registered.

## Public Module Names

With `cython_module_aliases` (see [Configuration](configuration.md#public-module-names)),
a module is documented under its public name:

```python
cython_module_aliases = {"pymssql._pymssql": "pymssql"}
```

```rst
.. autocython:: pymssql._pymssql
   :members:
```

The directive takes the source module, which has the sources. Its objects are documented
as `pymssql.connect` and `pymssql.Connection`, and the module target is `pymssql`. A
public name there (`.. autocython:: pymssql`) is not found and warns, with a hint that
names the source modules. The Bases line, type links in signatures, event handlers and
`[source]` links all use the public names; the `[source]` page keeps the path of the
source file (`_cython_modules/pymssql/_pymssql.pyx`).

The source names are kept as aliases, like the Python domain's `:canonical:`. References
to either name resolve to the same object: `` :cython:func:`pymssql._pymssql.connect` ``
and `` :cython:func:`pymssql.connect` `` link to one target, and a short name such as
`` :cython:func:`connect` `` is not ambiguous between them. The aliases are written to
`objects.inv`, so intersphinx users of the old names still resolve them, but not to the
search index or the Cython Module Index, which lists only the public module.

The single-object directives accept both names: `cython:autofunction:: pymssql.connect`
and `cython:autofunction:: pymssql._pymssql.connect` render the same `pymssql.connect`.
When several source modules map to one public module, the one that declares the object
is used.

`cython:autosummary` finds names by either path too, and lists them under the public
name: a row written `pymssql._pymssql.connect` shows `pymssql.connect` and links to it.
Generated stub pages are named after the public name (`generated/pymssql.connect.rst`).
A module stub page for the public module documents the source module: its template gets
the `source_module` variable for `cython:automodule`. When two source modules of one
table share a public module, the stub page is written for the first only, with a
warning.

Every `cython:*` directive written by hand accepts the same alias as its `canonical`
option:

```rst
.. cython:function:: def pymssql.connect(server='.')
   :canonical: pymssql._pymssql.connect
```

A documented object with the alias's name replaces the alias without a warning.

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
`object` and other builtin types, such as `Exception` or `dict`, never warn, and
without `:inherited-members:` such bases are skipped silently.

### Docstring Inheritance

A class or member with no docstring, or a blank one, takes the docstring of the same
member in the first base class, in method resolution order, that documents it. A class
takes the first documented base's class docstring. Set `cython_inherit_docstrings =
False` to turn this off; see [Configuration](configuration.md). Markup problems in an
inherited docstring are reported at its line in the base's source. The member rules use
the inherited docstring, including its `:meta:` fields, so a `_Private` class without a
docstring is public when its base's docstring has `:meta public:`.

### Class Signature

The class signature shows the constructor's parameters without its `self` or `cls`,
as every method signature does: `cdef class package.shapes.Box(width, height=1)`.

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

The rendered signature keeps the declaration's keyword and qualified name, and the
line's parameters as written, `self` included:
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

### Signatures as Written

Signatures show each parameter's type, name, and default, and the `except`, `noexcept`,
and `nogil` clauses, as the source writes them, read from the function header:

```cython
cdef class Connection:
    cpdef bulk_copy(self, table_name, elements, column_ids=None, batch_size=1000):
        ...

cdef double scale(double value, double factor=1 << 3) except? -1.0 nogil:
    ...
```

is shown as `cpdef package.db.Connection.bulk_copy(table_name, elements,
column_ids=None, batch_size=1000)` and `cdef double package.db.scale(double value,
double factor=1 << 3) except? -1.0 nogil`.

- No `except` clause is added that the source does not write, and an untyped `cpdef`
  parameter or return value shows no type.
- A default is shown as written: `None`, `1 << 3`, `(1, 2)`, `dict()`, and string
  quotes stay as they are.
- `not None` and `or None` after a parameter are not shown.
- When both the `.pxd` and the `.pyx` declare a function, types and names come from the
  `.pxd`. A `.pxd` default written `=*` or `=?` shows the `.pyx` default, or `...` when
  there is no implementation, as for a `cdef extern` function.
- A C return type is separated from the name by a space, so a pointer return reads
  `cdef char * package.db.name(char *s)`.
- Methods leave out `self` and `cls` (see Method Kinds).
- A header that cannot be read keeps the spelling of Cython's analysed types.

### Type Hints

`cython_typehints` (or `autodoc_typehints`) moves types out of signatures, as autodoc
does; [Configuration](configuration.md) lists the modes. With `"description"`:

```text
cpdef double package.geometry.scale(double value, double factor)   # "signature"
cpdef package.geometry.scale(value, factor)                        # "description"
```

and the description gains `value (double)`, `factor (double)`, and `Return type: double`.
A type already given by a `:type:` or `:rtype:` field is kept. Variables, fields, and
properties keep their type in `"description"` mode, as in autodoc; only `"none"` removes
it. A signature read from the first docstring line is shown as written. Targets and
anchors do not change between modes, so links stay valid.

### Overloads and Type Comments

The `typing.overload` stubs of a function or method become its signature lines, in source
order; the implementation provides the docstring and the target, and is not shown as a
signature line of its own:

```python
@overload
def parse(text: str) -> float: ...
@overload
def parse(text: bytes) -> float: ...
def parse(text):
    """Read a number from ``text``."""
```

is shown as `def package.measure.parse(text: str) -> float` and
`def package.measure.parse(text: bytes) -> float`. With `cython_typehints = "none"`, the
implementation's signature is shown instead. `typing.overload` is recognized imported
(`@overload`) or qualified (`@typing.overload`), and so is `typing_extensions.overload`.

A `def` without annotations takes its types from a PEP 484 function type comment, on the
header line or alone on the next line:

```python
def ratio(part, whole):  # type: (float, float) -> float
    ...
```

is shown as `def package.measure.ratio(part: float, whole: float) -> float`. Annotations
win over a type comment; a method's comment may leave out `self` or `cls`, which the
signature does not show; a comment with
the wrong number of types gives only the return type; `# type: ignore` and malformed
comments are ignored.

### Type Aliases

`cython_type_aliases` (or `autodoc_type_aliases`) replaces names in Python annotations
with the text to show, in signatures and in description type fields:

```python
cython_type_aliases = {"Vector": "geometry.Vector"}
```

shows `def norm(v: Vector) -> float` as `def norm(v: geometry.Vector) -> float`. Only
whole names match (`Vector` in `list[Vector]`, not in `Vectors` or `geo.Vector`). The
Cython types of C declarations and of C-typed `def` parameters (`def f(int n)`) are not
Python annotations and are never replaced; parameter names and defaults keep their text.

Info fields (`:param:`, `:type:`, `:returns:`, `:rtype:`, `:raises:`) are grouped into
"Parameters", "Returns", "Return type", and "Raises" lists, as in the Python domain. Types
in these fields are plain text; types in the signature itself are links (see
[Links in Signatures](#links-in-signatures)).

## Cross-References

The `cython` domain provides a target for every documented declaration. Link to fully
qualified names with these roles:

```rst
See :cython:func:`package.geometry.distance`,
:cython:class:`package.geometry.Shape`,
:cython:type:`package.geometry.Point`, and
:cython:field:`package.geometry.Point.x`.
```

| Role                                                              | Links to                                               |
| ----------------------------------------------------------------- | ------------------------------------------------------ |
| `cython:mod`                                                      | Modules                                                |
| `cython:func`                                                     | Functions and methods                                  |
| `cython:class`                                                    | Python classes and exceptions                          |
| `cython:exc`                                                      | Exceptions                                             |
| `cython:deco`                                                     | Decorators (`cython:decorator` targets)                |
| `cython:type`                                                     | Extension types, structs, unions, enums, and ctypedefs |
| `cython:struct`, `cython:union`, `cython:enum`, `cython:ctypedef` | That C type only                                       |
| `cython:field`                                                    | Fields and Python class and instance attributes        |
| `cython:prop`                                                     | Properties                                             |
| `cython:attr`                                                     | Fields, Python attributes, and properties              |
| `cython:data`                                                     | Module variables, `cdef` and Python                    |
| `cython:enumerator`                                               | Enum values                                            |
| `cython:obj`                                                      | Any of the above; no warning when unresolved           |

`cython:func` does not find a function documented only as a decorator, as `py:func` does
not find a `py:decorator`; use `cython:deco` or `cython:obj`. Duplicate targets and
unresolved or ambiguous references produce Sphinx warnings.

Sphinx's `any` role, and `default_role = "any"`, find Cython objects too, by qualified
name or by a name ending the qualified name:

```rst
See :any:`package.geometry.Point`.
```

With `default_role = "any"` in `conf.py`, `` `package.geometry.Point` `` links the same
way.

When a name matches several objects, in the `cython` domain or in others, Sphinx warns
`more than one target found for 'any' cross-reference` and links the first one.

When source links are on (see [Source Links](configuration.md#source-links)), every
generated object also gets a `[source]` link to its highlighted source. Objects with
`:no-index:` get none, because they register no target, and neither do hand-written
`cython:*` directives, which have no source file. With `sphinx.ext.linkcode`, objects
also link to a hosted repository; see
[Links to a Hosted Repository](configuration.md#links-to-a-hosted-repository).

### Python Domain Roles

Objects that Python code can see are also registered in Sphinx's Python domain, so the
`py` roles find them: `:func:`, `:class:`, `:meth:`, `:attr:`, `:data:`, `:mod:`, and
`:exc:` (the default domain is `py`, so no prefix is needed). They are Python classes,
`cdef class` types and exceptions, `def` and `cpdef` functions and methods, properties,
Python data, the `public` and `readonly` attributes of a `cdef class`, and modules with a
`.pyx` file. Plain `cdef` functions, methods, variables and attributes, and C types with
their fields and values, stay in the `cython` domain only.

```rst
See :func:`package.geometry.distance` and :meth:`package.geometry.Shape.area`.
```

Both entries point at the same target, and `objects.inv` lists both, `cython:*` and
`py:*`, so other projects can link with either through `intersphinx`. A name the Python
domain already has, from a `py:*` directive or autodoc, is kept and not replaced. Python
modules also appear in Sphinx's Python Module Index; set `html_domain_indices` to leave
it out.

In a docstring of a documented Python module or class, short names resolve as inside
`py:module` and `py:class`: `:meth:`execute`` in a `Cursor` docstring finds
`package.Cursor.execute`. The module's name applies to the rest of the page, as after
`py:module`.

The `any` role finds such an object once, through the Python domain. A short name that
matches both a public name and its source name (see
[Public Module Names](#public-module-names)) is ambiguous for `any`, as for Python
objects with `:canonical:`; use the full name.

### Links in Signatures

In every `cython:*` signature, generated or hand-written, a type name becomes a link when
the type is documented in the project:

- parameter types, C (`Point a`) and annotations (`a: Point`);
- return types, C (`cpdef Point f()`) and annotations (`-> Point`);
- the types of fields, variables, properties and ctypedefs.

The targets are extension types, structs, unions, enums, ctypedefs (fused types
included), Python classes and exceptions. For example, this signature renders with both
`Point`s linked to `geometry.Point`:

```text
cpdef double geometry.distance(Point a, Point b)
```

A short name is looked up in this order:

1. the qualified name that `from m cimport X` or `from m import X` binds, when that type
   is documented;
2. the enclosing class and module; an inherited member uses the class that defines it;
3. the name as written (`geometry.Point`);
4. the current module (`cython:module` or `cython:currentmodule`);
5. otherwise, a unique documented type with that last name.

A data or field value that is one name links to the documented object it names, of any
object type, found in the same order. `SQLBINARY = SYBBINARY` links `SYBBINARY` to the
documented constant, and `DEFAULT_MODE = Mode.FAST` links `Mode.FAST` to the enum member.
An object never links to itself. The signature text does not change. These values are
not linked:

- numbers, strings, calls, operators and other expressions (`1 << 3`, `make()`,
  `Mode.FAST | Mode.SAFE`);
- `None`, `True`, `False`, `NULL`, Python builtin names (`int`, `len`) and `cython.*`
  names.

`:no-value:` and `:meta hide-value:` remove the value, and so its link. An extern C
constant is a target only when it is documented: its module needs `:extern-members:`.

A name that matches several types and is not imported stays plain text. These also stay
plain text:

- C and Python builtin types (`int`, `double`, `char`, `object`, `str`, `list`);
- function default values and parameter names;
- quoted annotations;
- Cython's pure-Python types (`cython.int`, `cython.double`);
- C++ `ns::name` types;
- a fused type's member list;
- the `:type:` and `:rtype:` info fields;
- an unnamed C parameter in a hand-written prototype (`cdef int f(Point)`).

An undocumented type is plain text without a warning, like an undocumented base on the
Bases line. With `nitpicky = True`, Sphinx reports
`cython:type reference target not found: <name>`. An imported name is reported by its
qualified name (`libc.stdio.FILE`), so it can be silenced by module:

```python
nitpicky = True
nitpick_ignore_regex = [("cython:type", r"libc\..*")]
```

A value that names nothing documented is also plain text without a warning. With
`nitpicky = True`, Sphinx reports `cython:obj reference target not found: <name>`. Silence
it with `nitpick_ignore = [("cython:obj", "SYBBINARY")]`, or hide the values with
`:no-value:` in `cython_default_options`.

## Single-Object Directives

`autocython` documents a whole module in one place. To document one declaration where the
text needs it, use the single-object directives of the `cython` domain:

```rst
.. cython:autofunction:: package.geometry.distance

.. cython:autoclass:: package.geometry.Point
   :members: x, norm

.. cython:automethod:: package.geometry.Point.norm
```

| Directive              | Documents                                                                  |
| ---------------------- | -------------------------------------------------------------------------- |
| `cython:autofunction`  | One module-level function                                                  |
| `cython:autodecorator` | One module-level `def` or `cpdef` function, as a decorator                 |
| `cython:automethod`    | One method of an extension type or Python class                            |
| `cython:autoclass`     | One extension type, Python class, or exception                             |
| `cython:autoexception` | One exception class; the same options as `cython:autoclass`                |
| `cython:autodata`      | One `cdef` or Python module variable, or one value of an anonymous enum    |
| `cython:autoattribute` | One field or Python attribute of a class, struct, or union, or enum value  |
| `cython:autoproperty`  | One property                                                               |
| `cython:autotype`      | One struct, union, enum, or ctypedef, always with all its fields or values |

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

`cython:autodecorator` documents a function as a decorator, as autodoc's `autodecorator`
does: `@package.register` for a decorator that takes one parameter, and
`@package.retry(times, delay=0.5)` otherwise. It takes a module-level `def` or `cpdef`
function; a `cdef` function or a method produces a warning. `autocython` lists decorators
as functions. To show one as a decorator, leave it out of the module with
`:exclude-members:` and document it with `cython:autodecorator`:

```rst
.. cython:automodule:: package.plugins
   :members:
   :exclude-members: register

.. cython:autodecorator:: package.plugins.register
```

`cython:autodata`, `cython:autoattribute`, and `cython:autotype` also accept autodoc's
value options:

- `:no-value:` shows an enum value or Python data without its value:
  `package.Unit.SECOND` instead of `package.Unit.SECOND = 2`. On `cython:autotype` and
  `autocython` it applies to every enum value and Python variable or attribute rendered.
- `:annotation: text` replaces the type and value of the documented variable, field,
  Python attribute, or enum value with `text`: on `cdef public double ratio`,
  `:annotation: = 0.5` shows `cdef public package.ratio = 0.5`. An empty `:annotation:`
  shows neither. `cython:autotype` accepts the option and ignores
  it, as autodoc's `autotype` does.
- A `:meta hide-value:` line in a docstring or `#:` comment hides that value everywhere.

All of them accept `:signature-style:`, `:no-index:`, `:no-index-entry:`, and directive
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
[Live Example](example.rst) shows them.

## Autosummary Tables

`cython:autosummary` lists declarations in a table, as Sphinx's `autosummary` does: each
row has the name, linked to its documentation, the signature, and the first sentence of
the docstring. Names are resolved in the Cython sources; nothing is imported.

```rst
.. cython:autosummary::

   package.geometry.distance
   ~package.geometry.Point
```

A `~` prefix shows only the last component of the name. A name is looked up relative to
the `:module:` option first, then relative to the current module, then as an absolute
name. `cython:module`, `autocython`, and `cython:automodule` set the current module for
the rest of the page; `cython:currentmodule` sets it without documenting anything, and
`cython:currentmodule:: None` clears it:

```rst
.. cython:currentmodule:: package.geometry

.. cython:autosummary::

   distance
   Point.norm
```

The name links through the `cython:obj` role, which accepts any Cython object type. A
row whose declaration is documented nowhere shows the name as plain text, without a
warning. A name that is found in no source produces one warning and gets no row.

| Option                | Effect                                                                                          |
| --------------------- | ----------------------------------------------------------------------------------------------- |
| `:module: name`       | Resolve names relative to this module first                                                     |
| `:signatures: long`   | Default: the parameters, without types, shortened with `...` to fit the row                     |
| `:signatures: short`  | `()` for no parameters, `(…)` otherwise                                                         |
| `:signatures: none`   | No signatures; `:nosignatures:` does the same                                                   |
| `:toctree: directory` | Add the stub page of each name, in `directory` next to this page, to a hidden table of contents |
| `:caption: text`      | Caption of that table of contents; needs `:toctree:`                                            |
| `:template: name`     | Template of the generated stub pages                                                            |
| `:recursive:`         | Also generate pages for the submodules of a Cython package                                      |
| `:class: names`       | Extra CSS classes of the table                                                                  |

Only functions, methods, and classes have a signature; a class shows its constructor
parameters. Signatures read from the docstring (`cython_docstring_signature`) take the
place of the declared parameters. The summary is taken after the
`cython-process-docstring` and `autodoc-process-docstring` handlers, so napoleon sections
do not leak into it.

Two parts of Sphinx's autosummary have no Cython counterpart: `autosummary_mock_imports`,
because nothing is imported, and the `autolink` role, because `cython:obj` links any
documented Cython name.

### Generated Stub Pages

When a table has `:toctree:`, the extension writes one page per name before the sources
are read, as `sphinx.ext.autosummary` does with `autosummary_generate`. The pages are
written to the toctree directory, relative to the page that contains the table, and named
after the qualified name (`generated/package.geometry.Point.rst`). Tables are found in
reStructuredText and MyST pages; `.rst` must be one of the `source_suffix` entries,
because the pages are reStructuredText.

The packaged templates `cython_autosummary/module.rst`, `class.rst`, and `base.rst` write
a `cython:automodule`, `cython:autoclass`, or the `cython:auto*` directive of the
declaration's kind. The module page lists its functions, classes, exceptions, C types,
and variables in further tables; with `:recursive:`, also its submodules, which get pages
of their own. The class page lists methods and attributes. Copy a template into a
`templates_path` directory under `cython_autosummary/` to change it, or name another
template with `:template:`. Templates get Sphinx's variables (`fullname`, `module`,
`objname`, `name`, `objtype`, `members`, `functions`, `classes`, `exceptions`,
`attributes`, `methods`, `inherited_members`, `modules`, and their `all_*` forms) plus
`types` and `all_types`, `source_module` (the module whose sources are read; it differs
from `module` only with [public module names](#public-module-names)), and the `escape`
and `underline` filters.

`cython-skip-member` and `autodoc-skip-member` handlers remove members from these lists;
`what` is the member's own type, as in Sphinx's autosummary.
[Configuration](configuration.md) lists the `cython_autosummary_*` settings.

Each declaration can be documented once. If `autodoc_default_options` or
`cython_default_options` sets `members`, a generated module page documents its classes,
and so does each generated class page: Sphinx warns about duplicate targets, as it does
with Python's autosummary. Drop `members` from the defaults, or list the module but not
its classes in the table.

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
Cython declarations; see [Events and Extensions](events.md). Where both document an
object, `py` roles link to autodoc's entry.

Every key of `autodoc_default_options` also sets the matching Cython default, including
`ignore-module-all`, `imported-members`, and `no-value`, but only for the directives that
accept the option; see [Configuration](configuration.md).

## See Also

- [Configuration](configuration.md) — source paths, default options, and display
- [Events and Extensions](events.md) — change docstrings and member selection
- [Diagnostics](diagnostics.md) — warnings, errors, and incremental rebuilds
