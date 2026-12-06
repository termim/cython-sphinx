[← Previous Page](diagnostics.md) · [Back to README](../README.md)

# Testing

Install the development dependencies from the repository root:

```bash
python -m pip install -e ".[dev]"
```

Run the unit, Sphinx integration, serial/parallel, and incremental-rebuild tests:

```bash
.venv/bin/python -P -m pytest
```

Build both package formats; the command writes distributions under `dist/`:

```bash
.venv/bin/python -P -m build --no-isolation --wheel --sdist
```

The test suite builds temporary Sphinx projects with warnings treated as errors, except
for a test that explicitly asserts the expected missing-cimport warning. It also compares
serial and two-worker builds to verify equivalent targets and cross-references while
exercising the extension's parallel-read support.

To collect coverage the way CI does:

```bash
python -m pip install pytest-cov
.venv/bin/python -P -m pytest --cov=cython_sphinx_plugin --cov-report=term-missing
```

## Make Shortcuts

The root `Makefile` wraps these commands. It uses `.venv/bin/python` when that interpreter
exists:

| Command                         | Runs                                         |
| ------------------------------- | -------------------------------------------- |
| `make install`                  | Editable install with dev dependencies       |
| `make test` / `make test-cover` | Test suite / with coverage                   |
| `make docs`                     | Sphinx HTML build with `-W`                  |
| `make build`                    | Wheel and sdist into `dist/`                 |
| `make audit`                    | `pip-audit` and Bandit, as in `security.yml` |
| `make ci`                       | `test`, `build`, and `docs`                  |

Run `make help` to list every target.

## Continuous Integration

GitHub Actions workflows live in `.github/workflows/`:

| Workflow       | Trigger                               | What it checks                                                                                   |
| -------------- | ------------------------------------- | ------------------------------------------------------------------------------------------------ |
| `tests.yml`    | Push to `main`, pull requests         | `pytest` with coverage on Python 3.11 and 3.15                                                   |
| `build.yml`    | Push to `main`, pull requests         | Wheel and sdist build, and documentation build with `-W`                                         |
| `security.yml` | Push to `main`, pull requests, weekly | `pip-audit`, Bandit scan of `src/`, dependency review                                            |
| `publish.yml`  | Tag `v*`                              | Tests, a check that the tag matches the `pyproject.toml` version, then build and publish to PyPI |

To release, set `version` in `pyproject.toml`, then push a matching tag such as `v1.0.0`.

## See Also

- [Getting Started](getting-started.md) — install the runtime package
- [Diagnostics](diagnostics.md) — interpret parser and Sphinx messages
- [Configuration](configuration.md) — source roots and include directories
