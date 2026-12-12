[← Previous Page](using-autocython.md) · [Back to README](../README.md) ·
[Next Page →](example.rst)

# Events and Extensions

The directives emit Sphinx events that let an extension edit docstrings, signatures, and
class bases and decide which members are rendered. The events take the same arguments as
autodoc's events, so handlers written for autodoc, such as `sphinx.ext.napoleon`, also
work for Cython declarations.

## Events

| Event                      | Arguments                                  | Return                            | Emitted for                                   |
| -------------------------- | ------------------------------------------ | --------------------------------- | --------------------------------------------- |
| `cython-skip-member`       | `app, what, name, obj, skip, options`      | `True` skip, `False` keep, `None` | Each member candidate                         |
| `cython-process-docstring` | `app, what, name, obj, options, lines`     | Nothing; edit `lines` in place    | The module docstring and each rendered object |
| `cython-process-signature` | `app, what, name, obj, options, signature` | A new signature string, or `None` | Each rendered object                          |
| `cython-process-bases`     | `app, name, obj, options, bases`           | Nothing; edit `bases` in place    | Each class rendered with `show-inheritance`   |

Connect handlers in `conf.py` or in an extension:

```python
def add_note(app, what, name, obj, options, lines):
    if what == "module":
        lines.extend(["", "Generated from the Cython sources."])


def setup(app):
    app.connect("cython-process-docstring", add_note)
```

## Arguments

- `obj` is always `None`: the module is never imported, so there is no object.
- `name` is the fully qualified name (`package.geometry.Point.norm`) for
  `cython-process-docstring` and `cython-process-signature`, and the member's own name
  (`norm`) for `cython-skip-member`, as in autodoc.
- `what` is the kind of the object for `cython-process-docstring` and
  `cython-process-signature` (see the table below). For `cython-skip-member` it is the
  kind of the member's parent, `module` or `class`, as in autodoc.
- `options` is a read-only object with autodoc's attribute names: `members`,
  `undoc_members`, `private_members`, `special_members`, `exclude_members`,
  `inherited_members`, `show_inheritance`, `member_order`, `ignore_module_all`,
  `imported_members`, `no_value`, `annotation`, `no_index`, and `noindex`. Any other
  attribute reads as `None`. `options.domain` is `"cython"`, so a handler can tell
  Cython declarations from autodoc's.
- `skip` is the decision of the member rules in
  [Using autocython](using-autocython.md). A module member left out because `__all__`
  does not list it arrives with `skip` set to `True`; a handler that returns `False`
  renders it.
- `lines` is the docstring split into lines, with its indentation removed as autodoc
  does.
- `signature` is the full Cython signature written to the page, such as
  `cpdef double package.geometry.distance(Point a, Point b)`. With
  `cython_typehints = "description"` or `"none"` it is the signature without types. A
  class signature includes the constructor parameters; a signature read from the
  docstring is passed as rendered, once per signature line.
- `bases` is a list of strings: the qualified name of each base found as a Cython
  class, the written name of any other base, or `["object"]` for a class without bases.
  Each entry is rendered as a `:cython:base:` reference when it names a base that was
  found (a link when that base is documented, else plain text), as is when it contains
  reStructuredText (a backquote), and otherwise as a `:py:class:` reference.

| Declaration                                                         | `what`      |
| ------------------------------------------------------------------- | ----------- |
| Module docstring                                                    | `module`    |
| Extension type or Python class                                      | `class`     |
| Struct, union, or enum                                              | `class`     |
| Exception class                                                     | `exception` |
| Module-level function                                               | `function`  |
| Function documented with `cython:autodecorator`                     | `decorator` |
| Method                                                              | `method`    |
| Field, Python class or instance attribute, or value of a named enum | `attribute` |
| Property                                                            | `property`  |
| Module variable (`cdef` or Python), or value of an anonymous enum   | `data`      |
| `ctypedef`                                                          | `type`      |

These are autodoc's names, so a handler written for autodoc sees a struct or enum as the
class that owns its fields or values. For `cython-skip-member`, the parent of a field or
enum value is `class`.

## Order of Handlers

For a member, `cython-skip-member` handlers run first; the first handler that returns
`True` or `False` decides. When none decides and `cython_autodoc_events` is `True` (the
default), `autodoc-skip-member` is emitted with the same arguments. When no handler
decides, the member rules decide. `cython-skip-member` is not emitted for the module
docstring or for the target of `cython:autoclass`, `cython:automethod`,
`cython:autofunction`, and `cython:autodecorator`, which is always rendered.

For a docstring, all `cython-process-docstring` handlers run, then all
`autodoc-process-docstring` handlers when `cython_autodoc_events` is `True`. All handlers
receive the same `lines` list.

For a signature, the first string a `cython-process-signature` handler returns replaces
the signature. Then, when `cython_autodoc_events` is `True`, `autodoc-process-signature`
is emitted with autodoc's arguments `app, what, name, obj, options, args, retann`: `obj`
is `None`, `args` is the parameter list with its parentheses (`"(x: float)"`, or `None`
for a declaration without one), without a method's `self` or `cls` as with autodoc, and
`retann` is the text after `->`, else `""`. The
Cython return type of a `cdef` or `cpdef` function is part of the signature before the
name, not a `retann`. The first `(args, retann)` pair a handler returns is applied; a
return annotation is added only to a `def` or class signature.

```python
def name_the_unit(app, what, name, obj, options, args, retann):
    if getattr(options, "domain", None) == "cython" and name.endswith(".length"):
        return args, "Metres"
    return None
```

All `cython-process-bases` handlers run, each editing the same list; then, when
`cython_autodoc_events` is `True`, all `autodoc-process-bases` handlers edit it. Unlike
autodoc, the list holds base **names** (strings), not class objects.

```python
def hide_mixins(app, name, obj, options, bases):
    bases[:] = [base for base in bases if not base.endswith("Mixin")]


def setup(app):
    app.connect("cython-process-bases", hide_mixins)
```

A handler result of the wrong type (a `cython-process-signature` result that is not a
string, or an `autodoc-process-signature` result that is not an `(args, retann)` pair)
produces a warning, and the signature is not changed.

Handlers can connect to the `autodoc-*` events only when `sphinx.ext.autodoc` is loaded
(napoleon loads it); the `cython-*` events need no other extension. Set
`cython_autodoc_events = False` in `conf.py` to keep autodoc handlers away from Cython
declarations.

A handler that raises an exception fails the build, as for any Sphinx event. When a
docstring handler changes the number of lines, warnings from that docstring are reported
at the docstring's first source line.

To make an autodoc handler skip Cython declarations, test the domain:

```python
def skip_internal(app, what, name, obj, skip, options):
    if getattr(options, "domain", None) == "cython":
        return None  # leave Cython members to the member rules
    return name.startswith("internal_") or None
```

## napoleon

Add napoleon to the extensions; Google and NumPy style docstrings in Cython sources are
then converted like Python docstrings:

```python
extensions = ["sphinx.ext.autodoc", "sphinx.ext.napoleon", "cython_sphinx_plugin"]
```

napoleon handles `autodoc-skip-member` too. It reads `obj.__doc__` to find out whether a
member is documented, and since `obj` is `None` the answer depends on the Python version.
On Python 3.13 and later `None` has a docstring, so napoleon treats every module-level
member as documented: with `napoleon_include_private_with_doc`,
`napoleon_include_special_with_doc`, or `napoleon_include_init_with_doc` set to `True`,
it renders private, special, or `__init__` module members even without a docstring. On
Python 3.11 and 3.12 `None.__doc__` is `None`, so napoleon treats every module-level
member as undocumented and these settings have no effect. Class members are not affected.

To keep the member rules for Cython members while using these settings, decide in a
`cython-skip-member` handler, which runs before napoleon's handler:

```python
def keep_cython_rules(app, what, name, obj, skip, options):
    return skip  # True or False: napoleon's autodoc-skip-member handler is not called


def setup(app):
    app.connect("cython-skip-member", keep_cython_rules)
```

`cython_autodoc_events = False` also stops napoleon's skip handler, but it stops its
docstring conversion as well.

## See Also

- [Using autocython](using-autocython.md) — member options and rules
- [Configuration](configuration.md) — `cython_autodoc_events` and default options
- [Reference](reference.md) — every option, event, and setting
