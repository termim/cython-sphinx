# Cython Sphinx Plugin

> Document Cython declarations in Sphinx without importing them for discovery.

The extension reads Cython source through Cython's compiler parser and exposes
declarations through an `autocython` directive and the `cython` cross-reference domain.
Keep Sphinx autodoc for importable Python APIs and use this extension for declarations
that runtime introspection cannot show.

## Quick Start

Requires Python 3.11 or later. Install the extension from PyPI:

```bash
python -m pip install cython-sphinx-plugin
```

Enable the extension in `conf.py` and configure the directory containing your Cython
modules; see
[Getting Started](https://cython-sphinx-plugin.readthedocs.io/en/latest/getting-started.html)
for a complete configuration example.

Then add a directive to an `.rst` page:

```rst
.. autocython:: demo
   :members:
   :undoc-members:
```

For example, `../src/demo.pxd` can declare `cpdef int add(int left, int right)`. The
extension documents that declaration without importing `demo`.

## Features

- Uses `.pxd` declarations as the API when matching `.pyx` implementations exist.
- Documents Cython functions, extension types, fields, and Python functions/classes
  declared in `.pyx` sources with stable cross-references.
- Documents one class, method, or function at a time with `cython:autoclass`,
  `cython:automethod`, and `cython:autofunction`, alongside autodoc's directives.
- Supports shortened declaration display names while retaining fully qualified
  cross-reference targets.
- Selects and orders members with autodoc's options and defaults (`:members:`,
  `:undoc-members:`, `:private-members:`, `autodoc_default_options`, ...).
- Nests members inside their class and follows autodoc for classes: `:show-inheritance:`,
  `:inherited-members:`, constructor signatures, `class-doc-from`, inherited docstrings,
  and signatures read from docstrings.
- Emits autodoc-compatible events, so napoleon and other autodoc handlers apply to
  Cython docstrings.
- Tracks parsed sources and cimported `.pxd` files for incremental Sphinx rebuilds.

## Documentation

The documentation is published at https://cython-sphinx-plugin.readthedocs.io/.

| Guide                                                                                           | Description                                             |
| ----------------------------------------------------------------------------------------------- | ------------------------------------------------------- |
| [Getting Started](https://cython-sphinx-plugin.readthedocs.io/en/latest/getting-started.html)   | Install and configure a first Sphinx project            |
| [Configuration](https://cython-sphinx-plugin.readthedocs.io/en/latest/configuration.html)       | Source paths, default options, and signature display    |
| [Using autocython](https://cython-sphinx-plugin.readthedocs.io/en/latest/using-autocython.html) | Members, options, single objects, and autodoc           |
| [Events and Extensions](https://cython-sphinx-plugin.readthedocs.io/en/latest/events.html)      | Event handlers, the autodoc bridge, and napoleon        |
| [Live Example](https://cython-sphinx-plugin.readthedocs.io/en/latest/example.html)              | Sample modules rendered by the directives               |
| [Diagnostics](https://cython-sphinx-plugin.readthedocs.io/en/latest/diagnostics.html)           | Parser messages, cross-references, and rebuilds         |
| [Reference](https://cython-sphinx-plugin.readthedocs.io/en/latest/reference.html)               | Every option, role, and configuration value             |
| [Testing](https://cython-sphinx-plugin.readthedocs.io/en/latest/testing.html)                   | Run tests, build packages, CI, versioning, and releases |

## License

This project is licensed under the BSD 2-Clause License. See
[LICENSE](https://github.com/termim/cython-sphinx/blob/main/LICENSE).
