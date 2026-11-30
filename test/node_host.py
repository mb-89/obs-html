"""The test process's one Node.js: a test runs a Node script through it and starts no process.

Reader: whoever writes a test that runs JavaScript in Node. ``node_host`` (conftest.py) is
session-scoped, so its one start belongs to no test (SE's spawn guard); each ``run``, ``eval`` and
``check`` runs in a worker thread of that process (node-host.cjs) and answers as
``subprocess.run`` would, a ``CompletedProcess`` with the exit code, stdout and stderr. The real
Node.js of the product's door (verdicts.py, ``run_node``) keeps its one contract test,
test_print_verdicts.py.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

HOST = Path(__file__).resolve().parent / "node-host.cjs"
ROOT = HOST.parent.parent


class NodeHost:
    """One Node.js process, started at the first request and ended by ``close``."""

    def __init__(self) -> None:
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._process is not None and self._process.poll() is None:
            return
        node = shutil.which("node")
        if node is None:
            raise RuntimeError("test/node_host.py: Node.js is not on PATH. Remedy: install Node.js 22 or newer.")
        self._process = subprocess.Popen([node, "--experimental-vm-modules", str(HOST)],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         text=True, encoding="utf-8", bufsize=1, cwd=ROOT,
                                         env={**os.environ, "NODE_NO_WARNINGS": "1"})

    def _ask(self, request: dict, args: list[str]) -> subprocess.CompletedProcess:
        with self._lock:
            self.start()
            self._process.stdin.write(json.dumps(request) + "\n")
            self._process.stdin.flush()
            line = self._process.stdout.readline()
        if not line:
            raise RuntimeError("test/node_host.py: node-host.cjs ended without an answer.")
        answer = json.loads(line)
        return subprocess.CompletedProcess(args, answer["code"], answer["stdout"], answer["stderr"])

    def run(self, script: Path, *argv: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        """``node <script> <argv>``, from the repository's root."""
        return self._ask({"op": "run", "script": str(script), "argv": list(argv), "env": env or {}},
                         ["node", str(script), *argv])

    def eval(self, code: str) -> subprocess.CompletedProcess:
        """``node -e <code>``."""
        return self._ask({"op": "eval", "code": code}, ["node", "-e", code])

    def check(self, script: Path) -> subprocess.CompletedProcess:
        """``node --check <script>``."""
        return self._ask({"op": "check", "script": str(script)}, ["node", "--check", str(script)])

    def close(self) -> None:
        if self._process is not None:
            self._process.stdin.close()
            self._process.wait(timeout=10)
            self._process = None
