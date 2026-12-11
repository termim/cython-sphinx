# --- Makefile for cython-sphinx-plugin ---
# Usage: make [target]    (run `make help` for the list)
#
# Commands mirror .github/workflows/*.yml. Python always runs with -P so the
# repo-root cython/ and sphinx/ reference checkouts cannot shadow installed packages.

SHELL := bash
.ONESHELL:
.SHELLFLAGS := -eu -o pipefail -c
.DELETE_ON_ERROR:
MAKEFLAGS += --warn-undefined-variables
MAKEFLAGS += --no-builtin-rules

# --- Project ---
PACKAGE  ?= cython_sphinx_plugin
SRC_DIR  ?= src
DOCS_DIR ?= docs
DOCS_OUT ?= $(DOCS_DIR)/_build/html
DIST_DIR ?= dist

# --- Python ---
# Override: make PYTHON=python3.12 [target]
VENV   ?= .venv
PYTHON ?= $(shell if [ -x $(VENV)/bin/python ]; then echo $(VENV)/bin/python; else echo python3; fi)
PY     := $(PYTHON) -P

# --- Git ---
VERSION ?= $(shell git describe --tags --always --dirty 2>/dev/null || echo "dev")
COMMIT  ?= $(shell git rev-parse --short HEAD 2>/dev/null || echo "unknown")

# ============================================================================
.DEFAULT_GOAL := help

##@ Development

.PHONY: venv
venv: ## Create the .venv virtual environment (if missing)
	[ -x $(VENV)/bin/python ] || python3 -m venv $(VENV)

.PHONY: install
install: ## Install the package in editable mode with dev dependencies
	$(PYTHON) -m pip install -e ".[dev]"

.PHONY: version
version: ## Show git-derived (setuptools_scm) and installed package versions
	@echo "scm:       $$($(PY) -m setuptools_scm)"
	@echo "installed: $$($(PY) -c 'import importlib.metadata as m;print(m.version("cython-sphinx-plugin"))')"
	@echo "git:       $(VERSION) ($(COMMIT))"

##@ Testing

.PHONY: test
test: ## Run the test suite in parallel (pytest-xdist, one test file per worker)
	$(PY) -m pytest -n auto --dist loadfile

.PHONY: test-cover
test-cover: ## Run tests in parallel with coverage, Sphinx subprocesses included
	$(PY) -m pytest -n auto --dist loadfile --cov=$(PACKAGE) --cov-report=term-missing --cov-report=xml

##@ Documentation

.PHONY: docs
docs: ## Build HTML docs with warnings as errors
	$(PY) -m sphinx -W -b html $(DOCS_DIR) $(DOCS_OUT)
	@echo "Docs: $(DOCS_OUT)/index.html"

##@ Packaging

.PHONY: build
build: ## Build wheel and sdist into dist/
	$(PY) -m build --no-isolation --wheel --sdist --outdir $(DIST_DIR)

##@ Security

.PHONY: audit
audit: ## Audit dependencies (pip-audit) and scan source (bandit)
	$(PYTHON) -m pip install --quiet pip-audit bandit
	$(PYTHON) -m pip_audit
	$(PYTHON) -m bandit -q -r $(SRC_DIR)/

##@ CI

.PHONY: ci
ci: test build docs ## Run the local equivalent of the tests and build workflows

##@ Cleanup

.PHONY: clean
clean: ## Remove build artifacts, docs output, and caches
	rm -rf $(DIST_DIR)/ build/ $(SRC_DIR)/*.egg-info $(DOCS_DIR)/_build .pytest_cache htmlcov/ coverage.xml .coverage
	find $(SRC_DIR) tests $(DOCS_DIR) -type d -name __pycache__ -prune -exec rm -rf {} +

##@ Help

.PHONY: help
help: ## Show this help
	@awk 'BEGIN {FS = ":.*##"; printf "Usage:\n  make \033[36m<target>\033[0m\n"} \
		/^[a-zA-Z_-]+:.*?## / {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2} \
		/^##@/ {printf "\n\033[1m%s\033[0m\n", substr($$0, 5)}' $(MAKEFILE_LIST)
