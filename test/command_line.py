"""The command-line door's fake: a command the tests would start as a process runs in this one.

Reader: a test that runs obs-document, obs-html or another command of this environment, or code
that does so through ``subprocess.run`` (the core's adapter call, ``obs-html --build-own-spec``).

``run`` takes the command and the options ``subprocess.run`` takes and returns what it returns, a
``subprocess.CompletedProcess``. It knows three shapes of command:

- ``python -m <module> ...``, ``python -c <code> ...`` and ``python <script> ...``, where ``python``
  is this interpreter;
- ``uv run [options] <program> ...``, where the project uv would run in is this checkout or the
  core's (``CORE_ROOT``), both of which this environment installs, or none named and none found,
  where uv runs the program as it finds it, from this environment;
- ``<program> ...``, a console script of this environment (``obs-html``, ``obs-document``).

The code runs in this process with the command's arguments, working folder, environment and
standard input, and its standard output and error captured where the command asks for it, then
all four are put back. A program's exit, ``SystemExit`` or a raised error, becomes its exit code,
as the process would end. Any other command fails the test: it is another door's.

``installed`` is the fixture-free form the tests use: it patches the core's adapter call
(``obs.document.run_adapter``), the core's command-fence shell (``obs.commands.run_shell``),
obs-html's own call of the core and the shared spec builder's commands, so a build that crosses
from the core to the adapter and back stays in this process.
Session builds enter it explicitly in ``spec_artifact`` before function fixtures run.
The door's contract test,
``test/test_cli.py``'s ``test_installed_command_renders_through_the_adapter_contract``, runs the
real command once and holds it to what this fake assumes: the exit code, stdout and stderr.
"""
from __future__ import annotations

import contextlib
import importlib
import io
import os
import runpy
import shlex
import subprocess
import sys
import threading
import traceback
from importlib.metadata import entry_points
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE_ROOT = Path(os.environ.get("OBS_CORE_ROOT") or ROOT.parent / "obs").resolve()
# The projects whose code this environment installs, so a uv run in them runs the code imported here.
PROJECTS = (ROOT, CORE_ROOT)
# The interpreter's flags that change nothing the code under test sees in this process.
INTERPRETER_FLAGS = {"-I", "-B", "-u", "-E", "-s", "-S"}
# uv run's options that take a value, which come before the program.
UV_VALUED = {"--project", "--directory", "--python", "-p", "--with", "--env-file", "--extra", "--group",
             "--package", "--index", "--default-index", "--cache-dir", "--config-file"}


class _Streams(io.TextIOBase):
    """A standard stream that writes to the stream a thread set for itself, else to the one it
    replaced: a server that runs in a thread of its own keeps its output apart from the test's."""

    def __init__(self, name: str) -> None:
        self.name, self.local = name, threading.local()
        self.fallback = getattr(sys, name)

    def target(self):
        return getattr(self.local, "stream", None) or self.fallback

    def write(self, text: str) -> int:
        return self.target().write(text)

    def flush(self) -> None:
        self.target().flush()

    def writable(self) -> bool:
        return True

    def isatty(self) -> bool:
        return False

    @property
    def encoding(self) -> str:
        return "utf-8"

    @property
    def buffer(self):
        return getattr(self.target(), "buffer", None)


def _stream(name: str) -> _Streams:
    current = getattr(sys, name)
    if isinstance(current, _Streams):
        return current
    stream = _Streams(name)
    setattr(sys, name, stream)
    return stream


@contextlib.contextmanager
def _redirected(name: str, into: io.StringIO | None):
    """This thread's ``sys.<name>`` goes to ``into`` while the block runs; None keeps it."""
    if into is None:
        yield
        return
    stream = _stream(name)
    before = getattr(stream.local, "stream", None)
    stream.local.stream = into
    try:
        yield
    finally:
        stream.local.stream = before


def streams() -> tuple:
    """The standard output and error this thread writes to, for a thread it starts (``streams_of``)."""
    return tuple(getattr(_stream(name).local, "stream", None) for name in ("stdout", "stderr"))


@contextlib.contextmanager
def streams_of(given: tuple):
    """This thread writes to the streams ``streams()`` gave, while the block runs."""
    with _redirected("stdout", given[0]), _redirected("stderr", given[1]):
        yield


def _program(name: str):
    """The function a console script of this environment calls, or None."""
    for point in entry_points(group="console_scripts", name=name):
        return point.load()
    return None


def _python(executable: str) -> bool:
    return Path(executable).name.startswith("python") and (
        Path(executable).resolve() == Path(sys.executable).resolve() or Path(executable).name in ("python", "python3"))


def _uv_project(arguments: list[str], cwd: Path, environment: dict[str, str]) -> tuple[Path | None, list[str], bool]:
    """The project of ``uv run <arguments>``, the command after its options and whether the options
    or UV_PROJECT named the project."""
    project, at = None, 0
    while at < len(arguments) and arguments[at].startswith("-"):
        option, _, value = arguments[at].partition("=")
        if option in UV_VALUED and not value:
            value, at = arguments[at + 1], at + 1
        if option in ("--project", "--directory"):
            project = Path(value)
        at += 1
    named = project is not None or bool(environment.get("UV_PROJECT"))
    project = project or (Path(environment["UV_PROJECT"]) if environment.get("UV_PROJECT") else cwd)
    project = (cwd / project).resolve()
    for folder in (project, *project.parents):
        if (folder / "pyproject.toml").is_file():
            return folder, arguments[at:], named
    return None, arguments[at:], named


def _target(command: list[str], cwd: Path, environment: dict[str, str]):
    """What ``command`` runs: a callable of no arguments that returns the exit code, and the argv
    the code sees; AssertionError for a command that is another door's."""
    head, *rest = command
    if Path(head).stem.lower() == "uv" and rest[:1] == ["run"]:
        project, rest, named = _uv_project(rest[1:], cwd, environment)
        if project is None and named:
            return (lambda: _refuse(f"error: No `pyproject.toml` found in `{cwd}` or any parent directory")), command
        if project is not None and project not in PROJECTS:
            raise AssertionError(f"test/command_line.py: uv run in {project}, a project this environment does not "
                                 f"install; the fake runs only the code of {ROOT} and {CORE_ROOT}")
        return _target(rest, cwd, environment)
    if _python(head):
        while rest[:1] and rest[0] in INTERPRETER_FLAGS:
            rest = rest[1:]
        if rest[:1] == ["-m"]:
            module = rest[1]
            return (lambda: _main(importlib.import_module(module).main, rest[2:])), [module, *rest[2:]]
        if rest[:1] == ["-c"]:
            code = rest[1]
            return (lambda: _code(code)), ["-c", *rest[2:]]
        if rest and not rest[0].startswith("-"):
            script = str(cwd / rest[0])
            return (lambda: runpy.run_path(script, run_name="__main__") and 0), [script, *rest[1:]]
    elif (function := _program(Path(head).name)) is not None:
        return (lambda: _main(function, rest)), [head, *rest]
    raise AssertionError(f"test/command_line.py: {' '.join(map(str, command))} is no command of this environment "
                         "the command-line door runs; it is another door's")


def _refuse(message: str) -> int:
    print(message, file=sys.stderr)
    return 2


def _main(function, arguments: list[str]) -> int:
    return function(list(arguments))


def _code(code: str) -> int:
    exec(compile(code, "<string>", "exec"), {"__name__": "__main__"})
    return 0


def _exit_code(run) -> int:
    """The exit code of ``run()`` as the process ends: SystemExit's code, 1 with the traceback on
    stderr for an error, and a message for a SystemExit that carries one."""
    try:
        code = run()
    except SystemExit as stop:
        if stop.code is None or isinstance(stop.code, int):
            return stop.code or 0
        print(stop.code, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    except Exception:  # noqa: BLE001 - a process prints the traceback of what it did not catch
        traceback.print_exc()
        return 1
    return code if isinstance(code, int) else 0


def run(command, *, cwd=None, env=None, input=None, capture_output=False, stdout=None, stderr=None,
        text=None, encoding=None, errors=None, check=False, timeout=None, **_options) -> subprocess.CompletedProcess:
    """``subprocess.run`` for a command of this environment, in this process (the module's docstring)."""
    command = [os.fspath(part) for part in command]
    folder = Path(cwd).resolve() if cwd is not None else Path.cwd()
    environment = dict(os.environ if env is None else env)
    function, argv = _target(command, folder, environment)
    as_text = bool(text or encoding or errors)
    out = io.StringIO() if capture_output or stdout == subprocess.PIPE else None
    err = (out if stderr == subprocess.STDOUT else io.StringIO() if capture_output or stderr == subprocess.PIPE
           else None)
    given = input.decode("utf-8") if isinstance(input, bytes) else input
    before = (Path.cwd(), dict(os.environ), sys.argv, sys.stdin)
    try:
        os.chdir(folder)
        os.environ.clear()
        os.environ.update(environment)
        sys.argv = argv
        if given is not None:
            sys.stdin = io.StringIO(given)
        with _redirected("stdout", out), _redirected("stderr", err):
            code = _exit_code(function)
            sys.stdout.flush()
    finally:
        os.chdir(before[0])
        os.environ.clear()
        os.environ.update(before[1])
        sys.argv, sys.stdin = before[2], before[3]
    output = out.getvalue() if out is not None else None
    error = err.getvalue() if err is not None and err is not out else None
    if not as_text:
        output, error = (None if value is None else value.encode("utf-8") for value in (output, error))
    completed = subprocess.CompletedProcess(command, code, output, error)
    if check:
        completed.check_returncode()
    return completed


def run_adapter(command: list[str], cwd: Path, capture: bool) -> subprocess.CompletedProcess:
    """The core's ``obs.document.run_adapter`` through this door."""
    return run(command, cwd=cwd, capture_output=capture, text=capture or None)


def run_shell(command: str, cwd: Path, environment: dict[str, str] | None,
              timeout_seconds: int) -> subprocess.CompletedProcess:
    """The core's command-fence shell (``obs.commands.run_shell``) through this door: the fence's
    command line, split as the shell splits it, runs here with its stdout and stderr together."""
    return run(shlex.split(command), cwd=cwd, env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
               text=True)


def answer_core_git(run_git) -> None:
    """The core's source-archive git queries (``obs.sources.run_git``) answered by ``run_git``."""
    from obs import sources
    sources.run_git = run_git


def core_lockfiles() -> tuple[str, ...]:
    """The lock files the core's source archive asks git about (``obs.sources.LOCKFILES``)."""
    from obs import sources
    return tuple(sources.LOCKFILES)


@contextlib.contextmanager
def installed():
    """Core, adapter and shared spec-build commands, and the core's command fences, run in this
    process while the block runs."""
    from conftest import spec_build
    from obs import commands, document
    from obs_html import cli
    real = (document.run_adapter, commands.run_shell, cli.subprocess, spec_build.subprocess)
    document.run_adapter = run_adapter
    commands.run_shell = run_shell
    cli.subprocess = _Subprocess()
    spec_build.subprocess = _Subprocess()
    try:
        yield
    finally:
        document.run_adapter, commands.run_shell, cli.subprocess, spec_build.subprocess = real


class _Subprocess:
    """The ``subprocess`` module as obs_html.cli sees it: ``run`` through this door."""
    CompletedProcess, PIPE, STDOUT = subprocess.CompletedProcess, subprocess.PIPE, subprocess.STDOUT

    def __getattr__(self, name: str):
        return getattr(subprocess, name)

    @staticmethod
    def run(*arguments, **options):
        return run(*arguments, **options)
