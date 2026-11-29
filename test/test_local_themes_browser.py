"""Local themes in the browser: a page opens in its start theme, in each appearance, prints light,
and a guided card's window shows the page's theme.

The design owner is spec/artifact-ui.md (Styling). The pages carry the made-up fixture theme
(test/fixtures/local-themes) or a copy of it whose local.json names it.

The tests run on the fake browser (test/browser/browser-door.md), each page from the recording of
its state (test/browser/expectations.yaml): local-theme-light, local-theme-dark and local-theme-print
start in the fixture's theme, local-theme-default-light and local-theme-default-dark in Default, and
local-theme-guided-card is the guided card's page. The fake has no frames, so the artifact is the
top-level page, as it is in the viewer's frame.
"""
import re
import shutil
from pathlib import Path

import pytest

from artifacts import artifact_html
from browser import door
from browser.fake_page import expect
from documents import chapter, document, heading, paragraph
from test_appearance_browser import choose, rgba
from test_features import with_context_note
from test_local_themes import COLOURS, LOCAL_THEMES, VARIABLE
from obs_html.style_choice import local_style_choice


DEFAULT = {"canvas": {"light": "#ffffff", "dark": "#1f1f1f"}, "surface": {"light": "#ffffff", "dark": "#202020"},
           "text": {"light": "#000000", "dark": "#dddddd"}}
THEME = {name: COLOURS[name]["value"] for name in ("canvas", "surface", "text")}
PAINTED = """(selector) => {
    const computed = getComputedStyle(document.querySelector(selector));
    return {background: computed.backgroundColor, color: computed.color};
}"""


def rgb(hex_colour: str) -> tuple[float, float, float, float]:
    return tuple(float(int(hex_colour[index:index + 2], 16)) for index in (1, 3, 5)) + (1.0,)


def starting_in(tmp_path, start: str):
    """The fixture's choice, from a copy of its folder whose local.json names ``start``."""
    folder = tmp_path / "obs-html"
    shutil.copytree(LOCAL_THEMES, folder)
    (folder / "local.json").write_text(f'{{"startTheme": "{start}"}}', encoding="utf-8")
    return local_style_choice({VARIABLE: str(folder)})


def contrast_page() -> str:
    """The artifact of the browser door's local-theme states (test/browser/expectations.yaml): the
    test page starting in the fixture's theme, from a copy of its folder in the current folder."""
    return artifact_html(document("Themes", chapter("one", "One", heading(1, "One"), paragraph("Text."))),
                         style_choice=starting_in(Path.cwd(), "contrast"))


def default_page() -> str:
    """The artifact of the browser door's local-theme-default states: the test page starting in
    Default, from a copy of the fixture's folder in the current folder."""
    return artifact_html(document("Themes", chapter("one", "One", heading(1, "One"), paragraph("Text."))),
                         style_choice=starting_in(Path.cwd(), "default"))


def guided_card_contrast_page() -> str:
    """The artifact of the browser door's state local-theme-guided-card: the guided card's page
    starting in the fixture's theme, from a copy of its folder in the current folder."""
    return artifact_html(with_context_note(), style_choice=starting_in(Path.cwd(), "contrast"))


# The states each start theme's page opens in, light and dark.
STARTS = {"contrast": ("local-theme-light", "local-theme-dark"),
          "default": ("local-theme-default-light", "local-theme-default-dark")}


def colour(value: str) -> tuple[float, float, float, float]:
    """A computed colour as red, green, blue and alpha: Chromium writes rgb(), the fake hex."""
    if re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return rgb(value)
    return rgba(value)


def opened(fake_page, door_artifact, state: str, errors: list[str]):
    """The state's page in the fake browser, opened from its recording, as the top-level page;
    ``errors`` collects page errors and console errors, as the viewer fixture's do."""
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    fake_page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    door.open_recorded(fake_page, state, door_artifact(state))
    expect(fake_page.locator("html")).to_have_attribute("data-artifact-status", "ready")
    return fake_page


@pytest.mark.dom
@pytest.mark.parametrize("start, colours", [("contrast", THEME), ("default", DEFAULT)])
def test_a_page_opens_in_its_start_theme_in_each_appearance(door_artifact, fake_page, start, colours) -> None:
    errors: list[str] = []
    for appearance, state in zip(("light", "dark"), STARTS[start]):
        frame = opened(fake_page, door_artifact, state, errors)
        assert frame.evaluate("() => document.documentElement.dataset.style") == start
        choose(frame, appearance)
        painted = frame.evaluate(PAINTED, "html")
        assert colour(painted["background"]) == rgb(colours["canvas"][appearance]), f"{appearance}: {painted}"
        assert colour(painted["color"]) == rgb(colours["text"][appearance]), f"{appearance}: {painted}"
    assert errors == []


@pytest.mark.dom
def test_a_themed_page_prints_light(door_artifact, fake_page) -> None:
    errors: list[str] = []
    frame = opened(fake_page, door_artifact, "local-theme-print", errors)
    choose(frame, "dark")
    frame.emulate_media(media="print")
    painted = frame.evaluate(PAINTED, "body")
    assert colour(painted["background"]) == rgb(THEME["surface"]["light"]), painted
    assert colour(painted["color"]) == rgb(THEME["text"]["light"]), painted
    assert errors == []


# The window the guided card opened, kept for the test: window.open as the page has it.
KEEP_WINDOW = """() => {
    const open = window.open;
    window.open = (...args) => (globalThis.openedWindow = open.apply(window, args));
}"""
WINDOW_PAINTED = """() => {
    const child = globalThis.openedWindow;
    const computed = child.getComputedStyle(child.document.documentElement);
    return {style: child.document.documentElement.dataset.style, background: computed.backgroundColor};
}"""


@pytest.mark.dom
def test_a_guided_card_window_opens_in_the_page_theme(door_artifact, fake_page) -> None:
    errors: list[str] = []
    page = opened(fake_page, door_artifact, "local-theme-guided-card", errors)
    page.evaluate("() => { obsPages.setPaged(false); obsArtifact.activateChapter('one'); }")
    choose(page, "light")
    page.evaluate(KEEP_WINDOW)
    page.locator("[data-chapter-body] a[href='#aside']").click()
    page.wait_for_function("() => globalThis.openedWindow?.document.querySelector('.guided-card-window')")
    painted = page.evaluate(WINDOW_PAINTED)
    assert painted["style"] == "contrast"
    assert colour(painted["background"]) == rgb(THEME["canvas"]["light"]), painted
    page.evaluate("() => globalThis.openedWindow.close()")
    assert errors == []


TYPESET = """() => {
    const computed = getComputedStyle(document.querySelector("[data-chapter-body] p"));
    return {family: computed.fontFamily, size: parseFloat(computed.fontSize), height: parseFloat(computed.lineHeight)};
}"""


@pytest.mark.dom
@pytest.mark.parametrize("start", ["contrast", "default"])
def test_theme_rules_apply_in_each_appearance(door_artifact, fake_page, start) -> None:
    errors: list[str] = []
    for appearance, state in zip(("light", "dark"), STARTS[start]):
        frame = opened(fake_page, door_artifact, state, errors)
        frame.locator("[data-chapter-body] p").wait_for()
        choose(frame, appearance)
        typeset = frame.evaluate(TYPESET)
        if start == "contrast":
            assert typeset["family"].startswith('"Trebuchet MS"'), f"{appearance}: {typeset}"
            assert typeset["height"] == pytest.approx(2 * typeset["size"], abs=0.01), f"{appearance}: {typeset}"
        else:
            assert typeset["family"].startswith("Georgia"), f"{appearance}: {typeset}"
    assert errors == []
