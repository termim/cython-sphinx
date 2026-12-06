[← Previous Page](getting-started.md) · [Back to README](../README.md) · [Next Page →](using-autocython.md)

# Configuration

Configure these values in Sphinx's `conf.py`. Both settings accept a list or
tuple of existing directory paths; relative paths are resolved from the
configuration directory. The signature display setting accepts one of two
string values.

| Setting | Default | Purpose |
|---------|---------|---------|
| `cython_source_roots` | Sphinx source directory | Find modules named by `autocython` |
| `cython_include_dirs` | Empty | Resolve Cython `cimport` dependencies |
| `cython_signature_style` | `qualified` | Display qualified or shortened declaration names |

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

## See Also

- [Getting Started](getting-started.md) — installation and initial Sphinx setup
- [Using autocython](using-autocython.md) — declaration and display options
- [Diagnostics](diagnostics.md) — parser messages and dependency rebuilds
