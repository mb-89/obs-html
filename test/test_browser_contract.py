"""The browser door's contract test: the one test that starts a real browser (browser-door.md, The
browser door's contract).

Reader: whoever changes the fake browser, a state of test/browser/expectations.yaml, or the PDF path.

Every other test meets the fake browser, which answers from the recordings test/browser/record.py
writes. This test holds those answers to the one Chromium the Playwright that uv.lock pins installs:
each state opened there, at its context, gives after each step every expectation's answer its
recording holds, over the keys the recording lists; and the fixture Document printed by the PDF path
on the fake browser (test/browser/fake_pdf.py) has Chromium's page size, named destinations and link
addresses. A difference names the state, the step, the key and both answers; the remedy is to record
again (`uv run python test/browser/record.py`) or to fix the fake. A few pixels are no difference
(test/browser/answers_changed.py, TOLERANCE). It runs in the hot run (`uv run
pytest -m hot`, browser-door.md, When hot tests run), never on a landing without a stale recording.
"""
from pathlib import Path

import pytest
from pypdf import PdfReader

from browser import door
from browser.answers_changed import same
from browser.record import PRINT, chromium_opener
from conftest import FakeChromium


def _differences(name: str, step: int, expectation: str, held, given) -> list[str]:
    """door._differences without the answers that differ by at most answers_changed.TOLERANCE pixels."""
    if isinstance(held, dict) and isinstance(given, dict):
        apart = {key for key in held.keys() | given.keys() if not same(held.get(key), given.get(key))}
        held = {key: held[key] for key in apart & held.keys()}
        given = {key: given[key] for key in apart & given.keys()}
    elif same(held, given):
        return []
    return door._differences(name, step, expectation, held, given)


def _answers(name: str, artifact: Path, folder: Path, browser, phone_browser) -> list[str]:
    """Each answer of Chromium for the state that differs from its recording."""
    recording = door.load_recording(name)
    assert recording is not None, f"{name}: no recording; run `{door.REMEDY} {name}`"
    page, target = chromium_opener(name, artifact, folder, browser, phone_browser)()
    state = door.states()[name]
    computed, shared = {}, []
    for index, step in enumerate(state["steps"]):
        computed[index] = door.take_step(target, state, index, step, recording["answers"][index]["asked"])
        shared += [names for names in door.shared_sheets(target) if names not in shared]
    found = []
    if door.replayed(name) and shared != recording.get("sharedSheets", []):
        found.append(f"state {name}, sharedSheets: the recording holds {recording.get('sharedSheets', [])}, "
                     f"Chromium answers {shared}")
    for answer in recording["answers"]:
        for within in ("box-sequence", "scrolled", "probe"):
            found += _differences(name, answer["step"], within, answer.get(within), computed[answer["step"]].get(within))
        for expectation in door.asked_in(state, None, answer["step"]):
            found += _differences(name, answer["step"], expectation["name"],
                                       answer.get(expectation["name"]), computed[answer["step"]].get(expectation["name"]))
    if not state.get("replay", True) and recording.get("pageErrors", []) != getattr(page, "door_errors", []):
        found.append(f"state {name}, page errors: the fake answers {recording.get('pageErrors', [])}, "
                     f"Chromium answered {getattr(page, 'door_errors', [])}")
    return [line.replace("the fake answers", "the recording holds").replace("Chromium answered", "Chromium answers")
            for line in found]


class FreshContexts:
    """The one Chromium as the recorder opens it (test/browser/record.py): each page in a context of
    its own, so a case meets no state an earlier case left in the page, and recording and check open
    a state alike."""

    def __init__(self, browser) -> None:
        self._browser = browser
        self._contexts = []

    def new_page(self, viewport: dict | None = None, color_scheme: str | None = None, **context):
        made = self._browser.new_context(viewport=viewport, color_scheme=color_scheme, **context)
        self._contexts.append(made)
        return made.new_page()

    def close(self) -> None:
        for context in self._contexts:
            context.close()


@pytest.fixture
def fresh_contexts(full_page_pool):
    """Pages of the one Chromium, each in a fresh context (FreshContexts)."""
    full_page_pool.release(full_page_pool.lease(None))  # The pool's browser is up.
    contexts = FreshContexts(full_page_pool._browser)
    yield contexts
    contexts.close()


def _printed(pdf: Path) -> dict:
    """What the contract holds of a print: its page size, its named destinations and its link addresses."""
    reader = PdfReader(pdf)
    named, uris = [], []
    for page in reader.pages:
        for entry in page.get("/Annots") or []:
            link = entry.get_object()
            if link.get("/Subtype") == "/Link":
                named.append(str(link["/Dest"])) if "/Dest" in link else uris.append(str(link["/A"]["/URI"]))
    box = reader.pages[0].mediabox
    return {"size": (round(float(box.width)), round(float(box.height))), "named": sorted(named),
            "uris": sorted(uris), "dests": sorted(reader.trailer["/Root"]["/Dests"])}


CASES = [*sorted(door.states()), PRINT]


@pytest.mark.hot("fixture-print")
@pytest.mark.browser
@pytest.mark.parametrize("name", CASES)
def test_the_fake_browser_answers_as_the_one_chromium_does(name: str, tmp_path, door_artifact, request,
                                                           monkeypatch) -> None:
    """One case per state and the fixture print, in the one Chromium."""
    if name != PRINT:
        browser = request.getfixturevalue("fresh_contexts")
        differences = _answers(name, door_artifact(name), tmp_path, browser, browser)
    else:
        request.getfixturevalue("chromium_pdf_browser")
        real = _printed(door.print_fixture(tmp_path / "chromium"))
        from obs_html import pdf

        monkeypatch.setattr(pdf, "sync_playwright", lambda: _Playwright())
        fake = _printed(door.print_fixture(tmp_path / "fake"))
        differences = [f"fixture print, {key}: the fake prints {fake[key]}, Chromium prints {real[key]}"
                       for key in real if fake[key] != real[key]]
    assert differences == [], "\n".join(differences) + f"\nRemedy: `{door.REMEDY} {name}`, or fix the fake browser."


class _Playwright:
    chromium = FakeChromium()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False
