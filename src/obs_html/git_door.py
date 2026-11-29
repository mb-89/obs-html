"""The git door: the one place obs-html starts git, for the bounded read-only queries of generation provenance.

Reader: whoever changes how a build records its generator's and target's commit and version
(render.py, ``_generation``), or a test that needs those answers without a process. ``output`` is
the door; the suite swaps it for its in-process fake (test/git_fake.py) and only the door's
contract test (test/test_git_door.py) runs ``real``.
"""

from __future__ import annotations

import subprocess
from pathlib import Path


def real(directory: Path, *arguments: str) -> str | None:
    """Run ``git -C directory *arguments``; unavailable Git, a failing query or empty output is None."""
    try:
        result = subprocess.run(["git", "-C", str(directory), *arguments], capture_output=True, text=True,
                                encoding="utf-8", check=False)
    except FileNotFoundError:
        return None
    if result.returncode:
        return None
    return result.stdout.strip() or None


output = real
