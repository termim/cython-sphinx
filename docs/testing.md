[← Previous Page](diagnostics.md) · [Back to README](../README.md)

# Testing

Install the development dependencies from the repository root:

```bash
python -m pip install -e ".[dev]"
```

Run the unit, Sphinx integration, serial/parallel, and incremental-rebuild
tests:

```bash
.venv/bin/python -P -m pytest
```

Build both package formats; the command writes distributions under `dist/`:

```bash
.venv/bin/python -P -m build --no-isolation --wheel --sdist
```

The test suite builds temporary Sphinx projects with warnings treated as errors,
except for a test that explicitly asserts the expected missing-cimport warning.
It also compares serial and two-worker builds to verify equivalent targets and
cross-references while exercising the extension's parallel-read support.

## See Also

- [Getting Started](getting-started.md) — install the runtime package
- [Diagnostics](diagnostics.md) — interpret parser and Sphinx messages
- [Configuration](configuration.md) — source roots and include directories
