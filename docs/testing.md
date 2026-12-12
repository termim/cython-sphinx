[← Previous Page](reference.md) · [Back to README](../README.md)

# Testing

Install the development dependencies from the repository root:

```bash
python -m pip install -e ".[dev]"
```

Run the unit, Sphinx integration, serial/parallel, and incremental-rebuild tests:

```bash
.venv/bin/python -P -m pytest
```

Most of the run time is Sphinx builds, which are independent of each other. To run the
tests in parallel with `pytest-xdist` (a dev dependency), one worker per CPU core:

```bash
.venv/bin/python -P -m pytest -n auto --dist loadfile
```

`--dist loadfile` keeps the tests of one file on one worker. `test_docs.py` builds the
project's own `docs/` tree and writes stub pages into `docs/generated/`, so its tests
must not run at the same time as each other. `make test` runs the suite this way.

Build both package formats; the command writes distributions under `dist/`:

```bash
.venv/bin/python -P -m build --no-isolation --wheel --sdist
```

The test suite builds temporary Sphinx projects with warnings treated as errors, except
for a test that explicitly asserts the expected missing-cimport warning. It also compares
serial and two-worker builds to verify equivalent targets and cross-references while
exercising the extension's parallel-read support.

To collect coverage the way CI does (`pytest-cov` is a dev dependency):

```bash
.venv/bin/python -P -m pytest -n auto --dist loadfile --cov=cython_sphinx_plugin --cov-report=term-missing
```

Most of the `sphinx/` layer runs inside the Sphinx builds the tests start as
subprocesses. `[tool.coverage.run]` in `pyproject.toml` sets `patch = ["subprocess"]`,
so coverage measures those processes too and merges their data; without it the layer
appears mostly unmeasured. `make test-cover` runs the suite in parallel with coverage and
writes `coverage.xml`.

## Make Shortcuts

The root `Makefile` wraps these commands. It uses `.venv/bin/python` when that interpreter
exists:

| Command                         | Runs                                         |
| ------------------------------- | -------------------------------------------- |
| `make install`                  | Editable install with dev dependencies       |
| `make version`                  | Git-derived and installed package versions   |
| `make test` / `make test-cover` | Test suite in parallel / with coverage       |
| `make docs`                     | Sphinx HTML build with `-W`                  |
| `make build`                    | Wheel and sdist into `dist/`                 |
| `make audit`                    | `pip-audit` and Bandit, as in `security.yml` |
| `make ci`                       | `test`, `build`, and `docs`                  |

Run `make help` to list every target.

## Continuous Integration

GitHub Actions workflows live in `.github/workflows/`:

| Workflow       | Trigger                               | What it checks                                                                                                                 |
| -------------- | ------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `tests.yml`    | Push to `main`, pull requests         | `pytest` on four Python, Cython and Sphinx combinations; coverage from the newest one                                          |
| `build.yml`    | Push to `main`, pull requests         | Wheel and sdist build, and documentation build with `-W`                                                                       |
| `security.yml` | Push to `main`, pull requests, weekly | `pip-audit`, Bandit scan of `src/`, dependency review                                                                          |
| `publish.yml`  | Tag `v*`                              | Tests on the same matrix, build, a check that the built version matches the tag, publish to PyPI, then create a GitHub release |

### Compatibility Matrix

`tests.yml` and the test job of `publish.yml` share one matrix. Each entry installs
the package with its `dev` extras and the entry's `pins`, prints the installed
Python, Cython and Sphinx versions, and runs the suite. The `minimum` entry pins the
minimums declared in `pyproject.toml`; `tests/test_tests_workflow.py` fails if the
two drift apart or if the workflows' matrices differ. See
[Getting Started](getting-started.md#requirements) for the combinations.

To run one entry locally, use a separate virtual environment, for example the
minimum one:

```bash
python3.11 -m venv /tmp/csp-min
/tmp/csp-min/bin/python -m pip install -e ".[dev]" Cython==3.1.0 Sphinx==9.0.4
/tmp/csp-min/bin/python -P -m pytest -n auto --dist loadfile
```

## Versioning and Releases

The package version comes from git tags through `setuptools_scm`; `pyproject.toml` has no
static version. At runtime, `cython_sphinx_plugin.__version__`, the Sphinx extension
metadata, and the documentation `release` all read the installed distribution's version.

| Checkout state          | Version                           |
| ----------------------- | --------------------------------- |
| On tag `v1.0.0`, clean  | `1.0.0`                           |
| N commits after the tag | `1.0.0.postN+g<hash>`             |
| Uncommitted changes     | adds `.d<date>` to the local part |
| No tags yet             | `0.0.postN+g<hash>`               |

To release, push a tag such as `v1.0.0` from a clean checkout of the commit to publish.
The publish workflow fails if the built version differs from the tag.

After the PyPI upload succeeds, the workflow creates a GitHub release for the tag. It uses
GitHub's generated release notes and attaches the wheel and sdist. Tags with a pre-release
or dev part (`a`, `b`, `rc`, `.dev`, for example `v1.1.0rc1`) are marked as pre-releases.
Re-running the job for an existing release re-uploads the files instead of failing.

An editable install records the version when it is installed. Run `make install` again
after committing or tagging to refresh it; `make version` shows both values.

## See Also

- [Getting Started](getting-started.md) — install the runtime package
- [Diagnostics](diagnostics.md) — interpret parser and Sphinx messages
- [Configuration](configuration.md) — source roots and include directories
