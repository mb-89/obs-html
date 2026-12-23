"""Appearance: the chosen appearance decides every colour the reader sees.

The design owner is spec/artifact-ui.md (Appearance). Each test opens the artifact on the fake
browser (test/browser/browser-door.md) from the browser door's state appearance-dark or
appearance-light, the host's `prefers-color-scheme` dark or light, whose recordings read the painted
colours these tests check, so the fake's cascade is held to Chromium's (test/test_browser_door.py);
nothing the artifact shows may take a colour from the host. The fake has no frames, so the artifact
is the top-level page, as it is in the viewer's frame.
"""
import re

import pytest

from artifacts import artifact_html
from browser import door
from browser.viewer import HOST_SCHEMES
from documents import chapter, document, heading, paragraph

# appearance -> the root's color-scheme
APPEARANCES = {"light": "light", "dark": "dark", "system": "light dark"}

# What the reader sees, and the background each is read against.
COLOURS = """() => {
    const style = (selector) => {
        const computed = getComputedStyle(document.querySelector(selector));
        return {background: computed.backgroundColor, color: computed.color, scheme: computed.colorScheme};
    };
    return {
        html: style("html"), body: style("body"),
        heading: style("[data-chapter-body] h1"), text: style("[data-chapter-body] p"),
        select: style("[data-theme-select]"),
    };
}"""


def appearance_document(appearance: str | None = None) -> dict:
    """The test page's Document; `appearance`, where given, is its manifest's obsHtml.appearance.
    Without one, it is the artifact of the browser door's appearance states
    (test/browser/expectations.yaml), whose recorded colours the fake's cascade is held to."""
    return document(
        "Appearance",
        chapter("one", "One", heading(1, "One"), paragraph("First chapter text.")),
        metadata={"obsHtml": {"appearance": appearance}} if appearance else None,
    )


def appearance_artifact(appearance: str | None = None) -> str:
    """The test page; `appearance`, where given, is its manifest's obsHtml.appearance."""
    return artifact_html(appearance_document(appearance))


def rgba(value: str) -> tuple[float, float, float, float]:
    """A computed colour as Chromium writes it, ``rgb()`` or ``rgba()``, or as the fake's cascade
    gives a ``light-dark()`` colour, ``#rrggbb`` or ``#rrggbbaa`` (browser-door.md, light-dark())."""
    hexed = re.fullmatch(r"#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})?", value, re.IGNORECASE)
    if hexed:
        red, green, blue, alpha = (int(each, 16) if each else None for each in hexed.groups())
        return float(red), float(green), float(blue), (alpha / 255 if alpha is not None else 1.0)
    match = re.fullmatch(r"rgba?\(([\d.]+), ([\d.]+), ([\d.]+)(?:, ([\d.]+))?\)", value)
    assert match, f"unparsed computed colour {value!r}"
    red, green, blue, alpha = match.groups()
    return float(red), float(green), float(blue), float(alpha if alpha is not None else 1)


def luminance(value: str) -> float:
    def channel(c: float) -> float:
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    red, green, blue, _alpha = rgba(value)
    return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def contrast(foreground: str, background: str) -> float:
    lighter, darker = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def choose(frame, appearance: str) -> None:
    frame.evaluate("""(value) => {
        const select = document.querySelector("[data-theme-select]");
        select.value = value;
        select.dispatchEvent(new Event("change"));
    }""", appearance)


def open_chapter(fake_page, door_artifact, tmp_path, errors, host_scheme, appearance: str | None = None):
    """The test page on the fake browser at its first chapter, from the state appearance-<host_scheme>;
    with ``appearance``, the page whose manifest declares it, at its own address with the same
    recording. ``errors`` collects page errors and console errors, as the viewer fixture's do."""
    name = f"appearance-{host_scheme}"
    url = None
    if appearance:
        variant = tmp_path / f"appearance-{appearance}.html"
        variant.write_text(appearance_artifact(appearance), encoding="utf-8")
        url = variant.as_uri()
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    fake_page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    door.open_recorded(fake_page, name, door_artifact(name), url=url)
    fake_page.locator("[data-chapter-body] p").wait_for()
    return fake_page


def selected(frame) -> str:
    """The value the Settings bar's Appearance select shows."""
    return frame.evaluate('() => document.querySelector("[data-theme-select]").value')


def assert_white_page(colours: dict) -> None:
    for element in ("html", "body"):
        assert rgba(colours[element]["background"]) == (255, 255, 255, 1), f"{element} {colours[element]}"
        assert rgba(colours[element]["color"])[:3] == (0, 0, 0), f"{element} text {colours[element]}"


def assert_near_black_page(colours: dict) -> None:
    for element in ("html", "body"):
        page = rgba(colours[element]["background"])
        assert page[3] == 1, f"{element} {colours[element]}"
        assert all(abs(channel - 0x1f) <= 8 for channel in page[:3]), f"{element} {colours[element]}"
        assert luminance(colours[element]["color"]) > 0.5, f"{element} text {colours[element]}"


@pytest.mark.dom
def test_opening_follows_a_dark_system_scheme(fake_page, door_artifact, tmp_path) -> None:
    """A page that declares no obsHtml.appearance opens in System: near-black in a dark scheme."""
    errors: list[str] = []
    frame = open_chapter(fake_page, door_artifact, tmp_path, errors, "dark")
    colours = frame.evaluate(COLOURS)

    assert_near_black_page(colours)
    assert colours["html"]["scheme"] == "light dark"
    assert selected(frame) == "system"
    assert errors == []


@pytest.mark.dom
def test_opening_follows_a_light_system_scheme(fake_page, door_artifact, tmp_path) -> None:
    """The same page in a light scheme is white with black text."""
    errors: list[str] = []
    frame = open_chapter(fake_page, door_artifact, tmp_path, errors, "light")
    colours = frame.evaluate(COLOURS)

    assert_white_page(colours)
    assert colours["html"]["scheme"] == "light dark"
    assert selected(frame) == "system"
    assert errors == []


@pytest.mark.dom
def test_a_declared_light_appearance_opens_light_in_a_dark_host(fake_page, door_artifact, tmp_path) -> None:
    errors: list[str] = []
    frame = open_chapter(fake_page, door_artifact, tmp_path, errors, "dark", "light")
    colours = frame.evaluate(COLOURS)

    assert_white_page(colours)
    assert colours["html"]["scheme"] == "light"
    assert selected(frame) == "light"
    assert errors == []


@pytest.mark.dom
def test_a_declared_dark_appearance_opens_dark_in_a_light_host(fake_page, door_artifact, tmp_path) -> None:
    errors: list[str] = []
    frame = open_chapter(fake_page, door_artifact, tmp_path, errors, "light", "dark")
    colours = frame.evaluate(COLOURS)

    assert_near_black_page(colours)
    assert colours["html"]["scheme"] == "dark"
    assert selected(frame) == "dark"
    choose(frame, "light")
    assert_white_page(frame.evaluate(COLOURS))
    assert errors == []


@pytest.mark.dom
@pytest.mark.parametrize("host_scheme", HOST_SCHEMES)
def test_printing_is_light_in_every_appearance_and_scheme(fake_page, door_artifact, tmp_path, host_scheme) -> None:
    """artifact-ui.md: printing always uses light colours, whatever the appearance and the system scheme."""
    errors: list[str] = []
    frame = open_chapter(fake_page, door_artifact, tmp_path, errors, host_scheme)
    frame.emulate_media(media="print")
    for appearance in APPEARANCES:
        choose(frame, appearance)
        colours = frame.evaluate("""() => Object.fromEntries(["html", "body"].map((selector) => {
            const computed = getComputedStyle(document.querySelector(selector));
            return [selector, {background: computed.backgroundColor, color: computed.color}];
        }))""")
        for element in ("html", "body"):
            assert rgba(colours[element]["background"]) == (255, 255, 255, 1), f"{appearance}: {element} {colours[element]}"
            assert rgba(colours[element]["color"])[:3] == (0, 0, 0), f"{appearance}: {element} {colours[element]}"
    assert errors == []


@pytest.mark.dom
@pytest.mark.parametrize("host_scheme", HOST_SCHEMES)
def test_each_appearance_paints_its_own_opaque_readable_colours(fake_page, door_artifact, tmp_path, host_scheme) -> None:
    errors: list[str] = []
    frame = open_chapter(fake_page, door_artifact, tmp_path, errors, host_scheme)
    seen = {}
    for appearance in APPEARANCES:
        choose(frame, appearance)
        colours = frame.evaluate(COLOURS)
        seen[appearance] = colours
        assert colours["html"]["scheme"] == APPEARANCES[appearance]
        for element in ("html", "body"):
            assert rgba(colours[element]["background"])[3] == 1, f"{appearance}: {element} {colours[element]}"
        for element in ("body", "heading", "text"):
            ratio = contrast(colours[element]["color"], colours["body"]["background"])
            assert ratio >= 4.5, f"{appearance}: {element} contrast {ratio:.2f} {colours[element]}"

    assert seen["light"]["body"]["background"] != seen["dark"]["body"]["background"]
    for colour in ("background", "color"):
        assert seen["system"]["body"][colour] == seen[host_scheme]["body"][colour], "System follows the host"
    assert errors == []


@pytest.mark.dom
def test_switching_appearance_recolours_at_once_with_native_controls(fake_page, door_artifact, tmp_path) -> None:
    errors: list[str] = []
    frame = open_chapter(fake_page, door_artifact, tmp_path, errors, "light")
    choose(frame, "light")
    light = frame.evaluate(COLOURS)

    choose(frame, "dark")
    dark = frame.evaluate(COLOURS)

    assert dark["body"]["background"] != light["body"]["background"]
    assert dark["text"]["color"] != light["text"]["color"]
    assert (light["select"]["scheme"], dark["select"]["scheme"]) == ("light", "dark")
    assert errors == []


@pytest.mark.dom
def test_dark_is_a_near_black_page_with_white_headings_and_light_grey_text(fake_page, door_artifact, tmp_path) -> None:
    """Dark is the look the owner chose; Light keeps the white page with black text."""
    errors: list[str] = []
    frame = open_chapter(fake_page, door_artifact, tmp_path, errors, "light")
    choose(frame, "light")
    light = frame.evaluate(COLOURS)
    choose(frame, "dark")
    dark = frame.evaluate(COLOURS)

    page = rgba(dark["html"]["background"])
    assert all(abs(channel - 0x1f) <= 8 for channel in page[:3]), f"dark page {dark['html']}"
    assert rgba(dark["heading"]["color"])[:3] == (255, 255, 255), f"dark heading {dark['heading']}"
    assert 0.5 < luminance(dark["text"]["color"]) < 0.9, f"dark text is light grey {dark['text']}"
    assert rgba(light["html"]["background"])[:3] == (255, 255, 255), f"light page {light['html']}"
    assert rgba(light["text"]["color"])[:3] == (0, 0, 0), f"light text {light['text']}"
    assert errors == []
