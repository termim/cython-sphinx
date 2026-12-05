# AGENTS.md

> Maintenance note: Keep this project map concise and update it when the project structure changes significantly.

## Project Overview

Cython Sphinx Plugin: A Python and Cython extension for Sphinx documentation tooling.

## Tech Stack

- **Programming language:** Python and Cython
- **Framework/platform:** Sphinx with Cython build tooling
- **Database:** None
- **ORM:** None

## Project Structure

```text
.ai-factory/          # Project setup, description, architecture, and rules
.github/skills/       # AI Factory and project-specific skills
.vscode/              # Project-level tool configuration
.agents/              # Additional agent skill installations
.claude/              # Claude agent configuration
src/
└── cython_sphinx_plugin/
    ├── cython_core/   # Cython compiler adapter and declaration models
    ├── services/      # Cython source-resolution services
    └── sphinx/        # Sphinx extension registration and integration
docs/                  # User guides for installation and Cython documentation
tests/                 # Parser, Sphinx integration, and package-build tests
README.md              # Project landing page
AGENTS.md             # This project map
```

## Key Entry Points

| File                           | Purpose                                     |
|--------------------------------|---------------------------------------------|
| `.ai-factory/DESCRIPTION.md`   | Project overview and selected tech stack    |
| `.ai-factory/ARCHITECTURE.md`  | Architecture rules and folder conventions   |
| `.ai-factory/config.yaml`      | Language, path, workflow, and git settings  |
| `.ai-factory/rules/base.md`    | Detected project base rules                 |
| `pyproject.toml`               | Python package metadata and build settings  |
| `src/cython_sphinx_plugin/`    | Installable Sphinx extension package        |
| `tests/`                        | Parser, Sphinx integration, and package-build tests |
| `parser.py`                    | Cython compiler adapter                     |
| `source_resolver.py`           | Cython module source lookup                 |

## Documentation

| Document | Path | Description |
|----------|------|-------------|
| README | `README.md` | Project landing page |
| Getting Started | `docs/getting-started.md` | Installation and first Sphinx setup |
| Configuration | `docs/configuration.md` | Source paths and signature display |
| Using autocython | `docs/using-autocython.md` | Declarations, display, and autodoc |
| Diagnostics | `docs/diagnostics.md` | Parser messages and incremental rebuilds |
| Testing | `docs/testing.md` | Test and package-build commands |

## AI Context Files

| File | Purpose |
|------|---------|
| AGENTS.md | Project structure and agent guidance |
| `.ai-factory/DESCRIPTION.md` | Project specification |
| `.ai-factory/ARCHITECTURE.md` | Architecture guidelines |
| `.ai-factory/config.yaml` | Setup configuration |
