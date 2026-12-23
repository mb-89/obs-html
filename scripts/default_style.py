"""What RUNME.cmd does before each start of obs-html: it installs the default style component where it is missing.

A failed install stops nothing: a call with ``--style`` needs no default style, and any other names the
missing one with its remedy (spec/configuration.md, Default style).
"""
import subprocess

from obs_html.errors import InputError
from obs_html.styles import DEFAULT_STYLE, default_style

try:
    default_style()
except InputError:
    subprocess.run(["obs-components", "install", DEFAULT_STYLE], check=False)
