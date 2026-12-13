[← Previous Page](example.rst) · [Back to README](../README.md) ·
[Next Page →](reference.md)

# Diagnostics and Rebuilds

The extension reports parser and reference problems through Sphinx. Source diagnostics
include the relevant file and line when Cython provides them.

| Condition                                                                                                                                                                               | Result                                                                                                                     |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- |
| Invalid `cython_source_roots` / `cython_include_dirs` entry                                                                                                                             | Error at `conf.py`; the entry is ignored                                                                                   |
| Invalid `cython_signature_style` value                                                                                                                                                  | Error at `conf.py`; the directive emits nothing                                                                            |
| Unknown key or invalid value in `cython_default_options`                                                                                                                                | Warning at `conf.py`; the key is ignored                                                                                   |
| Invalid `cython_class_signature`, `cython_class_content`, `cython_inherit_docstrings`, `cython_docstring_signature`, `cython_typehints`, or `cython_typehints_description_target` value | Warning at `conf.py`; the autodoc value or the default is used                                                             |
| Invalid `:members:`, `:member-order:`, `:class-doc-from:`, or `:signature-style:` value                                                                                                 | Error at the directive; the directive emits nothing                                                                        |
| Invalid module name, or module not found in any source root                                                                                                                             | Error at the directive                                                                                                     |
| Module found in more than one source root                                                                                                                                               | Error at the directive (ambiguous module)                                                                                  |
| Missing cimported `.pxd`                                                                                                                                                                | Warning; unaffected declarations can still be documented                                                                   |
| `__all__` that is not one assignment of a literal list or tuple of strings                                                                                                              | Warning at its line (`Ignoring __all__ of module ...`); `__all__` is ignored                                               |
| Source read or fatal parser failure                                                                                                                                                     | Error; the source and diagnostic are reported                                                                              |
| Cython compiler note                                                                                                                                                                    | Informational message with the source location                                                                             |
| `:members:` name that matches no eligible declaration                                                                                                                                   | Warning at the directive                                                                                                   |
| With `:inherited-members:`, a base that is neither a Cython class on the source paths nor a builtin type                                                                                | One warning per rendered class at the directive; its members are not inherited                                             |
| With `nitpicky = True`, an undocumented type in a signature                                                                                                                             | `cython:type reference target not found: <name>`; silence it with `nitpick_ignore` or `nitpick_ignore_regex`               |
| With `nitpicky = True`, a data or field value that names an undocumented object                                                                                                         | `cython:obj reference target not found: <name>`; silence it with `nitpick_ignore` or `:no-value:`                          |
| `:members:` given, but no member or module docstring is rendered                                                                                                                        | Warning at the directive                                                                                                   |
| `:final:`, `:abstractmethod:`, `:classmethod:`, or `:staticmethod:` on an object type that does not take it                                                                             | Warning at the directive (`cython.marker`, suppressible with `suppress_warnings = ["cython.marker"]`); the flag is ignored |
| Malformed declaration signature                                                                                                                                                         | Warning; no target is registered for that declaration                                                                      |
| `cython_type_aliases` with a key or value that is not a string                                                                                                                          | Warning at `conf.py` (`cython.config`); no aliases are applied                                                             |
| `cython_module_aliases` that is not a dictionary of dotted module names                                                                                                                 | Warning at `conf.py` (`cython.config`); no aliases are applied                                                             |
| `autocython` or `cython:automodule` given the public name of an aliased module                                                                                                          | The module-not-found error, and a warning naming the source modules to document instead                                    |
| `canonical` option that is not a dotted name                                                                                                                                            | Warning at the directive (`Invalid Cython canonical name`); no alias is registered                                         |
| `python-type` option with an unknown value                                                                                                                                              | Warning at the directive (`Invalid Python object type`); the object is cython-only                                         |
| Two source modules of one autosummary table that share a public module's stub page                                                                                                      | Warning (`cython.autosummary`); the stub page is written for the first only                                                |
| `cython_viewcode` that is not `True`, `False` or `None`                                                                                                                                 | Warning at `conf.py` (`cython.config`); source links are off                                                               |
| Source file of a `[source]` page that cannot be read (`Cannot read <path> for its Cython source page: <error>`)                                                                         | Warning (`cython.source`); the page is skipped                                                                             |
| Invalid `cython_autosummary_*` value type                                                                                                                                               | Warning at `conf.py`; the `autosummary_*` value or Sphinx's default is used                                                |
| `cython:autosummary` name found in no source                                                                                                                                            | Warning at the directive, and with `:toctree:` again when stub pages are generated; no row or page                         |
| `cython:autosummary` `:toctree:` page that does not exist, or is excluded                                                                                                               | Warning at the directive (`stub file not found` or `references excluded document`)                                         |
| `cython:autosummary` `:caption:` without `:toctree:`                                                                                                                                    | Warning at the directive; the caption is ignored                                                                           |
| Invalid `:signatures:` value of `cython:autosummary`                                                                                                                                    | Error at the directive; the directive emits nothing                                                                        |
| Document in `cython_autosummary_generate` that does not exist                                                                                                                           | Warning (`file not found`); the other documents are scanned                                                                |
| `source_suffix` without a reStructuredText suffix                                                                                                                                       | Warning; no stub pages are generated                                                                                       |
| Duplicate Cython target                                                                                                                                                                 | Warning identifying the duplicate target                                                                                   |
| Unresolved or ambiguous Cython reference                                                                                                                                                | Warning at the reference                                                                                                   |
| reStructuredText error in a docstring                                                                                                                                                   | docutils warning at the docstring's source line                                                                            |
| The same, in a docstring inherited from a base class                                                                                                                                    | docutils warning at the line in the base's source                                                                          |
| The same, after an event handler changed the docstring's line count                                                                                                                     | docutils warning at the docstring's first line                                                                             |
| `cython-process-signature` result that is not a string, or `autodoc-process-signature` result that is not an `(args, retann)` pair                                                      | Warning (`cython.event`); the signature is unchanged                                                                       |
| Exception in an event handler                                                                                                                                                           | The build fails with a Sphinx extension error                                                                              |

Warnings fail the build when Sphinx is run with `-W`; see
[Getting Started](getting-started.md) for the build command.

Use the warning text and its location to correct the source, directive, or
cross-reference. The parser and service retain Cython's raw diagnostic text for
troubleshooting; Sphinx reports normalized, source-located messages.

## Incremental Rebuilds

The directive registers the selected `.pxd` and `.pyx` files, along with resolved
cimported `.pxd` dependencies and the sources of modules parsed to find base classes,
with Sphinx. Editing one of these files marks the page for a rebuild; no manual cache
clearing is required for a normal incremental build.

A `cython:autosummary` table registers the sources of the names it lists, so editing a
docstring updates its summary. Stub pages are generated again on every build; a page
whose content did not change is not rewritten, so it is not read again.

Within one build, each module is parsed once: every directive, `cython:autosummary`
table, stub page and base-class lookup that needs the same module reuses that result.
The reuse is checked against the modification time and size of every file the parse
read, and each build starts with an empty cache, so there is nothing to configure or
clear. `sphinx-build -v` prints the counts at the end of the build; for this
documentation the line reads:

```text
Cython parse cache: 8 module parse(s), 33 reuse(s), 0 parsed again after a source change
```

In a parallel build (`-j`), each reader process starts from a copy of the main
process's cache, and the line counts only the main process's own parses and reuses.

## See Also

- [Configuration](configuration.md) — configure source and include paths
- [Using autocython](using-autocython.md) — declaration kinds and cross-references
- [Testing](testing.md) — build the integration fixtures and package
