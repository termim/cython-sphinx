# Cython Sphinx Plugin

> Document Cython declarations in Sphinx without importing them for discovery.

The extension reads Cython source through Cython's compiler parser and exposes
declarations through an `autocython` directive and the `cython` cross-reference domain.
Keep Sphinx autodoc for importable Python APIs and use this extension for declarations
that runtime introspection cannot show.

## Quick Start

Requires Python 3.11, Cython 3.1, and Sphinx 9.0.4 or later; see the
[tested combinations](https://cython-sphinx-plugin.readthedocs.io/en/latest/getting-started.html#requirements).
Install the extension from PyPI:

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
- Documents Cython functions, extension types, fields, properties, module variables,
  structs, unions, enums, ctypedefs, and Python functions, classes, exceptions, module
  variables, and class and instance attributes, with stable cross-references and a
  Cython Module Index.
- Reads `#:` doc comments for C declarations, which Cython keeps no docstrings for, and
  `#:` comments and docstrings after Python assignments, as autodoc does.
- Documents one declaration at a time with `cython:autoclass`, `cython:autofunction`,
  `cython:autodata`, `cython:autotype`, and the other `cython:auto*` directives,
  alongside autodoc's directives; `cython:automodule` is an alias of `autocython`.
- Shows method kinds on signatures as the Python domain does (`static`, `classmethod`,
  `abstractmethod`, `final`), and documents decorators with `cython:autodecorator`.
- Documents each fused function once and fused types with their member types, shows
  `typing.overload` signatures, reads `# type:` comments, and applies
  `autodoc_type_aliases`.
- Summarizes declarations in `cython:autosummary` tables and generates a stub page for
  each, as `sphinx.ext.autosummary` does, without importing anything.
- Supports shortened declaration display names while retaining fully qualified
  cross-reference targets, which the `any` role also finds; types in signatures, and data
  values that name a documented object, link to their documentation.
- Selects and orders members with autodoc's options and defaults (`:members:`,
  `:undoc-members:`, `:private-members:`, `autodoc_default_options`, ...).
- Nests members inside their class and follows autodoc for classes: `:show-inheritance:`,
  `:inherited-members:`, constructor signatures, `class-doc-from`, inherited docstrings,
  and signatures read from docstrings.
- Follows autodoc for modules and signatures: `__all__`, `:imported-members:`,
  `autodoc_typehints` (types in signatures or descriptions), `:no-value:`, and
  `:annotation:`.
- Emits autodoc-compatible events, so napoleon and other autodoc docstring, signature,
  and bases handlers apply to Cython declarations.
- Adds `[source]` links and highlighted source pages, like `sphinx.ext.viewcode`,
  without importing modules, and passes each object's source file and lines to
  `sphinx.ext.linkcode`.
- Tracks parsed sources and cimported `.pxd` files for incremental Sphinx rebuilds.
- Builds on Read the Docs and other hosted builders without compiling the extension
  modules or installing the C libraries they link against.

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
