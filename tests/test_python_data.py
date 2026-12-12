"""Parser coverage for Python module variables, class attributes, and instance attributes."""

from __future__ import annotations

import logging

import pytest

from cython_sphinx_plugin.cython_core import Declaration


def _parse(parse_module, source: str, **files: str):
    """Parse ``source`` as module ``mod`` (with extra ``files``, if any)."""
    return parse_module({"mod.pyx": source, **files}, module_name="mod")


def _declarations(parse_module, source: str, **files: str) -> dict[str, Declaration]:
    """Index the declarations of module ``mod`` by name, failing on duplicate names."""
    result = _parse(parse_module, source, **files)
    names = [item.qualified_name for item in result.declarations]
    assert len(names) == len(set(names)), f"duplicate declarations: {names}"
    return {item.qualified_name: item for item in result.declarations}


# --- Module variables ---------------------------------------------------------


def test_module_variables(parse_module) -> None:
    declarations = _declarations(
        parse_module,
        '#: X doc\nX = 1\nY: int = 2\n"""Y doc."""\nZ = [\n    1,\n    2,\n]  #: Z doc\n',
    )

    x = declarations["mod.X"]
    assert x.kind == "variable"
    assert x.signature == "X = 1"
    assert x.type_spelling is None
    assert x.value == "1"
    assert x.untyped_signature == "X = 1"
    assert x.docstring == "X doc"
    assert x.member_parent is None
    assert x.signature_key == ("python",)
    assert (x.line, x.docstring_line) == (2, 1)
    y = declarations["mod.Y"]
    assert y.signature == "Y: int = 2"
    assert y.type_spelling == "int"
    assert y.value == "2"
    assert y.untyped_signature == "Y = 2"
    assert y.docstring == "Y doc."
    assert (y.line, y.docstring_line) == (3, 4)
    z = declarations["mod.Z"]
    assert z.signature == "Z = [1, 2,]"
    assert z.docstring == "Z doc"
    assert (z.line, z.docstring_line) == (5, 8)


def test_docstring_wins_over_comment(parse_module) -> None:
    declarations = _declarations(parse_module, '#: comment\nX = 1\n"""docstring"""\n')

    assert declarations["mod.X"].docstring == "docstring"


def test_undocumented_variable_has_no_docstring(parse_module) -> None:
    assert _declarations(parse_module, "X = 1\n")["mod.X"].docstring is None


def test_rebound_variable_has_one_declaration_without_value(parse_module) -> None:
    declarations = _declarations(parse_module, "X = 1\nif X:\n    X = 2  #: second\n")

    x = declarations["mod.X"]
    assert x.line == 1
    assert x.value is None
    assert x.signature == "X"
    assert x.docstring == "second"


def test_cascaded_and_tuple_targets(parse_module) -> None:
    declarations = _declarations(parse_module, "a = b = 3\nc, d = 4, 5\n")

    assert [declarations[f"mod.{name}"].value for name in "ab"] == ["3", "3"]
    for name in "cd":
        assert declarations[f"mod.{name}"].value is None
        assert declarations[f"mod.{name}"].signature == name


def test_names_bound_otherwise_are_not_data(parse_module) -> None:
    result = _parse(
        parse_module,
        "import os\nfrom math import pi as PI\ncdef int counter = 3\ncounter = 4\n"
        "def f():\n    local = 1\n@f\ndef g():\n    pass\nclass K:\n    pass\n"
        '__all__ = ["f"]\nL = lambda a: a\ncpdef int h():\n    return 1\n'
        "ctypedef fused num:\n    int\n    double\n"
        "cpdef num twice(num x):\n    return x\n",
    )

    variables = {
        item.qualified_name: item for item in result.declarations if item.kind == "variable"
    }
    assert set(variables) == {"mod.counter", "mod.L"}
    assert variables["mod.counter"].signature.startswith("cdef int")
    assert variables["mod.L"].value == "lambda a: a"
    names = {item.qualified_name for item in result.declarations}
    assert "mod.lambda" not in names
    data_names = {
        item.qualified_name
        for item in result.declarations
        if item.kind in ("variable", "field")
    }
    assert not any(name.startswith("mod.__") for name in data_names), data_names


# --- Locals of C functions ----------------------------------------------------


def test_locals_of_cdef_methods_are_not_class_attributes(parse_module) -> None:
    result = _parse(
        parse_module,
        "cdef class C:\n"
        "    cdef work(self, x):\n"
        "        method_local = list()\n"
        "        if x:\n"
        "            method_nested = 1\n"
        "        return method_local\n"
        "\n"
        "    cpdef pwork(self):\n"
        "        cp_local = 1\n"
        "        return cp_local\n",
    )

    names = {item.qualified_name for item in result.declarations}
    assert names == {"mod.C", "mod.C.work", "mod.C.pwork"}


def test_locals_of_used_module_cdef_functions_are_not_variables(parse_module) -> None:
    # The def calls the cdef functions: Cython drops unused module-level cdef functions
    # before the tree is captured, which would hide their bodies from the parser.
    result = _parse(
        parse_module,
        "cdef bytes typed_ret(s):\n"
        "    try:\n"
        '        decoded = s.decode("a")\n'
        "        return decoded\n"
        "    except Exception:\n"
        "        return None\n"
        "\n"
        "cdef documented(value):\n"
        '    """Doc."""\n'
        "    text = str(value)\n"
        "    return text\n"
        "\n"
        "cpdef int counted():\n"
        "    total = 3\n"
        "    return total\n"
        "\n"
        "def user():\n"
        '    return typed_ret(b""), documented(1), counted()\n',
    )

    variables = [
        item.qualified_name for item in result.declarations if item.kind == "variable"
    ]
    assert variables == []
    kinds = {item.qualified_name: item.kind for item in result.declarations}
    for name in ("mod.typed_ret", "mod.documented", "mod.counted", "mod.user"):
        assert kinds[name] == "function"


def test_pxd_attribute_is_not_matched_against_a_method_local(parse_module) -> None:
    pxd = "cdef class C:\n    cdef tuple names\n    cdef fill(self)\n"
    pyx = (
        "cdef class C:\n"
        "    def __cinit__(self):\n"
        "        self.names = None\n"
        "\n"
        "    cdef fill(self):\n"
        "        names = list()\n"
        "        names.append(1)\n"
        "        self.names = tuple(names)\n"
    )

    result = _parse(parse_module, pyx, **{"mod.pxd": pxd})

    mismatches = [
        issue.code
        for issue in result.diagnostics
        if issue.code == "implementation-signature-mismatch"
    ]
    assert mismatches == []
    names = [item for item in result.declarations if item.qualified_name == "mod.C.names"]
    assert len(names) == 1
    assert names[0].kind == "field"
    assert names[0].source_path.name == "mod.pxd"


def test_lambda_with_defaults_keeps_its_value(parse_module) -> None:
    declarations = _declarations(parse_module, "F = lambda x=1, *, k=2: x  #: F doc\n")

    f = declarations["mod.F"]
    assert (f.signature, f.value, f.docstring) == (
        "F = lambda x=1, *, k=2: x",
        "lambda x=1, *, k=2: x",
        "F doc",
    )


def test_dunder_and_private_variables_are_recorded(parse_module) -> None:
    declarations = _declarations(parse_module, '__version__ = "1.0"\n_x = 1\n')

    assert declarations["mod.__version__"].value == '"1.0"'
    assert "mod._x" in declarations


# --- Class attributes ---------------------------------------------------------


def test_python_class_attributes(parse_module) -> None:
    declarations = _declarations(
        parse_module,
        'class P:\n    """P."""\n    k = 7  #: k doc\n    t: str = "x"\n    """t doc"""\n'
        "    def m(self):\n        inner = 1\n",
    )

    k = declarations["mod.P.k"]
    assert k.kind == "field"
    assert k.signature == "k = 7"
    assert k.member_parent == "mod.P"
    assert k.docstring == "k doc"
    assert k.signature_key == ("python",)
    t = declarations["mod.P.t"]
    assert t.signature == 't: str = "x"'
    assert t.type_spelling == "str"
    assert t.docstring == "t doc"
    assert declarations["mod.P.m"].kind == "function"
    assert "mod.P.inner" not in declarations
    assert "mod.P.__annotations__" not in declarations


def test_string_after_a_class_body_is_not_an_attribute_docstring(parse_module) -> None:
    declarations = _declarations(
        parse_module, 'class A:\n    x = 1\n"""Module string."""\nY = 2\n'
    )

    assert declarations["mod.A.x"].docstring is None


def test_cdef_class_attributes(parse_module) -> None:
    declarations = _declarations(
        parse_module, 'cdef class E:\n    """E."""\n    z = 9  #: z doc\n'
    )

    z = declarations["mod.E.z"]
    assert z.kind == "field"
    assert z.signature == "z = 9"
    assert z.member_parent == "mod.E"
    assert z.docstring == "z doc"


def test_nested_class_attributes(parse_module) -> None:
    declarations = _declarations(parse_module, "class A:\n    class B:\n        n = 1\n")

    assert declarations["mod.A.B.n"].member_parent == "mod.A.B"


def test_properties_and_methods_are_not_attributes(parse_module) -> None:
    declarations = _declarations(
        parse_module,
        "class P:\n    @property\n    def p(self):\n        return 1\n"
        "    def __init__(self):\n        pass\n",
    )

    assert declarations["mod.P.p"].kind == "property"
    assert declarations["mod.P.__init__"].kind == "function"


def test_enum_members(parse_module) -> None:
    declarations = _declarations(
        parse_module,
        'import enum\nclass Color(enum.Enum):\n    """Colors."""\n'
        "    RED = 1  #: Red.\n    GREEN = enum.auto()\n",
    )

    red = declarations["mod.Color.RED"]
    assert (red.kind, red.signature, red.docstring) == ("field", "RED = 1", "Red.")
    green = declarations["mod.Color.GREEN"]
    assert (green.kind, green.signature, green.docstring) == (
        "field",
        "GREEN = enum.auto()",
        None,
    )


# --- Instance attributes ------------------------------------------------------


def test_documented_instance_attributes(parse_module) -> None:
    declarations = _declarations(
        parse_module,
        "class P:\n    def __init__(self, v):\n        #: v doc\n        self.v = v\n"
        '        self.u = 1\n        """u doc"""\n        if v:\n'
        "            self.w: int = 2  #: w doc\n        self.hidden = 3\n",
    )

    v = declarations["mod.P.v"]
    assert (v.kind, v.signature, v.value, v.docstring) == ("field", "v", None, "v doc")
    assert v.member_parent == "mod.P"
    assert v.signature_key == ("python",)
    u = declarations["mod.P.u"]
    assert (u.signature, u.docstring) == ("u", "u doc")
    w = declarations["mod.P.w"]
    assert (w.signature, w.type_spelling, w.docstring) == ("w: int", "int", "w doc")
    assert "mod.P.hidden" not in declarations


def test_instance_attribute_uses_the_first_argument_name(parse_module) -> None:
    declarations = _declarations(
        parse_module,
        "class P:\n    def __init__(this, other):\n"
        "        this.a = 1  #: a\n        other.b = 1  #: b\n",
    )

    assert declarations["mod.P.a"].docstring == "a"
    assert "mod.P.b" not in declarations


def test_only_init_is_scanned(parse_module) -> None:
    declarations = _declarations(
        parse_module,
        "class P:\n    def setup(self):\n        self.x = 1  #: x\n"
        "    def __init__(self):\n        def helper():\n"
        "            self.y = 2  #: y\n        helper()\n",
    )

    assert "mod.P.x" not in declarations
    assert "mod.P.y" not in declarations


def test_class_attribute_wins_over_instance_attribute(parse_module) -> None:
    declarations = _declarations(
        parse_module,
        "class P:\n    a = 1\n    def __init__(self):\n        self.a = 2  #: a doc\n",
    )

    a = declarations["mod.P.a"]
    assert (a.signature, a.line, a.docstring) == ("a = 1", 2, "a doc")


def test_cdef_class_instance_attributes_are_not_scanned(parse_module) -> None:
    declarations = _declarations(
        parse_module,
        "cdef class E:\n    cdef public int x\n    def __init__(self):\n"
        "        self.x = 1  #: x doc\n",
    )

    x = declarations["mod.E.x"]
    assert x.kind == "field"
    assert x.signature_key != ("python",)


# --- Declaration and implementation files -------------------------------------


def test_python_data_is_kept_when_a_pxd_exists(parse_module) -> None:
    declarations = _declarations(
        parse_module,
        "X = 1  #: X doc\ncdef class E:\n    z = 2  #: z doc\nclass P:\n    k = 3  #: k doc\n",
        **{"mod.pxd": "cdef class E:\n    cdef public int x\n"},
    )

    assert {"mod.X", "mod.E.z", "mod.P.k", "mod.E.x"} <= set(declarations)
    assert declarations["mod.E.z"].docstring == "z doc"


# --- Logging --------------------------------------------------------------------


def test_python_data_logs(parse_module, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="cython_sphinx_plugin.cython_core.python_data")

    _parse(
        parse_module,
        "X = 1\nclass P:\n    def __init__(self):\n        self.hidden = 3\n",
    )

    messages = [record.getMessage() for record in caplog.records]
    assert any("Extracted Python variable mod.X" in message for message in messages)
    assert any(
        "Skipped undocumented instance attribute mod.P.hidden" in message
        for message in messages
    )


# --- Selection, ordering, and inheritance in the documentation service ---------


def _document(document_module, source: str, **option_values):
    from cython_sphinx_plugin.services.cython_documentation_service import MemberOptions

    return document_module(
        {"mod.pyx": source}, module_name="mod", options=MemberOptions(**option_values)
    )


def _shown(result) -> list[str]:
    return [item.qualified_name.removeprefix("mod.") for item in result.declarations]


def _reasons(result) -> dict[str, str | None]:
    return {
        entry.declaration.qualified_name.removeprefix("mod."): entry.skip_reason
        for entry in result.entries
    }


def test_undocumented_data_needs_undoc_members(document_module) -> None:
    from cython_sphinx_plugin.services.cython_documentation_service import ALL

    source = 'X = 1  #: X\nY = 2\nclass P:\n    """P."""\n    k = 3  #: k\n    j = 4\n'

    documented = _document(document_module, source, members=ALL)
    assert set(_shown(documented)) == {"X", "P", "P.k"}
    every = _document(document_module, source, members=ALL, undoc_members=True)
    assert set(_shown(every)) == {"X", "Y", "P", "P.k", "P.j"}


def test_private_and_special_data_follow_the_options(document_module) -> None:
    from cython_sphinx_plugin.services.cython_documentation_service import ALL

    source = '_x = 1  #: x\n__version__ = "1"  #: v\n'

    assert _shown(_document(document_module, source, members=ALL)) == []
    private = _document(document_module, source, members=ALL, private_members=ALL)
    assert _shown(private) == ["_x"]
    special = _document(document_module, source, members=ALL, special_members=ALL)
    assert _shown(special) == ["__version__"]


def test_all_selects_python_variables_only(document_module) -> None:
    from cython_sphinx_plugin.services.cython_documentation_service import ALL

    result = _document(
        document_module,
        '__all__ = ["X"]\nX = 1  #: X\nY = 2  #: Y\ncdef int counter  #: c\n',
        members=ALL,
    )

    assert set(_shown(result)) == {"X", "counter"}
    assert _reasons(result)["Y"] == "not-in-all"


def test_exclude_members_applies(document_module) -> None:
    from cython_sphinx_plugin.services.cython_documentation_service import ALL

    result = _document(
        document_module,
        "X = 1  #: X\nY = 2  #: Y\n",
        members=ALL,
        exclude_members=frozenset({"X"}),
    )

    assert _shown(result) == ["Y"]


def test_groupwise_order(document_module) -> None:
    from cython_sphinx_plugin.services.cython_documentation_service import ALL

    result = _document(
        document_module,
        'X = 1  #: X\ndef f():\n    """f"""\nclass P:\n    """P"""\n    k = 1  #: k\n'
        '    def m(self):\n        """m"""\n',
        members=ALL,
        member_order="groupwise",
    )

    assert _shown(result) == ["P", "P.m", "P.k", "f", "X"]


def test_inherited_python_class_attributes(document_module) -> None:
    from cython_sphinx_plugin.services.cython_documentation_service import ALL

    result = _document(
        document_module,
        'class A:\n    """A"""\n    k = 1  #: k\nclass B(A):\n    """B"""\n',
        members=ALL,
        undoc_members=True,
        member_order="bysource",
        inherited_members=frozenset({"object"}),
    )

    inherited = next(
        entry for entry in result.entries if entry.declaration.qualified_name == "mod.B.k"
    )
    assert inherited.inherited_from == "mod.A"
    assert inherited.declaration.member_parent == "mod.B"
