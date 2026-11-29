"""obs-html serve in the test's process for the tests of the answers sink, with every wait bounded.

Reader: a test of obs-html serve (test_serve.py, test_answers_browser.py).

``started`` runs ``obs-html serve ...`` in a thread of its own, its output apart from the test's
(test/command_line.py, the command-line door's fake), and returns once the command printed its
URL, its first stdout line; ``finished`` waits for its exit and ``stop`` shuts its server down as
the process's end would. Neither waits longer than ``WAIT`` seconds: a hanging server fails the
test instead of the suite.
"""
from __future__ import annotations

import io
import json
import queue
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import command_line
from obs_html import cli, serve

WAIT = 30
# Loopback only: no proxy the environment names may carry a request to the local server.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class _Tracked(serve._Server):
    """obs-html serve's server, known by the thread that made it, so ``stop`` can shut it down."""
    made: dict[threading.Thread, list[serve._Server]] = {}

    def __init__(self, *arguments, **options) -> None:
        super().__init__(*arguments, **options)
        self.made.setdefault(threading.current_thread(), []).append(self)
        self.streams = command_line.streams()

    def process_request_thread(self, request, client_address) -> None:
        """Each request's thread writes where the command's own thread writes, as one process would."""
        with command_line.streams_of(self.streams):
            super().process_request_thread(request, client_address)


serve._Server = _Tracked


class _Lines(io.TextIOBase):
    """A standard output whose every complete line goes onto ``lines``."""

    def __init__(self, lines: queue.Queue) -> None:
        self.lines, self.pending = lines, ""

    def write(self, text: str) -> int:
        self.pending += text
        while "\n" in self.pending:
            line, self.pending = self.pending.split("\n", 1)
            self.lines.put(line + "\n")
        return len(text)

    def writable(self) -> bool:
        return True

    def close_lines(self) -> None:
        if self.pending:
            self.lines.put(self.pending)
        self.lines.put(None)


@dataclass
class Served:
    thread: threading.Thread
    url: str
    lines: queue.Queue = field(repr=False)
    stderr: io.StringIO = field(repr=False)
    exit: list = field(repr=False)

    def finished(self) -> tuple[int, str, str]:
        """The exit code, the rest of stdout and stderr once the command exits, within WAIT seconds."""
        self.thread.join(timeout=WAIT)
        if self.thread.is_alive():
            self.stop()
            raise AssertionError(f"test/serving.py: obs-html serve did not exit within {WAIT} s")
        out = []
        while (line := self.lines.get(timeout=WAIT)) is not None:
            out.append(line)
        return self.exit[0], "".join(out), self.stderr.getvalue()

    def stop(self) -> None:
        for server in _Tracked.made.pop(self.thread, []):
            server.shutdown()
        self.thread.join(timeout=WAIT)


def run(*arguments: object) -> subprocess.CompletedProcess:
    """obs-html serve with ``arguments`` to its exit, within WAIT seconds."""
    return command_line.run([sys.executable, "-m", "obs_html.cli", "serve", *map(str, arguments)],
                            capture_output=True, text=True, encoding="utf-8", timeout=WAIT, check=False)


def started(artifact: Path, *arguments: object) -> Served:
    """obs-html serve on ``artifact`` with ``arguments``, once it printed its URL."""
    lines: queue.Queue = queue.Queue()
    out, err, exit = _Lines(lines), io.StringIO(), []

    def serving() -> None:
        with command_line._redirected("stdout", out), command_line._redirected("stderr", err):
            exit.append(command_line._exit_code(lambda: cli.main(["serve", str(artifact), *map(str, arguments)])))
        out.close_lines()

    thread = threading.Thread(target=serving, daemon=True)
    thread.start()
    served = Served(thread, "", lines, err, exit)
    try:
        url = lines.get(timeout=WAIT)
    except queue.Empty:
        served.stop()
        raise AssertionError(f"test/serving.py: obs-html serve printed no URL within {WAIT} s")
    if url is None:
        thread.join(timeout=WAIT)
        raise AssertionError(f"test/serving.py: obs-html serve exited {exit[:1]}: {err.getvalue()}")
    served.url = url.strip()
    return served


def post(url: str, body: bytes, content_type: str = "application/json") -> tuple[int, dict]:
    """POST ``body`` to ``url``; the status and the JSON the server answered."""
    request = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": content_type})
    try:
        with OPENER.open(request, timeout=WAIT) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())
