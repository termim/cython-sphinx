[← Previous Page](diagnostics.md) · [Back to README](../README.md) ·
[Next Page →](testing.md)

# Reference

Every directive, option, role, and configuration value that the extension registers, in
one place. Each row links to the page that explains it.

## `autocython` Directive

```rst
.. autocython:: package.module
```

The argument is the module's dotted name. The directive takes no content.

| Option            | Value                         | Default                   | Effect                                                                    | Details                                 |
| ----------------- | ----------------------------- | ------------------------- | ------------------------------------------------------------------------- | --------------------------------------- |
| `members`         | Comma-separated names, or `*` | All eligible declarations | Render only the named declarations; a selected class includes its members | [Using autocython](using-autocython.md) |
| `private-members` | Flag                          | Off                       | Include underscore-prefixed names                                         | [Using autocython](using-autocython.md) |
| `extern-members`  | Flag                          | Off                       | Include declarations marked `extern`                                      | [Using autocython](using-autocython.md) |
| `signature-style` | `qualified` or `short`        | `cython_signature_style`  | Display style for this directive's signatures                             | [Using autocython](using-autocython.md) |

## Single-Object Directives

```rst
.. cython:autoclass:: package.module.Class
.. cython:automethod:: package.module.Class.method
.. cython:autofunction:: package.module.function
```

Each directive documents one declaration, named by its exact dotted name. The directives
belong to the `cython` domain, so they do not clash with autodoc's `autoclass`,
`automethod`, and `autofunction`. They take no content.

| Directive             | Argument                       | Renders                                            | Details                                 |
| --------------------- | ------------------------------ | -------------------------------------------------- | --------------------------------------- |
| `cython:autoclass`    | Extension type or Python class | The class; with `members`, also its direct members | [Using autocython](using-autocython.md) |
| `cython:automethod`   | Method of a class              | One method (`cython:function` target)              | [Using autocython](using-autocython.md) |
| `cython:autofunction` | Module-level function          | One function (`cython:function` target)            | [Using autocython](using-autocython.md) |

| Option            | Directives         | Value                                | Default                      | Effect                                                               |
| ----------------- | ------------------ | ------------------------------------ | ---------------------------- | -------------------------------------------------------------------- |
| `module`          | All three          | Dotted module name                   | Longest prefix that resolves | Names the module; the argument may then be relative to it            |
| `signature-style` | All three          | `qualified` or `short`               | `cython_signature_style`     | Display style for this directive's signatures                        |
| `members`         | `cython:autoclass` | Comma-separated names, `*`, or empty | Class only                   | Empty or `*` adds every eligible direct member; names add only those |
| `private-members` | `cython:autoclass` | Flag                                 | Off                          | Include underscore-prefixed members                                  |
| `extern-members`  | `cython:autoclass` | Flag                                 | Off                          | Include members marked `extern`                                      |

The named target is always rendered, even when it is private or `extern`; the visibility
options filter only the members of `cython:autoclass`. A missing target or a target of the
wrong kind produces one warning, and nothing is rendered.

## `cython` Domain Directives

`autocython` and the single-object directives emit these directives; they can also be
written by hand with a fully qualified signature.

| Directive         | Object type                                               | Role           |
| ----------------- | --------------------------------------------------------- | -------------- |
| `cython:function` | Cython function (also Python `def` functions and methods) | `cython:func`  |
| `cython:class`    | Python class                                              | `cython:class` |
| `cython:type`     | Cython extension type                                     | `cython:type`  |
| `cython:field`    | Cython field                                              | `cython:field` |

All four directives accept the `display-name` option, which sets the visible label while
the target keeps the fully qualified name, plus Sphinx's standard object description
options such as `no-index`, `no-index-entry`, `no-contents-entry`, and `no-typesetting`.

## `cython` Domain Roles

| Role           | Resolves to               | Example                                        | Details                                 |
| -------------- | ------------------------- | ---------------------------------------------- | --------------------------------------- |
| `cython:func`  | `cython:function` targets | `` :cython:func:`package.geometry.distance` `` | [Using autocython](using-autocython.md) |
| `cython:class` | `cython:class` targets    | `` :cython:class:`package.geometry.Shape` ``   | [Using autocython](using-autocython.md) |
| `cython:type`  | `cython:type` targets     | `` :cython:type:`package.geometry.Point` ``    | [Using autocython](using-autocython.md) |
| `cython:field` | `cython:field` targets    | `` :cython:field:`package.geometry.Point.x` `` | [Using autocython](using-autocython.md) |

Use fully qualified names. Unresolved, ambiguous, and duplicate targets produce Sphinx
warnings; see [Diagnostics](diagnostics.md).

## Configuration Values

Set these in `conf.py`. All three use the `env` rebuild scope: changing one rebuilds every
page.

| Name                     | Type                   | Default                                         | Accepted values                                                           | Details                           |
| ------------------------ | ---------------------- | ----------------------------------------------- | ------------------------------------------------------------------------- | --------------------------------- |
| `cython_source_roots`    | List or tuple of paths | Empty (the Sphinx source directory is searched) | Existing directories; relative paths start at the configuration directory | [Configuration](configuration.md) |
| `cython_include_dirs`    | List or tuple of paths | Empty                                           | Existing directories used to resolve `cimport`                            | [Configuration](configuration.md) |
| `cython_signature_style` | String                 | `qualified`                                     | `qualified` or `short`                                                    | [Configuration](configuration.md) |
| `cython_autodoc_events`  | Boolean                | `True`                                          | `True` also emits `autodoc-process-docstring` and `autodoc-skip-member`   | [Configuration](configuration.md) |

## See Also

- [Using autocython](using-autocython.md) — directive options and cross-references
- [Configuration](configuration.md) — source paths and signature display
- [Live Example](example.rst) — the directive's real output
