"""The one-page README check at commit: runs se's scripts/readme.py check on this checkout (the
guidance note readme-is-one-page; se.toml [commit_checks] readme; CI runs it in the job readme).

Reader: whoever changes README.md or how its shape is checked.

se's root is SE_ROOT where the environment sets it, else the plugin folder ~/.claude/skills/se.
Exit code that of readme.py check; 2 where neither holds scripts/readme.py, naming the remedy.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def se_root() -> Path:
    return Path(os.environ.get("SE_ROOT") or Path.home() / ".claude" / "skills" / "se")


def main() -> int:
    script = se_root() / "scripts" / "readme.py"
    if not script.is_file():
        print(f"readme check: {script} does not exist. Set SE_ROOT to an se checkout that holds "
              "scripts/readme.py, or update se (/se:update).", file=sys.stderr)
        return 2
    return subprocess.run(["uv", "run", "--no-project", "python", str(script), "check", "--root", str(ROOT)],
                          check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
