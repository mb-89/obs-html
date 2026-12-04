"""The adapter component, this checkout, for the machine folders the tests build in.

Reader: whoever changes how the tests give a build its adapter (test/conftest.py, test/unchanged_output.py).

The core finds an adapter only at ``<machine>/components/<name>`` (obs's ``src/obs/adapter.py``,
``adapter_location``) and runs its adapter.json commands there. Tests create no symbolic links,
hard links or junctions, which a host without the privilege refuses, so ``install_into`` makes that
folder a plain one holding a copy of the checkout's adapter.json whose ``uv run`` commands name the
checkout as their project: the core reads the manifest from the machine folder and the adapter runs
from the checkout.
"""
from __future__ import annotations

import json
from pathlib import Path

COMMANDS = ("command", "serve")


def install_into(machine: Path, root: Path) -> str:
    """Install the checkout ``root`` in the machine folder ``machine`` as the adapter component its
    adapter.json names, and return that name. A ``KeyError``, an ``OSError`` or a ``ValueError``
    names a checkout without a readable adapter.json or without a name in it."""
    manifest = json.loads((root / "adapter.json").read_text(encoding="utf-8"))
    for key in COMMANDS:
        command = manifest.get(key)
        if isinstance(command, list) and command[:2] == ["uv", "run"]:
            manifest[key] = ["uv", "run", "--project", str(root.resolve()), *command[2:]]
    folder = machine / "components" / manifest["name"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "adapter.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest["name"]
