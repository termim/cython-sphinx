from pathlib import Path
import sys


project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root / "src"))

import cython_sphinx_plugin  # noqa: E402  (needs src on sys.path)

release = cython_sphinx_plugin.__version__
version = ".".join(release.split(".")[:2])

project = "Cython Sphinx Plugin"
root_doc = "index"
extensions = ["myst_parser", "cython_sphinx_plugin"]
source_suffix = {
    ".rst": "restructuredtext",
    ".md": "markdown",
}
suppress_warnings = ["myst.xref_missing"]
example_root = Path(__file__).resolve().parent / "example"
cython_source_roots = [str(example_root)]
cython_include_dirs = [str(example_root)]
# Add [source] links and highlighted pages for the example's Cython objects.
cython_viewcode = True
# Document the private ``_palette`` module under its public name, ``palette``.
cython_module_aliases = {"_palette": "palette"}
html_theme = "classic"
html_theme_options = {"stickysidebar": True}
# The classic theme's default sidebar has no site navigation, and the index toctree is
# hidden, so list every page in the sidebar. The global toctree already expands the
# current page's sections, so the local toctree would repeat them.
html_sidebars = {
    "**": [
        "globaltoc.html",
        "relations.html",
        "sourcelink.html",
        "searchbox.html",
    ]
}
