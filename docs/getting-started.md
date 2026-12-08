[Back to README](../README.md) · [Next Page →](configuration.md)

# Getting Started

## Requirements

The package declares these minimum runtime versions:

| Component | Minimum |
|-----------|---------|
| Python | 3.11 |
| Cython | >3.0 |
| Sphinx | 9.0.4 |

The implementation uses Cython compiler internals. It has been validated with
Cython 3.3.2 and Sphinx 9.0.4 on Python 3.11, and with Cython 3.3.2 and
Sphinx 9.1.1 on Python 3.12. Other versions are constrained by the declared
dependencies, not by a broader compatibility guarantee.

## Install

Install the extension from PyPI:

```bash
python -m pip install cython-sphinx-plugin
```

To work on the extension itself, install it from a checkout of the repository with the
test and build tools; see [Testing](testing.md):

```bash
python -m pip install -e ".[dev]"
```

## Enable the Extension

Add the extension and the source locations to your Sphinx `conf.py`:

```python
extensions = ["sphinx.ext.autodoc", "cython_sphinx_plugin"]
cython_source_roots = ["../src"]
cython_include_dirs = ["../include"]
```

These relative paths are resolved from the directory containing `conf.py`.
See [Configuration](configuration.md) for defaults and source-selection rules.

Add an `autocython` directive to an `.rst` page:

```rst
.. autocython:: demo
   :members:
   :undoc-members:
```

As with autodoc's `automodule`, `:members:` renders the module's members, and
`:undoc-members:` includes those without a docstring; see
[Using autocython](using-autocython.md).

The module name is qualified by its path under a configured source root. For
example, `src/demo.pxd` or `src/demo.pyx` is documented as `demo`; a file at
`src/package/demo.pxd` is documented as `package.demo`.

## Build the Documentation

From your Sphinx project root, with `conf.py` and source pages under `docs/`,
run Sphinx with warnings treated as errors:

```bash
python -P -m sphinx -W -b html docs docs/_build/html
```

`-P` keeps the current directory off the import path, which helps avoid a local
top-level Sphinx checkout shadowing the installed Sphinx package.

## See Also

- [Configuration](configuration.md) — source paths and `.pxd`/`.pyx` selection
- [Using autocython](using-autocython.md) — directives and declaration visibility
- [Testing](testing.md) — test and package-build commands
