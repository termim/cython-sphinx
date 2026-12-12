[Back to README](../README.md) · [Next Page →](configuration.md)

# Getting Started

## Requirements

The package declares these minimum runtime versions:

| Component | Minimum |
| --------- | ------- |
| Python    | 3.11    |
| Cython    | 3.1     |
| Sphinx    | 9.0.4   |

The implementation drives Cython compiler internals, so the supported range is the
range tested in CI. Every push to `main`, every pull request, and every release tag runs
the full test suite on these combinations:

| Python | Cython       | Sphinx       | Purpose                            |
| ------ | ------------ | ------------ | ---------------------------------- |
| 3.11   | 3.1.0        | 9.0.4        | Declared minimums                  |
| 3.12   | newest 3.2.x | newest 9.1.x | Previous Cython series             |
| 3.11   | newest       | newest 9.0.x | Newest Cython on the oldest Python |
| 3.15   | newest       | newest       | Newest releases                    |

Cython 3.0 is not supported: the plugin uses compiler entry points added in
Cython 3.1. Sphinx 9.1 needs Python 3.12 or later, and Sphinx 9.2 and later need
Python 3.13 or later, so on Python 3.11 you get Sphinx 9.0.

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

## Hosted Builds (Read the Docs)

Because the plugin reads `.pyx` and `.pxd` sources instead of importing the built
modules, the documentation build does not need a C compiler, a build of your extension
modules, or the C libraries they link against. That makes it a good fit for Read the
Docs and other hosted builders. Install only the documentation tools, not your package:

```yaml
# .readthedocs.yaml
version: 2

build:
  os: ubuntu-24.04
  tools:
    python: "3.13"

python:
  install:
    - requirements: docs/requirements.txt

sphinx:
  configuration: docs/conf.py
```

```text
# docs/requirements.txt
sphinx>=9.0.4
cython-sphinx-plugin
```

Point `cython_source_roots` at the source tree in the checkout, as in
[Enable the Extension](#enable-the-extension). Keep in mind:

- Cython itself is still installed, as a dependency of the plugin; it is a pure Python
  install and compiles nothing.
- Cimported `.pxd` files must be found. Cython's own `libc` and `cpython` declarations
  ship with Cython; for another package's `.pxd` files, install that package or add the
  directory that contains it to `cython_include_dirs`.
- `cimport numpy` needs NumPy's own `.pxd` files: Cython ships only `numpy/math.pxd`,
  and without them the module fails to parse with `'numpy.pxd' not found`. Add `numpy`
  to `docs/requirements.txt` (a binary wheel; nothing is compiled), and Cython finds its
  declarations on the Python path. Without installing NumPy, add the directory that
  contains the `numpy` package to `cython_include_dirs` instead. `numpy.get_include()`
  does not help here: it returns NumPy's C header directory, not its `.pxd` files.
- Sphinx autodoc still imports the modules it documents. If a pure Python module
  imports one of your extension modules, document it with the `cython:auto*`
  directives or list the extension in `autodoc_mock_imports`.
- If `conf.py` reads the version from your installed package, read it another way,
  for example from a file in the source tree.

## See Also

- [Configuration](configuration.md) — source paths and `.pxd`/`.pyx` selection
- [Using autocython](using-autocython.md) — directives and declaration visibility
- [Testing](testing.md) — test and package-build commands
