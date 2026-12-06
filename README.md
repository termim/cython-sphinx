# Cython Sphinx Plugin

> Document Cython declarations in Sphinx without importing them for discovery.

The extension reads Cython source through Cython's compiler parser and exposes
declarations through an `autocython` directive and the `cython` cross-reference domain.
Keep Sphinx autodoc for importable Python APIs and use this extension for declarations
that runtime introspection cannot show.

## Quick Start

Requires Python 3.11 or later. From a project checkout, install the extension:

```bash
python -m pip install .
```

Enable the extension in `conf.py` and configure the directory containing your Cython
modules; see [Getting Started](docs/getting-started.md) for a complete configuration
example.

Then add a directive to an `.rst` page:

```rst
.. autocython:: demo
```

For example, `../src/demo.pxd` can declare `cpdef int add(int left, int right)`. The
extension documents that declaration without importing `demo`.

## Features

- Uses `.pxd` declarations as the API when matching `.pyx` implementations exist.
- Documents Cython functions, extension types, fields, and Python functions/classes
  declared in `.pyx` sources with stable cross-references.
- Supports shortened declaration display names while retaining fully qualified
  cross-reference targets.
- Filters underscore-prefixed and `extern` declarations by default; opt in per directive.
- Tracks parsed sources and cimported `.pxd` files for incremental Sphinx rebuilds.

## Documentation

The documentation is published at https://cython-sphinx-plugin.readthedocs.io/.

| Guide                                        | Description                                             |
| -------------------------------------------- | ------------------------------------------------------- |
| [Getting Started](docs/getting-started.md)   | Install and configure a first Sphinx project            |
| [Configuration](docs/configuration.md)       | Source paths and signature display                      |
| [Using autocython](docs/using-autocython.md) | Declarations, display, and autodoc                      |
| [Live Example](docs/example.rst)             | A sample module rendered by `autocython`                |
| [Diagnostics](docs/diagnostics.md)           | Parser messages, cross-references, and rebuilds         |
| [Reference](docs/reference.md)               | Every option, role, and configuration value             |
| [Testing](docs/testing.md)                   | Run tests, build packages, CI, versioning, and releases |

## License

This project is licensed under the BSD 2-Clause License. See [LICENSE](LICENSE).
