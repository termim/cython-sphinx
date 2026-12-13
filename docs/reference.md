[← Previous Page](diagnostics.md) · [Back to README](../README.md) ·
[Next Page →](testing.md)

# Reference

Every directive, option, role, and configuration value that the extension registers, in
one place. Each row links to the page that explains it.

## `autocython` Directive

```rst
.. autocython:: package.module
.. cython:automodule:: package.module
```

The argument is the module's dotted name. `cython:automodule` is an alias of
`autocython`: the same directive with the same options. Both emit a `cython:module`
target for the module before its docstring. Directive content is parsed as
reStructuredText and rendered after the module docstring.

| Option              | Value                                        | Default                                     | Effect                                                                                                       | Details                                 |
| ------------------- | -------------------------------------------- | ------------------------------------------- | ------------------------------------------------------------------------------------------------------------ | --------------------------------------- |
| `members`           | Comma-separated names, `*`, or empty         | Module docstring only                       | Render the documented public members; names select only those, and a selected class includes its members     | [Using autocython](using-autocython.md) |
| `undoc-members`     | Flag                                         | Off                                         | Also render members without a docstring                                                                      | [Using autocython](using-autocython.md) |
| `private-members`   | Flag, or comma-separated names               | Off                                         | Render documented `_private` members: all, or only the named ones                                            | [Using autocython](using-autocython.md) |
| `special-members`   | Flag, or comma-separated names               | Off                                         | Render documented `__special__` members: all, or only the named ones                                         | [Using autocython](using-autocython.md) |
| `exclude-members`   | Comma-separated names                        | None                                        | Never render these members                                                                                   | [Using autocython](using-autocython.md) |
| `member-order`      | `alphabetical`, `bysource`, or `groupwise`   | `autodoc_member_order`, else `alphabetical` | Order of the members at each level                                                                           | [Using autocython](using-autocython.md) |
| `extern-members`    | Flag                                         | Off                                         | Include declarations marked `extern`                                                                         | [Using autocython](using-autocython.md) |
| `show-inheritance`  | Flag                                         | Off                                         | Start each rendered class with a `Bases:` line                                                               | [Using autocython](using-autocython.md) |
| `inherited-members` | Flag, comma-separated class names, or `None` | Off                                         | Also render the members each class inherits from its Cython bases; the members of named classes are left out | [Using autocython](using-autocython.md) |
| `ignore-module-all` | Flag                                         | Off                                         | Ignore the module's literal `__all__`: Python-visible members it does not list are rendered too              | [Using autocython](using-autocython.md) |
| `imported-members`  | Flag                                         | Off                                         | Also render names imported with `from m import X` or `from m cimport X` from project Cython modules          | [Using autocython](using-autocython.md) |
| `no-value`          | Flag                                         | Off                                         | Render enum values and Python variables and attributes without their value                                   | [Using autocython](using-autocython.md) |
| `no-index`          | Flag                                         | Off                                         | Render without cross-reference targets or index entries                                                      | [Using autocython](using-autocython.md) |
| `no-index-entry`    | Flag                                         | Off                                         | Render without index entries                                                                                 | [Using autocython](using-autocython.md) |
| `noindex`           | Flag                                         | Off                                         | Alias of `no-index`                                                                                          | [Using autocython](using-autocython.md) |
| `no-<option>`       | Flag                                         | Off                                         | Cancel the default of the named option                                                                       | [Using autocython](using-autocython.md) |
| `signature-style`   | `qualified` or `short`                       | `cython_signature_style`                    | Display style for this directive's signatures                                                                | [Using autocython](using-autocython.md) |
| `synopsis`          | Text                                         | None                                        | One-line summary shown in the Cython Module Index                                                            | [Using autocython](using-autocython.md) |
| `platform`          | Text                                         | None                                        | Platforms shown for the module in the Cython Module Index                                                    | [Using autocython](using-autocython.md) |
| `deprecated`        | Flag                                         | None                                        | Mark the module as deprecated in the Cython Module Index                                                     | [Using autocython](using-autocython.md) |

The `no-<option>` flags are `no-members`, `no-undoc-members`, `no-private-members`,
`no-special-members`, `no-exclude-members`, `no-member-order`, `no-extern-members`,
`no-show-inheritance`, `no-inherited-members`, `no-ignore-module-all`,
`no-imported-members`, and `no-no-value`. `autocython` does not accept `class-doc-from`,
as autodoc's `automodule` does not; classes it renders use `cython_class_content`.

`synopsis`, `platform`, and `deprecated` are set per directive, as for autodoc's
`automodule`; `cython_default_options` and `autodoc_default_options` do not supply them.

## Single-Object Directives

```rst
.. cython:autoclass:: package.module.Class
.. cython:automethod:: package.module.Class.method
.. cython:autofunction:: package.module.function
.. cython:autodecorator:: package.module.decorator
.. cython:autodata:: package.module.variable
.. cython:autoattribute:: package.module.Class.field
.. cython:autoproperty:: package.module.Class.property
.. cython:autoexception:: package.module.Error
.. cython:autotype:: package.module.Struct
```

Each directive documents one declaration, named by its exact dotted name. The directives
belong to the `cython` domain, so they do not clash with autodoc's `autoclass`,
`automethod`, and `autofunction`. Directive content is parsed as reStructuredText and
rendered inside the documented object.

| Directive              | Argument                                                   | Renders                                                                                                      | Details                                 |
| ---------------------- | ---------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ | --------------------------------------- |
| `cython:autoclass`     | Extension type or Python class                             | The class; with `members`, also its members, nested inside it                                                | [Using autocython](using-autocython.md) |
| `cython:automethod`    | Method of a class                                          | One method (`cython:function` target)                                                                        | [Using autocython](using-autocython.md) |
| `cython:autofunction`  | Module-level function                                      | One function (`cython:function` target)                                                                      | [Using autocython](using-autocython.md) |
| `cython:autodecorator` | Module-level `def` or `cpdef` function                     | One decorator (`cython:decorator` target): `@name`, or `@name(params)` when it takes more than one parameter | [Using autocython](using-autocython.md) |
| `cython:autodata`      | Module variable (`cdef` or Python) or anonymous-enum value | One variable (`cython:data`) or enum value (`cython:enumerator`)                                             | [Using autocython](using-autocython.md) |
| `cython:autoattribute` | Field, Python attribute, or named-enum value               | One field (`cython:field`) or enum value (`cython:enumerator`)                                               | [Using autocython](using-autocython.md) |
| `cython:autoproperty`  | Property of a class                                        | One property (`cython:property` target)                                                                      | [Using autocython](using-autocython.md) |
| `cython:autoexception` | Exception class (Python or `cdef`)                         | As `cython:autoclass`, as a `cython:exception` target                                                        | [Using autocython](using-autocython.md) |
| `cython:autotype`      | Struct, union, enum, or ctypedef                           | The type with all its fields or enum values, nested inside it                                                | [Using autocython](using-autocython.md) |

| Option              | Directives                                                   | Value                                | Default                      | Effect                                                                                               |
| ------------------- | ------------------------------------------------------------ | ------------------------------------ | ---------------------------- | ---------------------------------------------------------------------------------------------------- |
| `module`            | All                                                          | Dotted module name                   | Longest prefix that resolves | Names the module; the argument may then be relative to it                                            |
| `signature-style`   | All                                                          | `qualified` or `short`               | `cython_signature_style`     | Display style for this directive's signatures                                                        |
| `no-index`          | All                                                          | Flag                                 | Off                          | As for `autocython`                                                                                  |
| `no-index-entry`    | All                                                          | Flag                                 | Off                          | As for `autocython`                                                                                  |
| `noindex`           | All                                                          | Flag                                 | Off                          | As for `autocython`                                                                                  |
| `members`           | `cython:autoclass`, `cython:autoexception`                   | Comma-separated names, `*`, or empty | Class only                   | Empty or `*` adds the documented public direct members; names add only those                         |
| `undoc-members`     | `cython:autoclass`, `cython:autoexception`                   | As for `autocython`                  | As for `autocython`          | As for `autocython`, applied to the direct members                                                   |
| `private-members`   | `cython:autoclass`, `cython:autoexception`                   | As for `autocython`                  | As for `autocython`          | As for `autocython`, applied to the direct members                                                   |
| `special-members`   | `cython:autoclass`, `cython:autoexception`                   | As for `autocython`                  | As for `autocython`          | As for `autocython`, applied to the direct members                                                   |
| `exclude-members`   | `cython:autoclass`, `cython:autoexception`                   | As for `autocython`                  | As for `autocython`          | As for `autocython`, applied to the direct members                                                   |
| `member-order`      | `cython:autoclass`, `cython:autoexception`                   | As for `autocython`                  | As for `autocython`          | As for `autocython`, applied to the direct members                                                   |
| `extern-members`    | `cython:autoclass`, `cython:autoexception`                   | As for `autocython`                  | As for `autocython`          | As for `autocython`, applied to the direct members                                                   |
| `show-inheritance`  | `cython:autoclass`, `cython:autoexception`                   | Flag                                 | Off                          | As for `autocython`                                                                                  |
| `inherited-members` | `cython:autoclass`, `cython:autoexception`                   | As for `autocython`                  | Off                          | As for `autocython`, for the documented class                                                        |
| `class-doc-from`    | `cython:autoclass`, `cython:autoexception`                   | `class`, `init`, or `both`           | `cython_class_content`       | Take the class docstring from the class, from `__init__`, or from both                               |
| `no-value`          | `cython:autodata`, `cython:autoattribute`, `cython:autotype` | Flag                                 | Off                          | Render enum values and Python variables and attributes without their value                           |
| `annotation`        | `cython:autodata`, `cython:autoattribute`, `cython:autotype` | Text or empty                        | None                         | Replace the target's type and value with the text; empty shows neither. `cython:autotype` ignores it |
| `no-<option>`       | `cython:autoclass`, `cython:autoexception`                   | Flag                                 | Off                          | Cancel the default of the named option; also `no-class-doc-from`                                     |

The named target is always rendered, even when it is private or `extern`; the visibility
options filter only the members of `cython:autoclass` and `cython:autoexception`.
`cython:autotype` always renders every field or enum value of its type. A missing target
or a target of the wrong kind produces one warning, and nothing is rendered.

## `cython:autosummary` Directive

```rst
.. cython:autosummary::
   :toctree: generated

   package.geometry.distance
   ~package.geometry.Point
```

A table with one row per name: the name, linked through `cython:obj`, with its
signature, and the first sentence of its docstring. Names are resolved against the
`module` option, then the current module (`cython:module`, `cython:currentmodule`), then
as absolute names; nothing is imported. A `~` prefix shows only the last component.

| Option         | Value                             | Effect                                                                                             |
| -------------- | --------------------------------- | -------------------------------------------------------------------------------------------------- |
| `module`       | Dotted module name                | Resolve names relative to this module first                                                        |
| `signatures`   | `long` (default), `short`, `none` | `long`: the untyped parameters, shortened to fit; `short`: `()` or `(…)`; `none`: no signature     |
| `nosignatures` | Flag                              | Same as `signatures: none`                                                                         |
| `toctree`      | Directory                         | Add a hidden toctree of `<directory>/<qualified name>` documents, relative to the page's directory |
| `caption`      | Text                              | Caption of the hidden toctree; needs `toctree`                                                     |
| `class`        | Class names                       | Extra classes of the table                                                                         |
| `template`     | Template name                     | The template of the generated stub pages                                                           |
| `recursive`    | Flag                              | Also generate stub pages for the submodules of a Cython package                                    |

Only functions, methods, and classes (their constructor) have a signature. A name that
cannot be resolved warns and gets no row; a `toctree` document that does not exist warns.

## `cython` Domain Directives

`autocython` and the single-object directives emit these directives; they can also be
written by hand with a fully qualified signature.

| Directive              | Object type                                                                                                        | Roles                              |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------ | ---------------------------------- |
| `cython:module`        | Cython module (a target, an index entry, and the Cython Module Index)                                              | `cython:mod`                       |
| `cython:currentmodule` | None: sets the current Cython module for the rest of the page, without a target or index entry; `None` clears it   | None                               |
| `cython:function`      | Cython function (also Python `def` functions and methods)                                                          | `cython:func`                      |
| `cython:class`         | Python class                                                                                                       | `cython:class`                     |
| `cython:type`          | Cython extension type; also used for types in signatures, which are plain text without a warning when undocumented | `cython:type`                      |
| `cython:field`         | Cython field (of an extension type, struct, or union), or Python class or instance attribute                       | `cython:field`, `cython:attr`      |
| `cython:property`      | Cython property (of an extension type or Python class)                                                             | `cython:prop`, `cython:attr`       |
| `cython:data`          | Cython or Python module variable                                                                                   | `cython:data`                      |
| `cython:struct`        | C struct                                                                                                           | `cython:struct`, `cython:type`     |
| `cython:union`         | C union                                                                                                            | `cython:union`, `cython:type`      |
| `cython:enum`          | C enum (`cdef`, `cpdef`, or `ctypedef enum`)                                                                       | `cython:enum`, `cython:type`       |
| `cython:enumerator`    | C enum value                                                                                                       | `cython:enumerator`, `cython:data` |
| `cython:ctypedef`      | C typedef (`ctypedef`)                                                                                             | `cython:ctypedef`, `cython:type`   |
| `cython:exception`     | Exception class (Python class or `cdef class`)                                                                     | `cython:exc`, `cython:class`       |
| `cython:decorator`     | Python-visible module function documented as a decorator; the argument is `name` or `name(params)`, shown with `@` | `cython:deco`                      |

`cython:module` takes the module's dotted name and these options; its content is parsed
as reStructuredText. It also makes the module the current module for the rest of the
page, as `py:module` does (`autocython` and `cython:automodule` emit it, so they do too);
`cython:currentmodule` sets the current module alone. The first `cython:module` for a module owns its target; see
[Using autocython](using-autocython.md) for a module documented more than once.

| Option           | Value    | Effect                                                                                                                            |
| ---------------- | -------- | --------------------------------------------------------------------------------------------------------------------------------- |
| `synopsis`       | Text     | One-line summary shown in the Cython Module Index                                                                                 |
| `platform`       | Text     | Platforms the module runs on, shown in the index                                                                                  |
| `deprecated`     | Flag     | Mark the module as deprecated in the index                                                                                        |
| `no-index`       | Flag     | Render the content without a target or index entry                                                                                |
| `no-index-entry` | Flag     | Keep the target but add no general index entry                                                                                    |
| `canonical`      | Name     | Another dotted name for the module; it resolves to this target and is not listed in the index                                     |
| `noindex`        | Flag     | Alias of `no-index`                                                                                                               |
| `auto`           | Flag     | Internal, set by `autocython`: a later directive for a module that has a target only fills its empty index fields                 |
| `python-type`    | `module` | Also register the module in the Python domain and make it the current `py` module; `autocython` sets it for modules with a `.pyx` |

Registered modules are listed on the Cython Module Index page, `cython-modindex`
(reference it with `` :ref:`cython-modindex` `` or add it to a toctree). The page is not
written when no module is registered.

The other directives accept the `display-name` option, which sets the visible label while
the target keeps the fully qualified name, plus Sphinx's standard object description
options such as `no-index`, `no-index-entry`, `no-contents-entry`, and `no-typesetting`.

Every directive, `cython:module` included, also accepts `canonical`, as the Python domain
does: another fully qualified name of the same object, such as its name in a private
module. References to that name resolve to the documented object, and a short name that
matches both names is not ambiguous. The canonical name is written to `objects.inv` but
not to the search index, the general index, or the Cython Module Index. A documented
object with the same name replaces a canonical name without a warning.

Every directive also accepts `python-type`: the Python domain object type to register
the object as too, one of `function`, `method`, `classmethod`, `staticmethod`, `class`,
`exception`, `attribute`, `property`, and `data` (`module` for `cython:module`).
`autocython` and the single-object directives set it on every object Python code can
see; a hand-written directive without it stays in the `cython` domain only. See
[Python Domain Roles](using-autocython.md#python-domain-roles).

These flags show a method's kind or a class's finality before the signature, as the
Python domain does; `autocython` and the single-object directives set them from the
source. A flag on an object type it does not list warns and is ignored.

| Option           | Object types                             | Shown as                                    |
| ---------------- | ---------------------------------------- | ------------------------------------------- |
| `final`          | `function`, `class`, `type`, `exception` | `final`                                     |
| `abstractmethod` | `function`, `property`                   | `abstractmethod` (`abstract` on a property) |
| `classmethod`    | `function`                               | `classmethod`                               |
| `staticmethod`   | `function`                               | `static`                                    |

The generated directives also set the internal `target-signature` option to the
declaration's own signature. The target's key and anchor come from it, so they do not
change when the displayed signature does (constructor parameters, signatures read from a
docstring). A `class` or `type` signature may end in a parameter list, which is ignored
for the anchor. When a directive has several signature lines, only the first registers
the target.

When type hints are shown in descriptions (`cython_typehints`), the generated directives
also set the internal `type-hints` option: the declaration's parameter and return types as
JSON, which a transform turns into `:type:`, `:param:` and `:rtype:` fields. The
`annotation` option of a description directive shows its text after the name, as
`py:attribute` does; `cython:autodata` and `cython:autoattribute` set it.

When source links are on (`cython_viewcode`) or `sphinx.ext.linkcode` is loaded, the
generated directives also set the internal `source-file`, `source-lines`
(`<first>-<last>`) and `source-name` (the file under its source root) options, and with
source links on, `source-page`. The description records the object's source block and
adds a `[source]` link to its signature, and sets the attributes `linkcode_resolve`
reads (see [Links to a Hosted Repository](configuration.md#links-to-a-hosted-repository)).

Type names in a signature link to the documented types, and a data or field value that is
one name links to the documented object it names. Two internal options tell the
description where to look them up, for types and values alike. `type-imports` is a JSON
object that maps names bound by `from m cimport X` or `from m import X` to qualified
names. `type-scope` is the qualified name whose prefixes are searched for short names; it
defaults to the object's parent.

## `cython` Domain Roles

| Role                | Resolves to                                                                                                                          | Example                                               | Details                                 |
| ------------------- | ------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------- | --------------------------------------- |
| `cython:mod`        | `cython:module` targets                                                                                                              | `` :cython:mod:`package.geometry` ``                  | [Using autocython](using-autocython.md) |
| `cython:func`       | `cython:function` targets                                                                                                            | `` :cython:func:`package.geometry.distance` ``        | [Using autocython](using-autocython.md) |
| `cython:class`      | `cython:class` and `cython:exception` targets                                                                                        | `` :cython:class:`package.geometry.Shape` ``          | [Using autocython](using-autocython.md) |
| `cython:type`       | `cython:type`, `cython:struct`, `cython:union`, `cython:enum`, and `cython:ctypedef` targets; not exceptions, even `cdef class` ones | `` :cython:type:`package.geometry.Point` ``           | [Using autocython](using-autocython.md) |
| `cython:field`      | `cython:field` targets                                                                                                               | `` :cython:field:`package.geometry.Point.x` ``        | [Using autocython](using-autocython.md) |
| `cython:attr`       | `cython:field` and `cython:property` targets                                                                                         | `` :cython:attr:`package.geometry.Point.x` ``         | [Using autocython](using-autocython.md) |
| `cython:prop`       | `cython:property` targets                                                                                                            | `` :cython:prop:`package.geometry.Shape.area` ``      | [Using autocython](using-autocython.md) |
| `cython:data`       | `cython:data` and `cython:enumerator` targets                                                                                        | `` :cython:data:`package.geometry.counter` ``         | [Using autocython](using-autocython.md) |
| `cython:struct`     | `cython:struct` targets                                                                                                              | `` :cython:struct:`package.geometry.Pair` ``          | [Using autocython](using-autocython.md) |
| `cython:union`      | `cython:union` targets                                                                                                               | `` :cython:union:`package.geometry.Value` ``          | [Using autocython](using-autocython.md) |
| `cython:enum`       | `cython:enum` targets                                                                                                                | `` :cython:enum:`package.geometry.Color` ``           | [Using autocython](using-autocython.md) |
| `cython:enumerator` | `cython:enumerator` targets                                                                                                          | `` :cython:enumerator:`package.geometry.Color.RED` `` | [Using autocython](using-autocython.md) |
| `cython:ctypedef`   | `cython:ctypedef` targets                                                                                                            | `` :cython:ctypedef:`package.geometry.Size` ``        | [Using autocython](using-autocython.md) |
| `cython:exc`        | `cython:exception` targets                                                                                                           | `` :cython:exc:`package.geometry.ShapeError` ``       | [Using autocython](using-autocython.md) |
| `cython:deco`       | `cython:decorator` targets; `cython:func` does not find them                                                                         | `` :cython:deco:`package.plugins.register` ``         | [Using autocython](using-autocython.md) |
| `cython:base`       | `cython:class`, `cython:type`, or `cython:exception` targets; plain text, without a warning, when none exists                        | `` :cython:base:`package.geometry.Shape` ``           | [Using autocython](using-autocython.md) |
| `cython:obj`        | Any `cython` target, modules included; plain text, without a warning, when none exists                                               | `` :cython:obj:`package.geometry.Point` ``            | [Using autocython](using-autocython.md) |

Use fully qualified names: the roles do not complete a name with the current module.
When a short name matches several targets, the role's own object type wins:
`cython:type` prefers an extension type over a struct of the same name. Unresolved,
ambiguous, and duplicate targets produce Sphinx warnings; see
[Diagnostics](diagnostics.md). `cython:base` and `cython:obj` are the exceptions for
unresolved targets: the `Bases:` line uses `cython:base`, and a base documented nowhere
is not an error; `cython:obj`, like `py:obj`, links any object that exists. An ambiguous
`cython:obj` still warns.

## Events

| Event                      | Arguments                                  | Return                         | Details                            |
| -------------------------- | ------------------------------------------ | ------------------------------ | ---------------------------------- |
| `cython-skip-member`       | `app, what, name, obj, skip, options`      | `True`, `False`, or `None`     | [Events and Extensions](events.md) |
| `cython-process-docstring` | `app, what, name, obj, options, lines`     | Nothing; edit `lines` in place | [Events and Extensions](events.md) |
| `cython-process-signature` | `app, what, name, obj, options, signature` | A signature string, or `None`  | [Events and Extensions](events.md) |
| `cython-process-bases`     | `app, name, obj, options, bases`           | Nothing; edit `bases` in place | [Events and Extensions](events.md) |

`obj` is always `None`. With `cython_autodoc_events = True`, `autodoc-skip-member`,
`autodoc-process-docstring`, `autodoc-process-signature`, and `autodoc-process-bases` are
emitted after their `cython-*` counterparts.

## Configuration Values

Set these in `conf.py`. They use the `env` rebuild scope, so changing one rebuilds
every page, except for the `cython_autosummary_*` settings, which use the rebuild scope of
their `autosummary_*` counterpart. Generated stub pages are written before the sources
are read.

| Name                                    | Type                     | Default                                                    | Accepted values                                                                                                                | Details                                 |
| --------------------------------------- | ------------------------ | ---------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------- |
| `cython_source_roots`                   | List or tuple of paths   | Empty (the Sphinx source directory is searched)            | Existing directories; relative paths start at the configuration directory                                                      | [Configuration](configuration.md)       |
| `cython_include_dirs`                   | List or tuple of paths   | Empty                                                      | Existing directories used to resolve `cimport`                                                                                 | [Configuration](configuration.md)       |
| `cython_signature_style`                | String                   | `qualified`                                                | `qualified` or `short`                                                                                                         | [Configuration](configuration.md)       |
| `cython_autodoc_events`                 | Boolean                  | `True`                                                     | `True` also emits `autodoc-process-docstring`, `autodoc-skip-member`, `autodoc-process-signature`, and `autodoc-process-bases` | [Configuration](configuration.md)       |
| `cython_default_options`                | Dictionary               | Empty                                                      | Option names of the `autocython` table mapped to `True`, a string, or `None` (removes an inherited default)                    | [Configuration](configuration.md)       |
| `cython_inherit_autodoc_defaults`       | Boolean                  | `True`                                                     | `True` starts from `autodoc_default_options`, `autodoc_member_order`, and the autodoc class settings below                     | [Configuration](configuration.md)       |
| `cython_class_signature`                | String or `None`         | `None`: `autodoc_class_signature`, else `mixed`            | `mixed` (constructor parameters after the class name) or `separated` (the constructor as a member)                             | [Configuration](configuration.md)       |
| `cython_class_content`                  | String or `None`         | `None`: `autoclass_content`, else `class`                  | `class`, `init`, or `both`                                                                                                     | [Configuration](configuration.md)       |
| `cython_inherit_docstrings`             | Boolean or `None`        | `None`: `autodoc_inherit_docstrings`, else `True`          | `True` takes a blank docstring from the resolved base classes                                                                  | [Configuration](configuration.md)       |
| `cython_docstring_signature`            | Boolean or `None`        | `None`: `autodoc_docstring_signature`, else `True`         | `True` reads signatures from the first lines of function and method docstrings                                                 | [Configuration](configuration.md)       |
| `cython_typehints`                      | String or `None`         | `None`: `autodoc_typehints`, else `signature`              | `signature`, `description` (types move to fields), `none`, or `both`                                                           | [Configuration](configuration.md)       |
| `cython_typehints_description_target`   | String or `None`         | `None`: `autodoc_typehints_description_target`, else `all` | `all`, `documented`, or `documented_params`: which parameters and return types get type fields                                 | [Configuration](configuration.md)       |
| `cython_type_aliases`                   | Dictionary or `None`     | `None`                                                     | Maps type names in Python annotations to the text shown; `None` uses `autodoc_type_aliases`                                    | [Using autocython](using-autocython.md) |
| `cython_module_aliases`                 | Dictionary               | Empty                                                      | Source module names mapped to the public module names they are documented under                                                | [Configuration](configuration.md)       |
| `cython_viewcode`                       | Boolean or `None`        | `None`: on when `sphinx.ext.viewcode` is loaded            | `True` adds `[source]` links and highlighted source pages for generated objects; `False` turns them off                        | [Configuration](configuration.md)       |
| `cython_autosummary_generate`           | Boolean, list, or `None` | `None`: `autosummary_generate`, else `True`                | `True` scans every document, a list only those documents, `False` none; stubs are written for tables with `toctree`            | [Using autocython](using-autocython.md) |
| `cython_autosummary_generate_overwrite` | Boolean or `None`        | `None`: `autosummary_generate_overwrite`, else `True`      | `True` rewrites existing stubs whose generated content changed                                                                 | [Using autocython](using-autocython.md) |
| `cython_autosummary_context`            | Dictionary or `None`     | `None`: `autosummary_context`, else empty                  | Extra variables for the stub templates                                                                                         | [Using autocython](using-autocython.md) |
| `cython_autosummary_filename_map`       | Dictionary or `None`     | `None`: `autosummary_filename_map`, else empty             | Qualified names mapped to stub file names without the suffix                                                                   | [Using autocython](using-autocython.md) |
| `cython_autosummary_imported_members`   | Boolean or `None`        | `None`: `autosummary_imported_members`, else `False`       | `True` lists imported names in generated module pages                                                                          | [Using autocython](using-autocython.md) |
| `cython_autosummary_ignore_module_all`  | Boolean or `None`        | `None`: `autosummary_ignore_module_all`, else `True`       | `False` lists only the names in `__all__` in generated module pages                                                            | [Using autocython](using-autocython.md) |

## See Also

- [Using autocython](using-autocython.md) — directive options and cross-references
- [Configuration](configuration.md) — source paths and signature display
- [Events and Extensions](events.md) — handlers and the autodoc bridge
- [Live Example](example.rst) — the directive's real output
