# AGENTS.md

> Maintenance note: Keep this project map concise and update it when the project structure
> changes significantly.

## Project Overview

Cython Sphinx Plugin (`cython-sphinx-plugin`): a Sphinx extension that documents Cython
`.pxd`/`.pyx` declarations by running Cython's compiler front end, without importing or
compiling the documented modules. See `.ai-factory/DESCRIPTION.md` for details.

## Tech Stack

- **Programming language:** Python 3.11+ (drives the Cython compiler; ships no compiled
  modules)
- **Framework:** Sphinx >= 9.0.4 extension API; Cython >= 3.1 compiler internals
- **Database:** None
- **ORM:** None

## Project Structure

```text
src/
└── cython_sphinx_plugin/
    ├── __init__.py    # Re-exports setup() as the Sphinx extension entry point
    ├── cython_core/   # Cython compiler adapter (parser.py), #: doc comments (doc_comments.py), assignment values and docstrings (assignment_text.py), # type: comments (type_comments.py), function headers as written (function_headers.py), Python data (python_data.py), signature text (signatures.py), source blocks (source_blocks.py), per-build parse cache (parse_cache.py), frozen records (model.py); no Sphinx imports
    ├── services/      # Source resolution, member selection (__all__, imported members), inheritance, class content, type hints, type aliases, module aliases (public module names), Python visibility (python_visibility.py), default options, autosummary lookup and member lists, parse cache controls; no Sphinx imports
    └── sphinx/        # setup(), config values, events, autocython directives, rendering, type hint fields, cython domain (with `:canonical:` aliases), py domain bridge for Python-visible objects (python_domain.py), cython:autosummary table and stub generation (templates/cython_autosummary/), [source] links and pages (source_links.py), linkcode keys and attributes (linkcode.py), type and value names in signatures (signature_types.py), parse cache lifecycle and verbose summary (parse_cache.py)
tests/                 # Parser, signatures, function headers and signatures as written, method receivers, module names, doc comments, assignment texts, Python data and its rendering, declaration kinds, method kinds, fused functions and types, overloads and type comments, type aliases, resolver, member filtering and module selection, inheritance, class content, type hints, option defaults, module aliases, canonical names, public module names and their autosummary tables, events and autodoc bridges, the any role, decorator directives, directive and module options, class structure, module and kind directives, current module and cython:obj, autosummary service, table and stub generation, source blocks, source links and pages, linkcode links, signature types and links, value links, Python visibility, the py domain bridge and short py roles, parse cache, Sphinx integration, package-build, publish-workflow and tests-workflow tests
docs/                  # MyST user guides, example.rst + example/ live autocython and autosummary sample (docs/_build/ and docs/generated/ are generated output)
.github/workflows/     # tests, build, security, PyPI publish
.ai-factory/           # AI Factory config, description, architecture, rules, plans
.claude/skills/        # aif* workflow skills plus project skills (sphinx-extension, cython-compiler)
.agents/skills/        # Mirror of AI Factory skills for other agents
.mcp.json              # Local MCP servers (github); gitignored
cython/, sphinx/, pymssql/  # Local untracked upstream checkouts used as reference only; not part of the package
```

## Key Entry Points

| File                                                                | Purpose                                                                       |
| ------------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| `pyproject.toml`                                                    | Package metadata, dependencies, pytest settings                               |
| `Makefile`                                                          | Dev commands: `make test`, `make docs`, `make build`, `make ci` (`make help`) |
| `src/cython_sphinx_plugin/_metadata.py`                             | `__version__` from installed metadata (setuptools_scm git-tag version)        |
| `src/cython_sphinx_plugin/sphinx/setup.py`                          | Sphinx `setup()`: registers config, domain, directives                        |
| `src/cython_sphinx_plugin/sphinx/config.py`                         | `cython_*` config values and search-path resolution                           |
| `src/cython_sphinx_plugin/sphinx/directives.py`                     | `autocython`, `cython:automodule`, and the `cython:auto*` directives          |
| `src/cython_sphinx_plugin/sphinx/rendering.py`                      | Generate nested domain directives: signatures, Bases line, docstrings         |
| `src/cython_sphinx_plugin/sphinx/domains.py`                        | `cython` domain: objects, `cython:module`, module index, xrefs, merge         |
| `src/cython_sphinx_plugin/sphinx/events.py`                         | `cython-*` events and the `autodoc-*` bridge                                  |
| `src/cython_sphinx_plugin/sphinx/autosummary.py`                    | `cython:autosummary` table and hidden toctree                                 |
| `src/cython_sphinx_plugin/sphinx/autosummary_generate.py`           | Scan pages and write autosummary stub pages from templates                    |
| `src/cython_sphinx_plugin/sphinx/source_links.py`                   | [source] links and `_cython_modules/` pages                                   |
| `src/cython_sphinx_plugin/services/cython_documentation_service.py` | Resolve, parse, select, and order one module's members                        |
| `src/cython_sphinx_plugin/services/inheritance.py`                  | Resolve bases, linearize, inherit members and docstrings                      |
| `src/cython_sphinx_plugin/services/class_content.py`                | Class signature, class docstring, and docstring signatures                    |
| `src/cython_sphinx_plugin/services/option_defaults.py`              | Resolve and merge autodoc-style default options                               |
| `src/cython_sphinx_plugin/services/source_resolver.py`              | Cython module source lookup                                                   |
| `src/cython_sphinx_plugin/services/type_aliases.py`                 | Apply `cython_type_aliases` to Python annotations                             |
| `src/cython_sphinx_plugin/cython_core/parser.py`                    | Cython compiler adapter                                                       |
| `src/cython_sphinx_plugin/cython_core/doc_comments.py`              | Read `#:` doc comments for C declarations                                     |
| `src/cython_sphinx_plugin/cython_core/assignment_text.py`           | Read assignment values and the docstrings after them                          |
| `src/cython_sphinx_plugin/cython_core/python_data.py`               | Python module variables, class and instance attributes                        |
| `src/cython_sphinx_plugin/cython_core/type_comments.py`             | Read PEP 484 `# type:` function comments                                      |
| `src/cython_sphinx_plugin/cython_core/function_headers.py`          | Read function headers as written: parameters, defaults, except clauses        |
| `src/cython_sphinx_plugin/cython_core/source_blocks.py`             | Find each declaration's source block                                          |
| `src/cython_sphinx_plugin/cython_core/model.py`                     | Declaration and diagnostic records                                            |
| `tests/conftest.py`, `tests/support.py`                             | Isolated project fixtures and subprocess Sphinx builds                        |

## Documentation

| Document         | Path                       | Description                                 |
| ---------------- | -------------------------- | ------------------------------------------- |
| README           | `README.md`                | Project landing page                        |
| Getting Started  | `docs/getting-started.md`  | Requirements, installation, first setup     |
| Configuration    | `docs/configuration.md`    | Source paths, default options, display      |
| Using autocython | `docs/using-autocython.md` | Members, options, single objects, autodoc   |
| Events           | `docs/events.md`           | Event handlers, autodoc bridge, napoleon    |
| Live Example     | `docs/example.rst`         | Sample modules rendered by the directives   |
| Diagnostics      | `docs/diagnostics.md`      | Parser messages and incremental rebuilds    |
| Reference        | `docs/reference.md`        | Every option, role, and config value        |
| Testing          | `docs/testing.md`          | Tests, CI matrix, versioning, and releases  |

## AI Context Files

| File                               | Purpose                                               |
| ---------------------------------- | ----------------------------------------------------- |
| `AGENTS.md`                        | Project structure and agent guidance                  |
| `.ai-factory/DESCRIPTION.md`       | Project specification and tech stack                  |
| `.ai-factory/ARCHITECTURE.md`      | Architecture pattern and dependency rules             |
| `.ai-factory/rules/base.md`        | Detected coding conventions                           |
| `.ai-factory/config.yaml`          | Language, paths, workflow, and git settings           |
| `.claude/skills/sphinx-extension/` | Sphinx extension API guidance for the `sphinx/` layer |
| `.claude/skills/cython-compiler/`  | Cython compiler internals guidance for `cython_core/` |

## Agent Rules

- Do not combine shell commands with `&&`, `||`, or `;`. Run each command as a separate
  step.
  - Wrong: `git checkout main && git pull`
  - Right: first `git checkout main`, then `git pull origin main`
- Run Python from the project virtualenv with `-P` (or `--import-mode=importlib` via
  pytest), so that the repo-root `cython/` and `sphinx/` checkouts do not shadow the
  installed packages.
- Never edit or package the repo-root `cython/`, `sphinx/`, or `pymssql/` checkouts.
