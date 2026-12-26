"""Build the Matchering guides and API reference from the installed workspace."""

from importlib import metadata

from matchering import Code
from matchering.log import explanations

project = "Matchering"
copyright = "2016-2027 Sergree"
release = metadata.version("matchering")
version = release
extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.doctest",
    "sphinx.ext.intersphinx",
    "numpydoc",
    "sphinx_copybutton",
]
autodoc_typehints = "signature"
python_maximum_signature_line_length = 88
intersphinx_mapping = {
    "python": ("https://docs.python.org/3/", None),
    "numpy": ("https://numpy.org/doc/stable/", None),
}
intersphinx_timeout = 10
numpydoc_show_class_members = False
numpydoc_validation_checks = {"PR01", "PR02", "PR03"}
# Records describe attributes. Short helpers describe arguments in prose.
numpydoc_validation_exclude = {
    r"^matchering\.(Code|ModuleError|Profile|Report)$",
    r"^matchering\.report\.",
    r"^matchering\.(pcm16|pcm24|Profile\.load|Profile\.save)$",
}
rst_epilog = f"""
.. |lowess-version| replace:: {metadata.version("matchering-lowess")}
.. |resampler-version| replace:: {metadata.version("matchering-resampler")}
"""

html_theme = "furo"
html_title = f"Matchering {release}"
site_url = "https://sergree.github.io/matchering/"
html_baseurl = f"{site_url}docs/"
html_context = {"site_url": site_url}
templates_path = ["_templates"]
html_logo = "../images/logo.png"
html_favicon = "_static/favicon.png"
html_static_path = ["_static", "../landing/analytics.js"]
html_js_files = [("analytics.js", {"defer": "defer"})]
html_css_files = ["matchering.css"]
html_copy_source = False
# Keep search local to the index so it also works in a downloaded preview
html_show_search_summary = False
html_theme_options = {
    "source_repository": "https://github.com/sergree/matchering/",
    "source_branch": "develop",
    "source_directory": "docs/",
    "top_of_page_buttons": ["edit"],
    "light_css_variables": {
        "color-brand-primary": "#785000",
        "color-brand-content": "#845600",
        "color-api-name": "#714a00",
        "color-api-pre-name": "#526270",
        "color-background-secondary": "#f5f6f7",
        "color-foreground-primary": "#232d36",
    },
    "dark_css_variables": {
        "color-brand-primary": "#fed535",
        "color-brand-content": "#ffda50",
        "color-api-name": "#ffda50",
        "color-api-pre-name": "#b2bec9",
        "color-background-primary": "#181e24",
        "color-background-secondary": "#12171c",
    },
}
smartquotes = False
copybutton_prompt_text = r">>> |\.\.\. "
copybutton_prompt_is_regexp = True

# Examples write masters and profiles. Give each test group a fresh working directory.
doctest_global_setup = """
import os
import tempfile
import numpy as _np
import soundfile as _sf

_home = os.getcwd()
_work = tempfile.TemporaryDirectory()
os.chdir(_work.name)
_rng = _np.random.default_rng(42)
for _name in ("mix", "reference", "a", "b", "level", "tone"):
    _sf.write(_name + ".wav", _rng.normal(0, 0.1, (3 * 44100, 2)), 44100)
"""
doctest_global_cleanup = """
os.chdir(_home)
_work.cleanup()
"""


def append_codes(app, docname, source):
    """Build the message tables from the same formatter used by the library."""
    if docname != "codes":
        return
    app.env.note_dependency(explanations.__file__)
    explain = explanations.get_explanation_handler()
    for group, heading in [(2, "Progress"), (3, "Warnings"), (4, "Errors")]:
        rows = [heading, "-" * len(heading), "", ".. list-table::", "   :widths: 12 88", ""]
        for code in Code:
            if code.value // 1000 == group:
                rows.extend([f"   * - ``{code.value}``", f"     - {explain(code)}"])
        source[0] += "\n\n" + "\n".join(rows) + "\n"


def resolve_array_like(app, env, node, contnode):
    """Link NumPy's internal ArrayLike alias to its public documentation."""
    target = node.get("reftarget", "")
    if target.startswith("numpy.") and target.endswith(".ArrayLike"):
        node["reftarget"] = "numpy.typing.ArrayLike"
        node["reftype"] = "data"


def canonical_home(app, pagename, templatename, context, doctree):
    """Use the directory URL for the documentation home page."""
    if pagename == "index":
        context["pageurl"] = app.config.html_baseurl


def setup(app):
    """Build the message tables and resolve ArrayLike before Intersphinx runs."""
    app.connect("html-page-context", canonical_home)
    app.connect("source-read", append_codes)
    app.connect("missing-reference", resolve_array_like, priority=400)
