"""Native-browser tier: the fixture artifact's presentation runs in Chromium."""

import pytest

from artifacts import artifact_html
from browser import door
from conftest import FIXTURE, PIXEL

STATE = "fixture-scrolling-desktop"
"""The browser door's state the logic tests open: the fixture Document in the scrolling layout at
1200 by 1000, its intro and then its appendix opened."""


def scrolling_fixture() -> dict:
    """The fixture Document in the scrolling layout, the artifact of the browser door's state
    fixture-scrolling-desktop (test/browser/expectations.yaml): the fake browser cannot lay out its
    paged view on the door's defaults, whose measuring sheet no recording holds."""
    import json

    document = json.loads(FIXTURE.read_text(encoding="utf-8"))
    document["manifest"]["metadata"].setdefault("obsHtml", {})["layout"] = "scrolling"
    return document


@pytest.fixture
def artifact_page(fixture_artifact, reader_browser):
    artifact = fixture_artifact
    page = reader_browser.new_page(viewport={"width": 1200, "height": 1000})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: message.type == "error" and errors.append(message.text))
    page.goto(artifact.as_uri())
    page.wait_for_function("document.documentElement.dataset.artifactStatus === 'ready'")
    yield page
    assert errors == []


def _recorded(fake_page, door_artifact, chapter: str) -> list[str]:
    """Open the fixture artifact from its state in the fake browser through the step that opens
    ``chapter`` (STEPS); the page errors and console errors that arise, which a check holds empty."""
    errors = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    fake_page.on("console", lambda message: message.type == "error" and errors.append(message.text))
    door.open_recorded(fake_page, STATE, door_artifact(STATE), through=STEPS[chapter])
    return errors


# The step of the state that opens each chapter (test/browser/expectations.yaml).
STEPS = {"intro": 1, "appendix": 2}


@pytest.mark.dom
def test_figures_draw_their_plot_and_sankey(fake_page, door_artifact) -> None:
    errors = _recorded(fake_page, door_artifact, "appendix")
    fake_page.wait_for_selector("#appendix--figure-response.figure-plot-ready")
    assert fake_page.locator("#appendix--figure-response .scatterlayer .trace").count() == 2
    assert fake_page.locator("#appendix--figure-flow .sankey-node").count() == 3
    assert errors == []


@pytest.mark.dom
def test_base_tables_evaluate_document_records_and_marks_show_their_icon(fake_page, door_artifact) -> None:
    errors = _recorded(fake_page, door_artifact, "intro")
    rows = fake_page.locator('[data-data-table="intro-base-1"] tbody tr[data-row-key]')
    rows.first.wait_for()
    assert [row.get_attribute("data-row-key") for row in rows.all()] == ["note:beta", "note:alpha"]
    assert fake_page.locator(".semantic-mark-icon--risk .resource-icon").inner_text() == "!"
    assert errors == []


@pytest.mark.hot("fixture-scrolling-desktop")
@pytest.mark.browser
def test_the_print_book_holds_every_front_page_and_chapter(artifact_page) -> None:
    artifact_page.evaluate("window.print = () => {}; globalThis.obsPages.exportPDF()")
    text = artifact_page.locator(".print-book").inner_text()
    for expected in ("Fixture document", "Contents", "Abstract", "Intro", "Usage", "Appendix"):
        assert expected in text


@pytest.mark.hot("fixture-scrolling-desktop")
@pytest.mark.browser
def test_everything_on_the_title_page_is_centered(tmp_path, reader_browser) -> None:
    import json
    document = json.loads(FIXTURE.read_text(encoding="utf-8"))
    document["manifest"]["metadata"]["subtitle"] = "Bridge ![A](https://badges.test/a.png)"
    document["manifest"]["abstract"][0]["children"] = [{"type": "field", "attrs": {"name": "subtitle"}, "children": [
        {"type": "text", "attrs": {}, "children": [], "text": "Bridge "},
        {"type": "attachments", "attrs": {"asset": "a", "label": "A"}, "children": []}]}]
    document["assets"].append({"id": "a", "href": "https://badges.test/a.png", "mediaType": "image/png",
                               "data": PIXEL})
    document["manifest"]["metadata"]["confidentiality"] = "Internal"
    artifact = tmp_path / "artifact.html"
    artifact.write_text(artifact_html(document), encoding="utf-8")
    page = reader_browser.new_page(viewport={"width": 1200, "height": 1000})
    page.goto(artifact.as_uri())
    page.wait_for_function("document.documentElement.dataset.artifactStatus === 'ready'")
    offsets = page.evaluate("""() => {
        const heading = document.querySelector('[data-chapter-body] .document-heading');
        const sheet = heading.getBoundingClientRect();
        const middle = sheet.left + sheet.width / 2;
        const boxes = [];
        const walker = document.createTreeWalker(heading, NodeFilter.SHOW_TEXT);
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
            if (!node.textContent.trim()) continue;
            const range = document.createRange();
            range.selectNodeContents(node);
            const box = range.getBoundingClientRect();
            if (box.width) boxes.push([node.textContent.trim(), box.left + box.width / 2 - middle]);
        }
        heading.querySelectorAll('img').forEach(image => {
            const box = image.getBoundingClientRect();
            boxes.push(['img', box.left + box.width / 2 - middle]);
        });
        // The title sheet's running header repeats nothing the cover shows: it holds no text.
        boxes.push(['header: ' + heading.closest('.paper-sheet').querySelector('.paper-header').textContent.trim(), 0]);
        return boxes;
    }""")
    texts = [text for text, _offset in offsets]
    for expected in ("Example org", "Fixture document", "Specification", "Bridge", "img", "Ada, Lin"):
        assert any(expected in text for text in texts), (expected, texts)
    assert [text for text in texts if text.startswith("header:")] == ["header: "]
    off_center = [(text, round(offset)) for text, offset in offsets
                  if abs(offset) > 2 and text not in {"Bridge", "img"}]
    assert off_center == []
    # The subtitle's text and badges are centered together as one line.
    line = [offset for text, offset in offsets if text in {"Bridge", "img"}]
    assert abs(sum(line) / len(line)) < 40


def _boxes(fake_page, door_artifact, name: str, read: str) -> tuple[list, list[str]]:
    """``read`` after each step of the state ``name`` on the fake, with its recording, and the page's errors."""
    errors: list[str] = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    fake_page.on("console", lambda message: message.type == "error" and errors.append(message.text))
    taken: list = []
    door.open_state(fake_page, name, door_artifact(name), door.load_recording(name),
                    after_step=lambda index: taken.append(fake_page.evaluate(read)))
    return taken, errors


@pytest.mark.dom
@pytest.mark.parametrize("width, side", [(700, "right"), (700, "left"), (1100, "right"), (1100, "top")])
def test_a_resized_bar_follows_the_pointer(fake_page, door_artifact, width, side) -> None:
    """A narrow screen insets an overlaid bar beside the chapter arrows; dragging its edge still
    puts that edge under the pointer, as it does for a docked bar. The state fixture-bar-<width>-<side>
    opens the bar and drags its edge by 40 px; the boxes are Chromium's, before and after the drag."""
    box = f"""() => {{
        const box = (element) => {{ const r = element.getBoundingClientRect(); return {{x: r.x, y: r.y, width: r.width, height: r.height}}; }};
        return [box(document.querySelector('[data-dock-region="{side}"] [data-dock-resize]')),
                box(document.querySelector('[data-dock-region="{side}"]'))];
    }}"""
    taken, errors = _boxes(fake_page, door_artifact, f"fixture-bar-{width}-{side}", f"() => document.querySelector('[data-dock-region=\"{side}\"] [data-dock-resize]') ? ({box})() : null")
    start, edge = taken[1][0], taken[2][1]
    x, y = start["x"] + start["width"] / 2, start["y"] + start["height"] / 2
    shift = {"right": (-40, 0), "left": (40, 0), "top": (0, 40)}[side]
    inner = {"right": edge["x"], "left": edge["x"] + edge["width"], "top": edge["y"] + edge["height"]}[side]
    pointer = x + shift[0] if side != "top" else y + shift[1]
    assert abs(inner - pointer) <= 1, f"test/test_artifact_browser.py: the {side} bar's edge is at {inner}, the pointer at {pointer}"
    assert errors == []


@pytest.mark.dom
@pytest.mark.parametrize("paged", [False])
def test_review_gutters_stay_clear_of_the_previous_arrow(fake_page, door_artifact, paged) -> None:
    """Review mode's gutters (Accept, Reject, Reset) start beyond Previous's pointer area, so
    neither covers the other wherever an item scrolls. The boxes are Chromium's, at 1100 by 800, recorded in
    the state fixture-review-scrolling. The paged view's check is hot (below): on the fake, opening the
    Comments bar in the paged view gives no review mode."""
    taken, errors = _boxes(fake_page, door_artifact, f"fixture-review-{'paged' if paged else 'scrolling'}", """() => {
        const arrow = document.querySelector(".chapter-nav-zone--previous").getBoundingClientRect();
        return {arrow: {x: arrow.x, width: arrow.width}, review: Boolean(document.querySelector(".review-mode .review-gutter")),
                gutters: [...document.querySelectorAll(".review-gutter")].filter((gutter) => gutter.checkVisibility())
                    .map((gutter) => gutter.getBoundingClientRect().left)};
    }""")
    reviewing = taken[-1]
    arrow, gutters = reviewing["arrow"], reviewing["gutters"]
    assert reviewing["review"]
    assert gutters, "test/test_artifact_browser.py: the fixture shows no review gutter"
    reach = arrow["x"] + arrow["width"]
    assert min(gutters) >= reach - 0.5, (
        f"test/test_artifact_browser.py: a review gutter starts at {min(gutters)}px, inside "
        f"Previous's pointer area, which ends at {reach}px")
    assert errors == []


@pytest.mark.hot("fixture-scrolling-desktop")
@pytest.mark.browser
@pytest.mark.parametrize("paged", [True])
def test_review_gutters_stay_clear_of_the_previous_arrow_in_the_paged_view(artifact_page, paged) -> None:
    """Review mode's gutters (Accept, Reject, Reset) start beyond Previous's pointer area, so
    neither covers the other wherever an item scrolls."""
    artifact_page.set_viewport_size({"width": 1100, "height": 800})
    artifact_page.evaluate(f"obsPages.setPaged({str(paged).lower()}); obsArtifact.openBar('comments', 'right')")
    artifact_page.wait_for_selector(".review-mode .review-gutter")
    arrow = artifact_page.locator(".chapter-nav-zone--previous").bounding_box()
    gutters = artifact_page.eval_on_selector_all(
        ".review-gutter", "gutters => gutters.filter((gutter) => gutter.checkVisibility())"
        ".map((gutter) => gutter.getBoundingClientRect().left)")
    assert gutters, "test/test_artifact_browser.py: the fixture shows no review gutter"
    reach = arrow["x"] + arrow["width"]
    assert min(gutters) >= reach - 0.5, (
        f"test/test_artifact_browser.py: a review gutter starts at {min(gutters)}px, inside "
        f"Previous's pointer area, which ends at {reach}px")
