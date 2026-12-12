# Cython Sphinx Plugin

> Document Cython declarations in Sphinx without importing them for discovery.

The extension runs Cython's own compiler front end over `.pxd` and `.pyx` sources and
renders the declarations it finds through an `autocython` directive and a `cython`
cross-reference domain. Nothing is imported or compiled, so it documents `cdef` functions,
extension types, and fields that runtime introspection cannot see. Keep Sphinx autodoc for
importable Python APIs.

See the [Live Example](example.rst) for real output rendered by these docs.

## Features

- Uses `.pxd` declarations as the API, with docstrings and locations from the matching
  `.pyx`, plus Python functions and classes defined only in the `.pyx`.
- Documents Cython functions, extension types, fields, and Python functions, classes, and
  methods, each with a stable cross-reference target.
- Shortens displayed names on request while keeping fully qualified targets.
- Hides underscore-prefixed and `extern` declarations unless a directive opts in.
- Tracks parsed sources and cimported `.pxd` files for incremental rebuilds.

## Quick Start

Install the extension from PyPI. It requires Python 3.11, Cython 3.1, and Sphinx 9.0.4 or
later; see the [tested combinations](getting-started.md#requirements).

```bash
python -m pip install cython-sphinx-plugin
```

Enable it in `conf.py` and point it at your Cython sources:

```python
extensions = ["cython_sphinx_plugin"]
cython_source_roots = ["../src"]
```

Document a module from an `.rst` page:

```rst
.. autocython:: package.geometry
   :members:
```

or one declaration at a time with `cython:autoclass`, `cython:automethod`,
`cython:autofunction`, and `cython:autodecorator`; see
[Using autocython](using-autocython.md).

[Getting Started](getting-started.md) walks through a complete setup, and the
[Reference](reference.md) lists every option, role, and setting.

```{toctree}
:hidden:
:caption: Documentation

getting-started
configuration
using-autocython
events
example
diagnostics
reference
testing
```
