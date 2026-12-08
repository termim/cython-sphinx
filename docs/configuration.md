[← Previous Page](getting-started.md) · [Back to README](../README.md) ·
[Next Page →](using-autocython.md)

# Configuration

Configure these values in Sphinx's `conf.py`. The path settings accept a list or tuple of
existing directory paths; relative paths are resolved from the configuration directory.

| Setting                           | Default                                | Purpose                                                     |
| --------------------------------- | -------------------------------------- | ----------------------------------------------------------- |
| `cython_source_roots`             | Sphinx source directory                | Find modules named by `autocython`                          |
| `cython_include_dirs`             | Empty                                  | Resolve Cython `cimport` dependencies                       |
| `cython_signature_style`          | `qualified`                            | Display qualified or shortened declaration names            |
| `cython_default_options`          | Empty                                  | Default directive options                                   |
| `cython_inherit_autodoc_defaults` | `True`                                 | Start from `autodoc_default_options`                        |
| `cython_autodoc_events`           | `True`                                 | Also emit `autodoc-process-docstring` and skip events       |
| `cython_class_signature`          | `None` (autodoc's value, else `mixed`) | Constructor parameters after the class name, or as a member |
| `cython_class_content`            | `None` (autodoc's value, else `class`) | Class docstring from the class, `__init__`, or both         |
| `cython_inherit_docstrings`       | `None` (autodoc's value, else `True`)  | Take blank docstrings from base classes                     |
| `cython_docstring_signature`      | `None` (autodoc's value, else `True`)  | Read signatures from the first docstring lines              |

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
`.pyx` provide implementation docstrings and source locations. Python `def` functions,
Python classes, and Python `def` methods, which a `.pxd` cannot declare, are taken from
the `.pyx` and documented after the `.pxd` declarations. If only one file exists, that
file is used. Imported modules are
dependencies, not additional modules to document.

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
   is `True`. Keys that the Cython directives do not support, such as
   `imported-members`, are ignored.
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

The supported keys are `members`, `undoc-members`, `private-members`, `special-members`,
`exclude-members`, `member-order`, `no-index`, `no-index-entry`, `show-inheritance`,
`inherited-members`, `class-doc-from`, and the Cython-only `extern-members`. A default
applies only to directives that accept the option: `cython:automethod` and
`cython:autofunction` take only `no-index` and `no-index-entry`, and `autocython` does
not take `class-doc-from`.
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

## Events

`cython_autodoc_events = False` stops the `autodoc-process-docstring` and
`autodoc-skip-member` events for Cython declarations; the `cython-*` events are always
emitted. See [Events and Extensions](events.md).

## See Also

- [Getting Started](getting-started.md) — installation and initial Sphinx setup
- [Using autocython](using-autocython.md) — declaration and display options
- [Events and Extensions](events.md) — handlers, the autodoc bridge, and napoleon
- [Diagnostics](diagnostics.md) — parser messages and dependency rebuilds
