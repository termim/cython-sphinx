[← Previous Page](getting-started.md) · [Back to README](../README.md) ·
[Next Page →](using-autocython.md)

# Configuration

Configure these values in Sphinx's `conf.py`. The path settings accept a list or tuple of
existing directory paths; relative paths are resolved from the configuration directory.

| Setting                               | Default                                    | Purpose                                                            |
| ------------------------------------- | ------------------------------------------ | ------------------------------------------------------------------ |
| `cython_source_roots`                 | Sphinx source directory                    | Find modules named by `autocython`                                 |
| `cython_include_dirs`                 | Empty                                      | Resolve Cython `cimport` dependencies                              |
| `cython_signature_style`              | `qualified`                                | Display qualified or shortened declaration names                   |
| `cython_default_options`              | Empty                                      | Default directive options                                          |
| `cython_inherit_autodoc_defaults`     | `True`                                     | Start from `autodoc_default_options`                               |
| `cython_autodoc_events`               | `True`                                     | Also emit the autodoc docstring, skip, signature, and bases events |
| `cython_class_signature`              | `None` (autodoc's value, else `mixed`)     | Constructor parameters after the class name, or as a member        |
| `cython_class_content`                | `None` (autodoc's value, else `class`)     | Class docstring from the class, `__init__`, or both                |
| `cython_inherit_docstrings`           | `None` (autodoc's value, else `True`)      | Take blank docstrings from base classes                            |
| `cython_docstring_signature`          | `None` (autodoc's value, else `True`)      | Read signatures from the first docstring lines                     |
| `cython_typehints`                    | `None` (autodoc's value, else `signature`) | Show types in signatures, in descriptions, both, or neither        |
| `cython_typehints_description_target` | `None` (autodoc's value, else `all`)       | Which parameters and return values get type fields                 |
| ------------------------------------- | ------------------------------------       | --------------------------------------------------                 |

If `cython_source_roots` is omitted or empty, the Sphinx source directory is
searched. Invalid paths are reported as configuration errors rather than being
silently ignored.

## Module Lookup

For a qualified module name such as `package.geometry`, each source root is
searched for:

```text
package/geometry.pxd
package/geometry.pyx
```

If more than one configured root contains the module, resolution reports an
ambiguity instead of choosing one silently.

When both files exist, the `.pxd` defines the Cython API. Matching declarations in the
`.pyx` provide implementation docstrings and source locations. Declarations that appear
only in the `.pyx` are documented after the `.pxd` declarations when Python code can see
them: Python functions, classes, and data, which a `.pxd` cannot declare, and also
`cdef class` types, `cpdef` functions, and `cpdef enum` types. C-only declarations that
appear only in the `.pyx` are private. See
[Using autocython](using-autocython.md#supported-declarations) for the full list. If only
one file exists, that file is used. Imported modules are dependencies, not additional
modules to document.

### Public Module Names

A package that implements its API in a private module, and imports it into the public
one, can document the objects under the public name. `cython_module_aliases` maps source
module names to the module names they are documented under:

```python
cython_module_aliases = {"pymssql._pymssql": "pymssql"}
```

Directives still name the source module, the one with the `.pyx` or `.pxd` files:
`.. autocython:: pymssql._pymssql` documents `pymssql.connect` and the module target
`pymssql`. The longest matching key wins, and keys match whole dotted names, so
submodules follow their module (`pkg._impl.sub` becomes `pkg.sub`). The mapping is applied
once: a public name is not looked up again. Several source modules may map to one public
module; their objects are documented side by side, and a name that two of them declare
warns as a duplicate target. Entries that map a module to itself are ignored.

The default is `{}`. A change rebuilds the whole environment. A value that is not a
dictionary of dotted module names warns once at `conf.py` and is ignored as a whole. See
[Using autocython](using-autocython.md#public-module-names) for references and
autosummary pages.

## Cython Includes

Set `cython_include_dirs` to directories containing `.pxd` files imported by
your sources. The selected module's source root is also available to Cython's
parser. For example:

```python
cython_source_roots = ["../src"]
cython_include_dirs = ["../cython-include"]
```

A missing cimport is reported with a source location. Declarations that remain
documentable are retained; imported declarations are not rendered recursively.

## Signature Display

Set `cython_signature_style` to `"short"` to omit the module path from displayed
declaration names. Module-level declarations show their own names; members show
their class and member names, such as `Connection.close`. The default,
`"qualified"`, displays the full name.

```python
cython_signature_style = "short"
```

The `:signature-style:` option on an `autocython` directive can override this
setting for one module. Both styles keep fully qualified names as the internal
targets, so cross-references continue to use names such as
`package.geometry.Point.distance`.

## Default Options

Directive options that a page does not give come from two layers. The behaviour is
identical to autodoc's documented behaviour for `autodoc_default_options`:

1. `autodoc_default_options`, when autodoc is loaded and `cython_inherit_autodoc_defaults`
   is `True`. Keys that the Cython directives do not support, such as `synopsis`, are
   ignored.
2. `cython_default_options`, which overrides the first layer key by key.

```python
autodoc_default_options = {"members": True, "member-order": "bysource"}
cython_default_options = {"extern-members": True, "member-order": None}
```

Here `autocython` renders the members, includes `extern` declarations, and uses the
default member order, because `None` removed the inherited `member-order`.

| Value    | In `autodoc_default_options`                             | In `cython_default_options`            |
| -------- | -------------------------------------------------------- | -------------------------------------- |
| `True`   | The option is given without a value                      | The option is given without a value    |
| `None`   | The option is given without a value, as Sphinx documents | Removes the key inherited from autodoc |
| A string | The option's value                                       | The option's value                     |

The supported keys are every key of autodoc's `autodoc_default_options` (`members`,
`undoc-members`, `private-members`, `special-members`, `exclude-members`,
`member-order`, `no-index`, `no-index-entry`, `show-inheritance`, `inherited-members`,
`class-doc-from`, `ignore-module-all`, `imported-members`, and `no-value`) and the
Cython-only `extern-members`. A default applies only to directives that accept the
option: `cython:automethod`, `cython:autofunction`, and `cython:autodecorator` take only
`no-index` and `no-index-entry`; `autocython` does not take `class-doc-from`; only
`autocython` takes `ignore-module-all` and `imported-members`; and `no-value`, which
hides the values of enum values and Python variables and attributes, applies to
`autocython`, `cython:autodata`, `cython:autoattribute`, and `cython:autotype`.
An unknown key or a value that is not `True`, `None`, or a string in
`cython_default_options` produces one warning at `conf.py` and is ignored.

On a page, the directive's own value always overrides the default, `:members: +name`
extends a default list of names, and `:no-members:` (or `:no-<option>:`) cancels a
default. This follows the Sphinx documentation. Sphinx's own autodoc code differs in one
case: with a `True` default, it renders every member even when the page names some with
`:members: name`. The Cython directives render only the named members.

When there is no default list to extend, because the default is `True` or there is no
default, the `+` is dropped: `:members: +name` then works like `:members: name` and
documents only the named members.

Without a `member-order` key in either layer, the order is `autodoc_member_order` when
autodoc is loaded and `cython_inherit_autodoc_defaults` is `True`; otherwise it is
`alphabetical`.

## Class Structure

Four settings control how classes are rendered. Each defaults to `None`, which means the
matching autodoc setting when autodoc is loaded and `cython_inherit_autodoc_defaults` is
`True`, and otherwise autodoc's default:

| Setting                      | autodoc setting               | Values                        | Default |
| ---------------------------- | ----------------------------- | ----------------------------- | ------- |
| `cython_class_signature`     | `autodoc_class_signature`     | `"mixed"` or `"separated"`    | `mixed` |
| `cython_class_content`       | `autoclass_content`           | `"class"`, `"init"`, `"both"` | `class` |
| `cython_inherit_docstrings`  | `autodoc_inherit_docstrings`  | `True` or `False`             | `True`  |
| `cython_docstring_signature` | `autodoc_docstring_signature` | `True` or `False`             | `True`  |

```python
autodoc_class_signature = "separated"  # used by autodoc and, through None, by Cython
cython_docstring_signature = False     # Cython only
```

Any other value produces one warning at `conf.py`, and the autodoc value or the default
is used instead. [Using autocython](using-autocython.md) describes what each setting does.

## Type Hints

`cython_typehints` and `cython_typehints_description_target` work like autodoc's
`autodoc_typehints` and `autodoc_typehints_description_target`, for Cython declarations.
Each defaults to `None`, which means the autodoc setting when autodoc is loaded and
`cython_inherit_autodoc_defaults` is `True`, and otherwise autodoc's default.

| `cython_typehints`      | Function and class signatures | Variable, field, and property signatures | Type fields in the description |
| ----------------------- | ----------------------------- | ---------------------------------------- | ------------------------------ |
| `"signature"` (default) | With types                    | With types                               | None                           |
| `"description"`         | Without types                 | With types                               | Added                          |
| `"none"`                | Without types                 | Without types                            | None                           |
| `"both"`                | With types                    | With types                               | Added                          |

With `"none"`, Python variables and attributes keep their value: `RATIO: float = 0.5` is
shown as `RATIO = 0.5`.

Every written type is a hint: Python annotations and the Cython types of parameters and
return values (`double value`, `Point p`, `-> str`). A class takes the types of its
constructor parameters and has no return type; a method's `self` or `cls` is not part of
its signature and gets no field;
`void` is no return type.

| `cython_typehints_description_target` | Fields added                                                                                       |
| ------------------------------------- | -------------------------------------------------------------------------------------------------- |
| `"all"` (default)                     | A type for every typed parameter, and a return type                                                |
| `"documented"`                        | A type for parameters with a `:param:` field; a return type only when `:returns:` is written       |
| `"documented_params"`                 | As `"documented"`, but a return type is always added, except `None`                                |

```python
autodoc_typehints = "description"  # used by autodoc and, through None, by Cython
cython_typehints_description_target = "documented"  # Cython only
```

Types are shown as written in the source. `autodoc_typehints_format` does not apply,
because no module is imported and there are no type objects to shorten. Any other value
produces one warning at `conf.py`, and the autodoc value or the default is used instead.
[Using autocython](using-autocython.md) describes how signatures change.

`cython_type_aliases` maps names in Python annotations to the text shown, like autodoc's
`autodoc_type_aliases`. It defaults to `None`, which means `autodoc_type_aliases` when
autodoc is loaded and `cython_inherit_autodoc_defaults` is `True`, and otherwise no
aliases:

```python
cython_type_aliases = {"Vector": "geometry.Vector", "Scalar": "float"}
```

Keys match whole names only; values are shown as written. Only Python annotations change:
Cython types of C declarations and of C-typed `def` parameters keep their spelling. A
mapping with a key or value that is not a string produces one warning at `conf.py` and is
ignored.

## Autosummary Pages

Six settings control the stub pages that `cython:autosummary` generates. Each one
defaults to `None`, which means the matching `autosummary_*` value when
`sphinx.ext.autosummary` is loaded and `cython_inherit_autodoc_defaults` is `True`, and
otherwise Sphinx's default. A value of the wrong type produces one warning at `conf.py`.

| Setting                                 | Sphinx default | Effect                                                                         |
| --------------------------------------- | -------------- | ------------------------------------------------------------------------------ |
| `cython_autosummary_generate`           | `True`         | Scan every page (`True`), only the listed documents, or none (`False`)         |
| `cython_autosummary_generate_overwrite` | `True`         | Rewrite stub pages whose generated content changed; `False` keeps edited ones  |
| `cython_autosummary_context`            | `{}`           | Extra variables for the templates                                              |
| `cython_autosummary_filename_map`       | `{}`           | File names, without the suffix, for qualified names                            |
| `cython_autosummary_imported_members`   | `False`        | List imported names on generated module pages                                  |
| `cython_autosummary_ignore_module_all`  | `True`         | `False` lists only the names in `__all__` on generated module pages            |

```python
cython_autosummary_generate = ["api"]  # only api.rst; other pages are not scanned
cython_autosummary_filename_map = {"package.geometry.Point": "point"}
```

Template directories in `templates_path` are relative to the configuration directory.
Generated pages stay in the source tree; add their directory to `.gitignore` when they
should not be committed. See [Using autocython](using-autocython.md).

## Source Links

`cython_viewcode` adds a `[source]` link after each generated object and writes a
highlighted page of each source file, as `sphinx.ext.viewcode` does for Python modules.
Each page marks the object's whole block (decorators, header, and body) and links back to
its documentation with `[docs]`.

| Value            | Effect                                                         |
| ---------------- | -------------------------------------------------------------- |
| `None` (default) | Links are on exactly when `sphinx.ext.viewcode` is loaded      |
| `True`           | Links are on, with or without `sphinx.ext.viewcode`            |
| `False`          | Links are off, even when `sphinx.ext.viewcode` is loaded       |

Any other value produces one warning at `conf.py`, and links are off.

```python
extensions = ["cython_sphinx_plugin"]
cython_viewcode = True
```

- Pages are written by HTML builders only: not by `singlehtml`, and by epub builders only
  when `viewcode_enable_epub = True`.
- A file's page is `_cython_modules/<path under its source root>.html`, for example
  `_cython_modules/package/geometry.pyx.html`; `_cython_modules/index.html` lists them.
- `viewcode_line_numbers = True` adds line numbers to the pages.
- Nothing is imported or compiled. The pages show the `.pyx` and `.pxd` files that the
  directives already read from `cython_source_roots`.

### Links to a Hosted Repository

Load `sphinx.ext.linkcode` and define `linkcode_resolve` to link each Cython object to
its source in a hosted repository. It is called with the domain `"cython"` for every
Cython object. A resolver usually imports the module to find its source, which a compiled
Cython module does not allow, so the plugin passes the source location in `info`:

| Key           | Value                                                                     |
| ------------- | ------------------------------------------------------------------------- |
| `module`      | The current Cython module, as `cython:module` set it                      |
| `fullname`    | The object's name without the module, for example `Box.area`              |
| `source_file` | The file under its `cython_source_roots` entry, for example `pkg/geo.pyx` |
| `source_path` | The absolute path of the file                                             |
| `lineno`      | The first line of the object's block (decorators, header and body)        |
| `end_lineno`  | The last line of the block                                                |

A value that is not known is `''`: hand-written `cython:*` directives have no source
file, so they pass `module` and `fullname` only. A single-object directive such as
`cython:autofunction:: pkg.geo.norm` on a page without `cython:module` passes `module` as
`''` and the whole dotted name as `fullname`, as the `py` domain does; build URLs from
`source_file`, which is the same either way.

```python
extensions = ["cython_sphinx_plugin", "sphinx.ext.linkcode"]


def linkcode_resolve(domain, info):
    if domain != "cython" or not info["source_file"]:
        return None
    return (
        "https://github.com/<user>/<project>/blob/main/src/"
        f"{info['source_file']}#L{info['lineno']}-L{info['end_lineno']}"
    )
```

- linkcode works with or without `cython_viewcode`. With both on, an object has both
  `[source]` links; set `cython_viewcode = False` to keep only linkcode's.
- An object documented under a public module name (`cython_module_aliases`) reports the
  public `module` and the file it is defined in.
- A project that registered its own `cython` keys with `add_linkcode_domain` before the
  plugin loaded keeps them.

## Events

`cython_autodoc_events = False` stops the `autodoc-process-docstring`,
`autodoc-skip-member`, `autodoc-process-signature`, and `autodoc-process-bases` events for
Cython declarations; the `cython-*` events are always emitted. See
[Events and Extensions](events.md).

## See Also

- [Getting Started](getting-started.md) — installation and initial Sphinx setup
- [Using autocython](using-autocython.md) — declaration and display options
- [Events and Extensions](events.md) — handlers, the autodoc bridge, and napoleon
- [Diagnostics](diagnostics.md) — parser messages and dependency rebuilds
