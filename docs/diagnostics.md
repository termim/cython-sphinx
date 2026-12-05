[← Previous Page](using-autocython.md) · [Back to README](../README.md) · [Next Page →](testing.md)

# Diagnostics and Rebuilds

The extension reports parser and reference problems through Sphinx. Source
diagnostics include the relevant file and line when Cython provides them.

| Condition | Result |
|-----------|--------|
| Missing cimported `.pxd` | Warning; unaffected declarations can still be documented |
| Source read or fatal parser failure | Error; the source and diagnostic are reported |
| Malformed declaration signature | Error; that declaration is not emitted |
| Duplicate Cython target | Warning identifying the duplicate target |
| Unresolved or ambiguous Cython reference | Warning at the reference |

Warnings fail the build when Sphinx is run with `-W`; see
[Getting Started](getting-started.md) for the build command.

Use the warning text and its location to correct the source, directive, or
cross-reference. The parser and service retain Cython's raw diagnostic text for
troubleshooting; Sphinx reports normalized, source-located messages.

## Incremental Rebuilds

The directive registers the selected `.pxd` and `.pyx` files, along with
resolved cimported `.pxd` dependencies, with Sphinx. Editing one of these files
marks the page for a rebuild; no manual cache clearing is required for a normal
incremental build.

## See Also

- [Configuration](configuration.md) — configure source and include paths
- [Using autocython](using-autocython.md) — declaration kinds and cross-references
- [Testing](testing.md) — build the integration fixtures and package
