"""Shared command and path helpers for integration tests."""

from __future__ import annotations

import html
import os
import re
import subprocess
import sys
import zlib
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = PROJECT_ROOT / "src"


def build_sphinx(
    project: Path,
    *,
    workers: int = 1,
    warning_is_error: bool = True,
    output_name: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Build an isolated project and retain complete diagnostics for failures."""
    output_name = output_name or f"html-{workers}"
    build_root = project / "_build"
    output = build_root / output_name
    doctrees = build_root / f"doctrees-{output_name}"
    command = [
        sys.executable,
        "-P",
        "-m",
        "sphinx",
        "-vv",
        "-b",
        "html",
        "-j",
        str(workers),
        "-d",
        str(doctrees),
    ]
    if warning_is_error:
        command.append("-W")
    command.extend(
        ["-c", str(project), str(project / "docs"), str(output)]
    )
    environment = os.environ.copy()
    existing_pythonpath = environment.get("PYTHONPATH")
    pythonpath = [str(SOURCE_ROOT)]
    if existing_pythonpath:
        pythonpath.append(existing_pythonpath)
    environment["PYTHONPATH"] = os.pathsep.join(pythonpath)
    return subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


def assert_sphinx_success(result: subprocess.CompletedProcess[str]) -> None:
    """Show captured verbose diagnostics only when a Sphinx build fails."""
    diagnostics = result.stdout + result.stderr
    if len(diagnostics) > 12000:
        diagnostics = (
            diagnostics[:6000]
            + "\n... verbose build output truncated ...\n"
            + diagnostics[-6000:]
        )
    assert result.returncode == 0, (
        f"Sphinx build failed with exit code {result.returncode}.\n{diagnostics}"
    )


_SIGNATURE = re.compile(r'<dt class="sig sig-object cython"[^>]*>(.*?)</dt>', re.DOTALL)
_SOURCE_LINK = re.compile(r'<a [^>]*><span class="viewcode-link">.*?</span></a>', re.DOTALL)
_INTERNAL_LINK = re.compile(
    r'<a class="reference internal" href="[^"]*" title="([^"]*)">(.*?)</a>', re.DOTALL
)


def _signature_text(signature: str) -> str:
    """Return the plain text of one signature's HTML, without its header links."""
    return (
        html.unescape(re.sub(r"<[^>]+>", "", _SOURCE_LINK.sub("", signature)))
        .rstrip("¶ \n")
        .strip()
    )


def cython_signatures(page_html: str) -> list[str]:
    """Return the text of every rendered Cython signature, without the header link.

    A ``[source]`` link is dropped too; it is not part of the signature.
    """
    return [_signature_text(signature) for signature in _SIGNATURE.findall(page_html)]


def cython_signature_links(page_html: str) -> dict[str, list[tuple[str, str]]]:
    """Map each Cython signature's text to its type links as (text, title) pairs."""
    links: dict[str, list[tuple[str, str]]] = {}
    for signature in _SIGNATURE.findall(page_html):
        pairs = links.setdefault(_signature_text(signature), [])
        for title, inner in _INTERNAL_LINK.findall(signature):
            if "viewcode-link" in inner:
                continue
            pairs.append((html.unescape(re.sub(r"<[^>]+>", "", inner)), html.unescape(title)))
    return links


def cython_reference_types(page_html: str) -> set[str]:
    """Return the object types that resolved Cython cross-references on a page link to.

    Only reference links count: every signature also carries a ``headerlink`` permalink to
    its own ``#cython-<type>-<hash>`` anchor, which would match without any reference.
    Links inside Cython signatures (linked types) are not counted; use
    ``cython_signature_links``.
    """
    return set(
        re.findall(
            r'<a class="reference internal" href="[^"#]*#cython-([a-z]+)-[0-9a-f]+"',
            _SIGNATURE.sub("", page_html),
        )
    )


def _inventory_lines(path: Path) -> list[str]:
    """Return the object lines of a Sphinx version 2 objects.inv."""
    header_lines = 4
    raw = path.read_bytes().split(b"\n", header_lines)
    return zlib.decompress(raw[header_lines]).decode("utf-8").splitlines()


def read_inventory(path: Path) -> dict[str, str]:
    """Map object names to `domain:role` from a Sphinx version 2 objects.inv.

    Python domain lines are skipped; use `read_inventory_entries` for them.
    """
    inventory: dict[str, str] = {}
    for line in _inventory_lines(path):
        name, role, *_ = line.split(" ", 2)
        if role.startswith("py:"):
            continue
        inventory[name] = role
    return inventory


def read_inventory_entries(path: Path) -> dict[tuple[str, str], str]:
    """Map ``(name, domain:role)`` to the URI of every objects.inv line."""
    entries: dict[tuple[str, str], str] = {}
    for line in _inventory_lines(path):
        name, role, _priority, uri, _display = line.split(" ", 4)
        if uri.endswith("$"):
            uri = uri[:-1] + name
        entries[(name, role)] = uri
    return entries
