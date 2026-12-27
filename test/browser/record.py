"""The browser door's recorder: it makes the recordings the fake browser answers from, one for each
state test/browser/expectations.yaml lists, in the real Chromium (browser-door.md, Recording and replay).

Reader: whoever adds or changes a state, or asks what a test run does before its first test.

    uv run python test/browser/record.py              # every stale state, and the print
    uv run python test/browser/record.py --missing    # only what has no recording yet
    uv run python test/browser/record.py --all        # every state and the print
    uv run python test/browser/record.py NAME ...     # these states (``print`` is the fixture print)

A recording is no source: Git ignores test/browser/recordings, and a test run calls this script before
its first test (test/conftest.py, ``record_states``). For each state the fake browser lists what the page
asks at each step, then full Chromium opens the state's artifact at the state's context (a phone's at
test/conftest.py's PHONE_CONTEXT, a viewer frame's in the scripts-only sandboxed srcdoc frame,
test/preview.py), takes each step and runs every expectation's probe after it. ``print`` prints the fixture
Document by the PDF path into test/browser/recordings/fixture-print.pdf, which the PDF inspection tools
read. The states are recorded side by side, one Chromium and one fake browser for each core.

A run that finds nothing changed since the last one (``inputs``) builds no artifact and starts no browser.
"""
from __future__ import annotations

import argparse
import atexit
import concurrent.futures
import functools
import hashlib
import multiprocessing
import os
import re
import shutil
import sys
import tempfile
import traceback
from importlib import metadata
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

PRINT = "print"


# Beside the recordings: the digest of all they were made from, once every one of them was current.
CURRENT = "current"


def inputs() -> str:
    """The digest of all a recording depends on: the adapter's code, the tests' code and fixtures, the
    settings that choose the style and the core, the installed style, and the installed packages, among them the core and Playwright, which pins the Chromium. A change of any of it
    has each state's own digests compared (door.stale), and the fixture print made again."""
    import style_component
    from browser import door

    packages = sorted({f"{each.name}=={each.version}" for each in metadata.distributions()})
    found = hashlib.sha256(" ".join([sys.platform, *packages]).encode())
    for path in (door.ROOT / "pyproject.toml", door.ROOT / "se.toml", *sorted(style_component.CACHE.rglob("*.css"))):
        found.update(path.read_bytes())
    for folder in (door.ROOT / "src", door.ROOT / "test"):
        for path in sorted(folder.rglob("*")):
            if path.is_file() and not {"node_modules", "__pycache__", door.RECORDINGS.name} & set(path.parts):
                found.update(path.relative_to(door.ROOT).as_posix().encode() + b"\0" + path.read_bytes())
    return found.hexdigest()


def listen(page) -> None:
    """Keep the page's errors (``page.door_errors``) from before it loads: a probe-only state's
    recording holds them, as a test on the fake would have heard them."""
    page.door_errors = []
    page.on("pageerror", lambda error: page.door_errors.append(str(error)))


def chromium_opener(name: str, artifact: Path, folder: Path, browser, phone_browser):
    """What opens the state ``name`` in Chromium and answers (page, target), the page and the page or
    frame the artifact runs in: a viewer frame's in the scripts-only sandboxed srcdoc frame
    (test/preview.py), a phone's on ``phone_browser`` at PHONE_CONTEXT, any other on ``browser``."""
    import conftest
    from browser import door

    context = door.states()[name]["context"]
    width, height = context["viewport"]

    # ``scrollbars: hidden`` gives scrollbars that take no room (conftest.hide_scrollbars), as a
    # test of what lies over what in the preview frames reads them.
    hidden = context.get("scrollbars") == "hidden"

    def open_chromium():
        if context["frame"] == "viewer":
            # The preview's wrapper page with the state's media, colour scheme and motion, as a
            # top-level state's page has them: a frame takes its page's emulation.
            from preview import READY, SANDBOXES, preview_wrapper

            wrapper = folder / "preview-viewer.html"
            wrapper.write_text(preview_wrapper(artifact.read_text(encoding="utf-8"), SANDBOXES["null-origin"],
                                               width, height), encoding="utf-8")
            page = browser.new_page(viewport={"width": 1200 if width <= 1100 else width + 100, "height": 800},
                                    color_scheme=context["scheme"])
            if hidden:
                conftest.hide_scrollbars(page)
            page.emulate_media(media=context["media"], reduced_motion=context["motion"])
            listen(page)
            page.goto(wrapper.as_uri())
            frame = page.locator("#artifact").element_handle().content_frame()
            frame.evaluate(READY)
            return page, frame
        phone = conftest.PHONE_CONTEXT if context["touch"] and phone_browser is browser else {}
        page = (phone_browser if context["touch"] else browser).new_page(
            viewport={"width": width, "height": height}, color_scheme=context["scheme"], **phone)
        if hidden:
            conftest.hide_scrollbars(page)
        page.emulate_media(media=context["media"], reduced_motion=context["motion"])
        listen(page)
        page.goto(artifact.as_uri())
        return page, page
    return open_chromium


@functools.cache
def _tools():
    """This process's one Chromium, one fake browser and folder for artifacts."""
    from playwright.sync_api import sync_playwright

    import conftest
    from browser.fake_page import FakeBrowser

    playwright = sync_playwright().start()
    browser, fake = playwright.chromium.launch(executable_path=conftest._full_chromium()), FakeBrowser()
    scratch = tempfile.TemporaryDirectory()

    def close() -> None:
        browser.close()
        playwright.stop()
        fake.close()
        scratch.cleanup()

    # A pool's process ends without atexit's handlers, but with those of multiprocessing.
    (multiprocessing.util.Finalize(None, close, exitpriority=10) if multiprocessing.parent_process()
     else atexit.register(close))
    return browser, fake, Path(scratch.name)


class _Pages:
    """The one Chromium as the recorder opens it: each page in a context of its own, closed with ``close``."""

    def __init__(self, browser) -> None:
        self._browser = browser
        self._contexts = []

    def new_page(self, viewport: dict | None = None, color_scheme: str | None = None, **context):
        self._contexts.append(self._browser.new_context(viewport=viewport, color_scheme=color_scheme, **context))
        return self._contexts[-1].new_page()

    def close(self) -> None:
        for context in self._contexts:
            context.close()
        self._contexts.clear()


@functools.cache
def _artifact(source: str) -> Path:
    """The artifact of ``source``, built once in this process for all the states that open it."""
    from browser import door

    name = next(name for name, state in door.states().items() if state["artifact"] == source)
    folder = _tools()[2] / re.sub(r"[^a-z0-9]+", "-", source.lower())
    folder.mkdir()
    return door.build_artifact(name, folder)


def record_states(names: list[str], check: bool) -> list[str]:
    """Record the states ``names``, of one artifact; with ``check`` only those whose recording is stale.
    The paths written."""
    from browser import door

    browser, fake, scratch = _tools()
    written = []
    for name in names:
        artifact = _artifact(door.states()[name]["artifact"])
        if check and not door.stale(name, artifact, door.load_recording(name)):
            continue
        folder = scratch / f"state-{name}"
        folder.mkdir()
        pages, fake_page = _Pages(browser), fake.new_page()
        try:
            taken = door.record_state(name, artifact, fake_page, chromium_opener(name, artifact, folder, pages, pages))
        finally:
            fake_page.close()
            pages.close()
        written.append(door.write_recording(taken).relative_to(door.ROOT).as_posix())
    return written


def _told(task, *arguments) -> list[str]:
    """``task`` in a pool's process, whose error comes back as its text: some errors do not survive the way."""
    try:
        return task(*arguments)
    except Exception:
        raise RuntimeError(f"{task.__name__} {arguments}\n{traceback.format_exc()}") from None


def record_print() -> list[str]:
    """Print the fixture Document in the one Chromium by the PDF path."""
    from browser import door
    from obs_html import pdf

    browser, _fake, scratch = _tools()
    real = type("Chromium", (), {"launch": staticmethod(lambda executable_path=None: _Unclosed(browser))})
    original = pdf.sync_playwright
    pdf.sync_playwright = lambda: _Context(type("Playwright", (), {"chromium": real})())
    try:
        printed = door.print_fixture(scratch / PRINT)
    finally:
        pdf.sync_playwright = original
    door.PRINTED_PDF.parent.mkdir(exist_ok=True)
    shutil.copyfile(printed, door.PRINTED_PDF)
    return [door.PRINTED_PDF.relative_to(door.ROOT).as_posix()]


# The most states one process takes at a time: the fixtures many states open are shared between processes.
TOGETHER = 4


def record(names: list[str], printing: bool, check: bool = False) -> list[str]:
    """Record the states ``names`` and, where ``printing``, the fixture print, in one process for each
    core; with ``check`` only the stale ones. The paths written."""
    import conftest
    from browser import door

    conftest.install_test_packages()  # It runs without pytest, whose session start installs them.
    door.RECORDINGS.mkdir(exist_ok=True)
    of: dict[str, list[str]] = {}
    # A state whose probe takes the mouse and keyboard itself lasts long: it has a process of its own, from the start.
    walked = [name for name in names if any("probe" in step and callable(door.probe_script(step)) for step in door.states()[name]["steps"])]
    for name in names:
        if name not in walked:
            of.setdefault(door.states()[name]["artifact"], []).append(name)
    tasks = [states[at:at + TOGETHER] for states in of.values() for at in range(0, len(states), TOGETHER)]
    # The states with the most steps first, so that no process is left with a long one at the end.
    tasks.sort(key=lambda task: -sum(len(door.states()[name]["steps"]) for name in task))
    tasks = [*([name] for name in walked), *tasks]
    workers = min(os.cpu_count() or 1, len(tasks) + printing)
    if not workers:
        return []
    with concurrent.futures.ProcessPoolExecutor(workers, multiprocessing.get_context("spawn")) as pool:
        running = [pool.submit(_told, record_print)] if printing else []
        running += [pool.submit(_told, record_states, task, check) for task in tasks]
        return [path for each in running for path in each.result()]


class _Context:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self.value

    def __exit__(self, *_):
        return False


class _Unclosed:
    """The recorder's one browser as the PDF path's launch gives it: its pages close, the browser stays."""

    def __init__(self, browser):
        self._browser = browser
        self._pages = []

    def new_page(self, **options):
        page = self._browser.new_page(**options)
        self._pages.append(page)
        return page

    def close(self) -> None:
        for page in self._pages:
            page.close()


def main(argv: list[str] | None = None) -> int:
    from browser import door

    parser = argparse.ArgumentParser(prog="test/browser/record.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("names", nargs="*", help=f"states to record; `{PRINT}` is the fixture print")
    parser.add_argument("--all", action="store_true", help="record every state and the print")
    parser.add_argument("--missing", action="store_true", help="record only what has no recording yet")
    options = parser.parse_args(argv)
    known = sorted(door.states())
    unknown = [name for name in options.names if name not in known and name != PRINT]
    if unknown:
        parser.error(f"no such state: {', '.join(unknown)} (test/browser/expectations.yaml)")
    current, now = door.RECORDINGS / CURRENT, inputs()
    same = current.is_file() and current.read_text(encoding="utf-8") == now
    lost = [name for name in known if not door.recording_path(name).is_file()]
    printing = not door.PRINTED_PDF.is_file() or not (same or options.missing)
    if options.names:
        names, printing = [name for name in options.names if name != PRINT], PRINT in options.names
    elif options.all:
        names, printing = known, True
    elif options.missing or same:
        names = lost
    else:
        names = known
    written = record(names, printing, check=not (options.names or options.all))
    for path in written:
        print(f"recorded {path}")
    if not written:
        print("every recording is current")
    if not options.names and not options.missing:
        current.write_text(now, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
