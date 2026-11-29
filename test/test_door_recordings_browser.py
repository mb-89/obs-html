"""The browser door's hot tests that record each state in the one Chromium: top-level and viewer-frame.

Reader: whoever records the browser door's states (test/browser/browser-door.md, Recording and
replay) or adds a state to test/browser/expectations.yaml.

`uv run pytest -m hot --record` runs it: for each state whose frame is the top-level page, the fake
browser lists what the page asks at each step, then full Chromium opens the state's artifact at the
state's context, a phone's on full Chromium's phone pages (test/conftest.py, PHONE_CONTEXT), takes
each step and runs every expectation's probe after it, and test/browser/door.py writes
test/browser/recordings/<state>.yaml. Without --record it skips and starts no browser.
For each state whose frame is the viewer's, it opens the state's artifact as the srcdoc of a
scripts-only sandboxed frame at the state's size (test/preview.py) and records it with what the
frame refuses (browser/browser-door.md, Recording and replay).
"""
import pytest

from browser import door
from conftest import PHONE_CONTEXT
from preview import open_preview

TOP_LEVEL = sorted(name for name, state in door.states().items() if state["context"]["frame"] == "top")
VIEWER_FRAME = sorted(name for name, state in door.states().items() if state["context"]["frame"] == "viewer")


@pytest.mark.hot
@pytest.mark.browser
@pytest.mark.parametrize("name", TOP_LEVEL)
def test_a_top_level_state_is_recorded_in_the_one_chromium(name: str, recording, door_artifact, fake_page,
                                                           full_chromium_browser, request) -> None:
    state = door.states()[name]
    context = state["context"]
    artifact = door_artifact(name)
    phone = context["touch"]
    if phone:
        assert (context["scale"], context["touch"]) == (PHONE_CONTEXT["device_scale_factor"], PHONE_CONTEXT["has_touch"]), (
            f"{name}: a phone's state has the scale and touch of test/conftest.py's PHONE_CONTEXT, which the "
            "one Chromium's phone pages have")
    browser = request.getfixturevalue("full_phone_browser") if phone else full_chromium_browser

    def open_chromium():
        width, height = context["viewport"]
        page = browser.new_page(viewport={"width": width, "height": height}, color_scheme=context["scheme"])
        page.emulate_media(media=context["media"], reduced_motion=context["motion"])
        page.goto(artifact.as_uri())
        return page, page

    recorded = door.record_state(name, artifact, fake_page, open_chromium)
    assert [answer["step"] for answer in recorded["answers"]] == list(range(len(state["steps"])))
    assert recorded["answers"][0]["box"], f"{name}: the page asked no box, so nothing was measured"


@pytest.mark.hot
@pytest.mark.browser
@pytest.mark.parametrize("name", VIEWER_FRAME)
def test_a_viewer_frame_state_and_its_refusals_are_recorded_in_the_one_chromium(
        name: str, tmp_path, recording, door_artifact, fake_page, full_chromium_browser) -> None:
    """A viewer-frame state: its artifact in the scripts-only sandboxed srcdoc frame at the state's
    size, recorded in the one Chromium with what the frame refuses."""
    artifact = door_artifact(name)
    width, height = door.states()[name]["context"]["viewport"]
    errors: list[str] = []
    recorded = door.record_state(name, artifact, fake_page, lambda: open_preview(
        tmp_path, full_chromium_browser, errors, artifact.read_text(encoding="utf-8"), "null-origin",
        width=width, height=height))
    refusals = recorded["answers"][0]["viewer-frame"]
    assert refusals["window.localStorage"] == {"throws": "SecurityError"}
    assert refusals["window.open()"] == {"returns": None}
