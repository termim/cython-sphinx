"""Merge Cython type hints into description field lists, as autodoc does for ``py``."""

from __future__ import annotations

import json
import re
from typing import Any

from docutils import nodes
from sphinx import addnodes
from sphinx.application import Sphinx
from sphinx.util import logging

logger = logging.getLogger(__name__)

_FIELD_NAME_SPLIT = re.compile(" +")


def register_typehints(app: Sphinx) -> None:
    """Connect the transform that turns ``:type-hints:`` into description fields."""
    app.connect("object-description-transform", merge_type_hints)
    logger.debug("Registered the Cython type hints transform")


def merge_type_hints(
    app: Sphinx, domain: str, objtype: str, content: addnodes.desc_content
) -> None:
    """Add ``type``/``param``/``rtype`` fields for the hints of one Cython object.

    The hints travel on the object's signature node as JSON written by the renderer.
    Only direct field lists of this object's content are changed; nested members get
    their own transform call.
    """
    if domain != "cython":
        return
    payload = _payload(content)
    if payload is None:
        return
    try:
        hints = json.loads(payload)
        target = str(hints["target"])
        parameters = [
            (str(name), str(prefix), str(type_spelling))
            for name, prefix, type_spelling in hints["parameters"]
        ]
        return_type = hints["return"]
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        logger.warning(
            "Ignoring malformed type hints of a Cython %s",
            objtype,
            location=content,
            type="cython",
            subtype="typehints",
        )
        return

    field_lists = [child for child in content if isinstance(child, nodes.field_list)]
    created: nodes.field_list | None = None
    if not field_lists:
        created = _insert_field_list(content)
        field_lists.append(created)
    for field_list in field_lists:
        if target == "all":
            _add_all(field_list, parameters, return_type, objtype)
        else:
            _augment(
                field_list,
                parameters,
                return_type,
                objtype,
                force_rtype=target == "documented_params",
            )
    if created is not None and not len(created):
        logger.debug("No type fields for a Cython %s; removing its field list", objtype)
        content.remove(created)


def _payload(content: addnodes.desc_content) -> str | None:
    """Return the JSON hints stored on the object's first signature node, if any."""
    desc = content.parent
    if desc is None:
        return None
    for child in desc:
        if isinstance(child, addnodes.desc_signature) and "cython-type-hints" in child:
            return str(child["cython-type-hints"])
    return None


def _insert_field_list(content: addnodes.desc_content) -> nodes.field_list:
    """Create a field list before the first nested object description, or at the end."""
    field_list = nodes.field_list()
    nested = [child for child in content if isinstance(child, addnodes.desc)]
    if nested:
        content.insert(content.index(nested[0]), field_list)
    else:
        content += field_list
    return field_list


def _existing_fields(field_list: nodes.field_list) -> tuple[set[str], set[str]]:
    """Return the names that have a description field and those that have a type.

    ``return`` stands for the return value: ``:returns:`` describes it and
    ``:rtype:`` types it.
    """
    described: set[str] = set()
    typed: set[str] = set()
    for field in field_list:
        if not isinstance(field, nodes.field):
            continue
        parts = _FIELD_NAME_SPLIT.split(field[0].astext().strip())
        kind = parts[0]
        if kind == "param" and len(parts) == 2:
            described.add(parts[1])
        elif kind == "param" and len(parts) > 2:
            name = " ".join(parts[2:])
            described.add(name)
            typed.add(name)
        elif kind == "type":
            typed.add(" ".join(parts[1:]))
        elif kind in ("return", "returns"):
            described.add("return")
        elif kind == "rtype":
            typed.add("return")
    return described, typed


def _field(name: str, body: str) -> nodes.field:
    field = nodes.field()
    field += nodes.field_name("", name)
    field += nodes.field_body("", nodes.paragraph("", body))
    return field


def _field_name(name: str, prefix: str, existing: set[str]) -> str:
    """Use ``*args`` when the docstring names the parameter with its stars."""
    starred = f"{prefix}{name}"
    return starred if prefix and starred in existing else name


def _add_all(
    field_list: nodes.field_list,
    parameters: list[tuple[str, str, str]],
    return_type: Any,
    objtype: str,
) -> None:
    """autodoc's ``modify_field_list``: type every parameter and the return value."""
    described, typed = _existing_fields(field_list)
    for name, prefix, type_spelling in parameters:
        field_name = _field_name(name, prefix, described | typed)
        if field_name not in typed:
            logger.debug("Adding type %s field for %s", field_name, objtype)
            field_list += _field(f"type {field_name}", type_spelling)
        if field_name not in described:
            logger.debug("Adding param %s field for %s", field_name, objtype)
            field_list += _field(f"param {field_name}", "")
    if return_type is not None and "return" not in typed:
        logger.debug("Adding rtype field for %s", objtype)
        field_list += _field("rtype", str(return_type))


def _augment(
    field_list: nodes.field_list,
    parameters: list[tuple[str, str, str]],
    return_type: Any,
    objtype: str,
    *,
    force_rtype: bool,
) -> None:
    """autodoc's ``augment_descriptions_with_types``: type documented parameters only."""
    described, typed = _existing_fields(field_list)
    for name, prefix, type_spelling in parameters:
        field_name = _field_name(name, prefix, described)
        if field_name in described and field_name not in typed:
            logger.debug("Adding type %s field for %s", field_name, objtype)
            field_list += _field(f"type {field_name}", type_spelling)
    if return_type is None or "return" in typed:
        return
    if "return" in described or (force_rtype and return_type != "None"):
        logger.debug("Adding rtype field for %s", objtype)
        field_list += _field("rtype", str(return_type))
