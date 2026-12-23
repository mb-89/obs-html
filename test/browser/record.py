"""The browser door's recorder: it refreshes the fake browser's fixtures, the recordings of the
states test/browser/expectations.yaml lists, in the one real Chromium (browser-door.md, Recording and
replay).

Reader: whoever adds or changes a state, or meets a stale recording.

    uv run python test/browser/record.py              # every stale state, and the print if stale
    uv run python test/browser/record.py --all        # every state and the print
    uv run python test/browser/record.py NAME ...     # these states (``print`` is the fixture print)

For each state the fake browser lists what the page asks at each step, then full Chromium opens the
state's artifact at the state's context (a phone's at test/conftest.py's PHONE_CONTEXT, a viewer
frame's in the scripts-only sandboxed srcdoc frame, test/preview.py), takes each step and runs every
expectation's probe after it; test/browser/door.py writes them into the artifact's book,
test/browser/recordings/<artifact>.txt (test/browser/book.py), whose first line names this generator. ``print`` prints the fixture Document by the PDF path into
test/browser/recordings/fixture-print.pdf, which the PDF inspection tools read. It is a generator, not
a test: no test records, and the browser door's one contract test (test/test_browser_contract.py)
holds the recordings to Chromium.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

TESTS = Path(__file__).resolve().parents[1]
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

PRINT = "print"


def _stale_states(names: list[str]) -> list[str]:
    """The states whose recording is missing or no longer fits its artifact or the pinned Chromium."""
    from browser import door

    playwright = door.pinned_playwright()
    stale = []
    with tempfile.TemporaryDirectory() as scratch:
        for name in names:
            folder = Path(scratch) / name
            folder.mkdir()
            if door.stale(name, door.build_artifact(name, folder), door.load_recording(name), playwright):
                stale.append(name)
    return stale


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


def record(names: list[str], printing: bool) -> list[str]:
    """Record the states ``names`` and, where ``printing``, the fixture print; the paths written."""
    from playwright.sync_api import sync_playwright

    import conftest
    from browser import door
    from browser.fake_page import FakeBrowser

    written: list[str] = []
    taken: list[dict] = []
    conftest.install_test_packages()  # It runs without pytest, whose session start installs them.
    fake = FakeBrowser()
    with tempfile.TemporaryDirectory() as scratch, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=conftest._full_chromium())
        try:
            for name in names:
                folder = Path(scratch) / name
                folder.mkdir()
                artifact = door.build_artifact(name, folder)
                open_chromium = chromium_opener(name, artifact, folder, browser, browser)

                fake_page = fake.new_page()
                try:
                    taken.append(door.record_state(name, artifact, fake_page, open_chromium))
                finally:
                    fake_page.close()
            written += [path.relative_to(door.ROOT).as_posix() for path in door.write_recordings(taken)]
            if printing:
                from obs_html import pdf

                folder = Path(scratch) / PRINT
                folder.mkdir()
                real = type("Chromium", (), {"launch": staticmethod(lambda executable_path=None: _Unclosed(browser))})
                original = pdf.sync_playwright
                pdf.sync_playwright = lambda: _Context(type("Playwright", (), {"chromium": real})())
                try:
                    printed = door.print_fixture(folder)
                finally:
                    pdf.sync_playwright = original
                door.PRINTED_PDF.parent.mkdir(exist_ok=True)
                shutil.copyfile(printed, door.PRINTED_PDF)
                written.append(door.PRINTED_PDF.relative_to(door.ROOT).as_posix())
        finally:
            browser.close()
            fake.close()
    return written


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
    options = parser.parse_args(argv)
    known = sorted(door.states())
    unknown = [name for name in options.names if name not in known and name != PRINT]
    if unknown:
        parser.error(f"no such state: {', '.join(unknown)} (test/browser/expectations.yaml)")
    if options.all:
        names, printing = known, True
    elif options.names:
        names, printing = [name for name in options.names if name != PRINT], PRINT in options.names
    else:
        names = _stale_states(known)
        printing = not door.PRINTED_PDF.is_file()
    for path in record(names, printing):
        print(f"recorded {path}")
    if not names and not printing:
        print("every recording is current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
