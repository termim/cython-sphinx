[← Previous Page](diagnostics.md) · [Back to README](../README.md) ·
[Next Page →](testing.md)

# Reference

Every directive, option, role, and configuration value that the extension registers, in
one place. Each row links to the page that explains it.

## `autocython` Directive

```rst
.. autocython:: package.module
```

The argument is the module's dotted name. Directive content is parsed as
reStructuredText and rendered after the module docstring.

| Option            | Value                                      | Default                                     | Effect                                                                                                   | Details                                 |
| ----------------- | ------------------------------------------ | ------------------------------------------- | -------------------------------------------------------------------------------------------------------- | --------------------------------------- |
| `members`         | Comma-separated names, `*`, or empty       | Module docstring only                       | Render the documented public members; names select only those, and a selected class includes its members | [Using autocython](using-autocython.md) |
| `undoc-members`   | Flag                                       | Off                                         | Also render members without a docstring                                                                  | [Using autocython](using-autocython.md) |
| `private-members` | Flag, or comma-separated names             | Off                                         | Render documented `_private` members: all, or only the named ones                                        | [Using autocython](using-autocython.md) |
| `special-members` | Flag, or comma-separated names             | Off                                         | Render documented `__special__` members: all, or only the named ones                                     | [Using autocython](using-autocython.md) |
| `exclude-members` | Comma-separated names                      | None                                        | Never render these members                                                                               | [Using autocython](using-autocython.md) |
| `member-order`    | `alphabetical`, `bysource`, or `groupwise` | `autodoc_member_order`, else `alphabetical` | Order of the members at each level                                                                       | [Using autocython](using-autocython.md) |
| `extern-members`  | Flag                                       | Off                                         | Include declarations marked `extern`                                                                     | [Using autocython](using-autocython.md) |
| `no-index`        | Flag                                       | Off                                         | Render without cross-reference targets or index entries                                                  | [Using autocython](using-autocython.md) |
| `no-index-entry`  | Flag                                       | Off                                         | Render without index entries                                                                             | [Using autocython](using-autocython.md) |
| `noindex`         | Flag                                       | Off                                         | Alias of `no-index`                                                                                      | [Using autocython](using-autocython.md) |
| `no-<option>`     | Flag                                       | Off                                         | Cancel the default of the named option                                                                   | [Using autocython](using-autocython.md) |
| `signature-style` | `qualified` or `short`                     | `cython_signature_style`                    | Display style for this directive's signatures                                                            | [Using autocython](using-autocython.md) |

The `no-<option>` flags are `no-members`, `no-undoc-members`, `no-private-members`,
`no-special-members`, `no-exclude-members`, `no-member-order`, and `no-extern-members`.

## Single-Object Directives

```rst
.. cython:autoclass:: package.module.Class
.. cython:automethod:: package.module.Class.method
.. cython:autofunction:: package.module.function
```

Each directive documents one declaration, named by its exact dotted name. The directives
belong to the `cython` domain, so they do not clash with autodoc's `autoclass`,
`automethod`, and `autofunction`. Directive content is parsed as reStructuredText and
rendered inside the documented object.

| Directive             | Argument                       | Renders                                            | Details                                 |
| --------------------- | ------------------------------ | -------------------------------------------------- | --------------------------------------- |
| `cython:autoclass`    | Extension type or Python class | The class; with `members`, also its direct members | [Using autocython](using-autocython.md) |
| `cython:automethod`   | Method of a class              | One method (`cython:function` target)              | [Using autocython](using-autocython.md) |
| `cython:autofunction` | Module-level function          | One function (`cython:function` target)            | [Using autocython](using-autocython.md) |

| Option            | Directives         | Value                                | Default                      | Effect                                                                       |
| ----------------- | ------------------ | ------------------------------------ | ---------------------------- | ---------------------------------------------------------------------------- |
| `module`          | All three          | Dotted module name                   | Longest prefix that resolves | Names the module; the argument may then be relative to it                    |
| `signature-style` | All three          | `qualified` or `short`               | `cython_signature_style`     | Display style for this directive's signatures                                |
| `no-index`        | All three          | Flag                                 | Off                          | As for `autocython`                                                          |
| `no-index-entry`  | All three          | Flag                                 | Off                          | As for `autocython`                                                          |
| `noindex`         | All three          | Flag                                 | Off                          | As for `autocython`                                                          |
| `members`         | `cython:autoclass` | Comma-separated names, `*`, or empty | Class only                   | Empty or `*` adds the documented public direct members; names add only those |
| `undoc-members`   | `cython:autoclass` | As for `autocython`                  | As for `autocython`          | As for `autocython`, applied to the direct members                           |
| `private-members` | `cython:autoclass` | As for `autocython`                  | As for `autocython`          | As for `autocython`, applied to the direct members                           |
| `special-members` | `cython:autoclass` | As for `autocython`                  | As for `autocython`          | As for `autocython`, applied to the direct members                           |
| `exclude-members` | `cython:autoclass` | As for `autocython`                  | As for `autocython`          | As for `autocython`, applied to the direct members                           |
| `member-order`    | `cython:autoclass` | As for `autocython`                  | As for `autocython`          | As for `autocython`, applied to the direct members                           |
| `extern-members`  | `cython:autoclass` | As for `autocython`                  | As for `autocython`          | As for `autocython`, applied to the direct members                           |
| `no-<option>`     | `cython:autoclass` | Flag                                 | Off                          | Cancel the default of the named option                                       |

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

## Events

| Event                      | Arguments                                  | Return                         | Details                            |
| -------------------------- | ------------------------------------------ | ------------------------------ | ---------------------------------- |
| `cython-skip-member`       | `app, what, name, obj, skip, options`      | `True`, `False`, or `None`     | [Events and Extensions](events.md) |
| `cython-process-docstring` | `app, what, name, obj, options, lines`     | Nothing; edit `lines` in place | [Events and Extensions](events.md) |
| `cython-process-signature` | `app, what, name, obj, options, signature` | A signature string, or `None`  | [Events and Extensions](events.md) |
| `cython-process-bases`     | Registered; not emitted yet                | —                              | [Events and Extensions](events.md) |

`obj` is always `None`. With `cython_autodoc_events = True`, `autodoc-skip-member` and
`autodoc-process-docstring` are emitted after their `cython-*` counterparts.

## Configuration Values

Set these in `conf.py`. All three use the `env` rebuild scope: changing one rebuilds every
page.

| Name                              | Type                   | Default                                         | Accepted values                                                                                             | Details                           |
| --------------------------------- | ---------------------- | ----------------------------------------------- | ----------------------------------------------------------------------------------------------------------- | --------------------------------- |
| `cython_source_roots`             | List or tuple of paths | Empty (the Sphinx source directory is searched) | Existing directories; relative paths start at the configuration directory                                   | [Configuration](configuration.md) |
| `cython_include_dirs`             | List or tuple of paths | Empty                                           | Existing directories used to resolve `cimport`                                                              | [Configuration](configuration.md) |
| `cython_signature_style`          | String                 | `qualified`                                     | `qualified` or `short`                                                                                      | [Configuration](configuration.md) |
| `cython_autodoc_events`           | Boolean                | `True`                                          | `True` also emits `autodoc-process-docstring` and `autodoc-skip-member`                                     | [Configuration](configuration.md) |
| `cython_default_options`          | Dictionary             | Empty                                           | Option names of the `autocython` table mapped to `True`, a string, or `None` (removes an inherited default) | [Configuration](configuration.md) |
| `cython_inherit_autodoc_defaults` | Boolean                | `True`                                          | `True` starts from `autodoc_default_options` and `autodoc_member_order`                                     | [Configuration](configuration.md) |

## See Also

- [Using autocython](using-autocython.md) — directive options and cross-references
- [Configuration](configuration.md) — source paths and signature display
- [Events and Extensions](events.md) — handlers and the autodoc bridge
- [Live Example](example.rst) — the directive's real output
