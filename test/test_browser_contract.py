"""The browser door's contract test: the one test that starts a real browser (browser-door.md, The
browser door's contract).

Reader: whoever changes the fake browser, a state of test/browser/expectations.yaml, or the PDF path.

Every other test meets the fake browser, which answers from the recordings test/browser/record.py
writes. This test holds those answers to the one Chromium the Playwright that uv.lock pins installs:
each state opened there, at its context, gives after each step every expectation's answer its
recording holds, over the keys the recording lists; and the fixture Document printed by the PDF path
on the fake browser (test/browser/fake_pdf.py) has Chromium's page size, named destinations and link
addresses. A difference names the state, the step, the key and both answers; the remedy is to record
again (`uv run python test/browser/record.py`) or to fix the fake. It runs in the hot run (`uv run
pytest -m hot`, browser-door.md, When hot tests run), never on a landing without a stale recording.
"""
from pathlib import Path

import pytest
from pypdf import PdfReader

from browser import door
from browser.record import PRINT, chromium_opener
from conftest import FakeChromium


def _answers(name: str, artifact: Path, folder: Path, browser, phone_browser) -> list[str]:
    """Each answer of Chromium for the state that differs from its recording."""
    recording = door.load_recording(name)
    assert recording is not None, f"{name}: no recording; run `{door.REMEDY} {name}`"
    page, target = chromium_opener(name, artifact, folder, browser, phone_browser)()
    state = door.states()[name]
    computed = {}
    for index, step in enumerate(state["steps"]):
        computed[index] = door.take_step(target, state, index, step, recording["answers"][index]["asked"])
    found = []
    for answer in recording["answers"]:
        for within in ("box-sequence", "scrolled"):
            found += door._differences(name, answer["step"], within, answer.get(within), computed[answer["step"]].get(within))
        for expectation in door.asked_in(state, None, answer["step"]):
            found += door._differences(name, answer["step"], expectation["name"],
                                       answer.get(expectation["name"]), computed[answer["step"]].get(expectation["name"]))
    return [line.replace("the fake answers", "the recording holds").replace("Chromium answered", "Chromium answers")
            for line in found]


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
        differences = _answers(name, door_artifact(name), tmp_path, request.getfixturevalue("full_chromium_browser"),
                               request.getfixturevalue("full_phone_browser"))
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
