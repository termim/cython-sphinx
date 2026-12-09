[← Previous Page](example.rst) · [Back to README](../README.md) ·
[Next Page →](reference.md)

# Diagnostics and Rebuilds

The extension reports parser and reference problems through Sphinx. Source diagnostics
include the relevant file and line when Cython provides them.

| Condition                                                                                                                                                                               | Result                                                                         |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| Invalid `cython_source_roots` / `cython_include_dirs` entry                                                                                                                             | Error at `conf.py`; the entry is ignored                                       |
| Invalid `cython_signature_style` value                                                                                                                                                  | Error at `conf.py`; the directive emits nothing                                |
| Unknown key or invalid value in `cython_default_options`                                                                                                                                | Warning at `conf.py`; the key is ignored                                       |
| Invalid `cython_class_signature`, `cython_class_content`, `cython_inherit_docstrings`, `cython_docstring_signature`, `cython_typehints`, or `cython_typehints_description_target` value | Warning at `conf.py`; the autodoc value or the default is used                 |
| Invalid `:members:`, `:member-order:`, `:class-doc-from:`, or `:signature-style:` value                                                                                                 | Error at the directive; the directive emits nothing                            |
| Invalid module name, or module not found in any source root                                                                                                                             | Error at the directive                                                         |
| Module found in more than one source root                                                                                                                                               | Error at the directive (ambiguous module)                                      |
| Missing cimported `.pxd`                                                                                                                                                                | Warning; unaffected declarations can still be documented                       |
| `__all__` that is not one assignment of a literal list or tuple of strings                                                                                                              | Warning at its line (`Ignoring __all__ of module ...`); `__all__` is ignored   |
| Source read or fatal parser failure                                                                                                                                                     | Error; the source and diagnostic are reported                                  |
| Cython compiler note                                                                                                                                                                    | Informational message with the source location                                 |
| `:members:` name that matches no eligible declaration                                                                                                                                   | Warning at the directive                                                       |
| With `:inherited-members:`, a base that is neither a Cython class on the source paths nor a builtin type                                                                                | One warning per rendered class at the directive; its members are not inherited |
| `:members:` given, but no member or module docstring is rendered                                                                                                                        | Warning at the directive                                                       |
| Malformed declaration signature                                                                                                                                                         | Warning; no target is registered for that declaration                          |
| Duplicate Cython target                                                                                                                                                                 | Warning identifying the duplicate target                                       |
| Unresolved or ambiguous Cython reference                                                                                                                                                | Warning at the reference                                                       |
| reStructuredText error in a docstring                                                                                                                                                   | docutils warning at the docstring's source line                                |
| The same, in a docstring inherited from a base class                                                                                                                                    | docutils warning at the line in the base's source                              |
| The same, after an event handler changed the docstring's line count                                                                                                                     | docutils warning at the docstring's first line                                 |
| Exception in an event handler                                                                                                                                                           | The build fails with a Sphinx extension error                                  |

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

## See Also

- [Configuration](configuration.md) — configure source and include paths
- [Using autocython](using-autocython.md) — declaration kinds and cross-references
- [Testing](testing.md) — build the integration fixtures and package
