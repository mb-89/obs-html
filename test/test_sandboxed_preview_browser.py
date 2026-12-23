"""Claude's preview: an artifact as the srcdoc of a frame sandboxed to scripts only, and what that
frame refuses: its canaries, its notices, printing, dialogs and the reader's keys there.

Reader: whoever changes the capability canaries, the notices, or a reader tool a sandbox limits.

Every test runs on the fake browser: the scripts-only frame is the recorded viewer frame
preview-viewer-frame (test/browser/viewer.py, ``open_fake_viewer``), whose refusals the one Chromium
recorded (test/browser/record.py); the same-origin preview frame, granted the flags a
preview host grants, refuses none of them, so it opens as the page itself. Whether Home and the
chapter chooser are covered where they are shown is Chromium's hit test, recorded at each chapter.
"""
import os
import re
from pathlib import Path

import pytest

from artifacts import artifact_html
from browser import door
from browser.fake_page import FakeBrowserError, expect
from browser.viewer import open_fake_viewer
from canaries import canaries, undecided_where_flags_hidden
from documents import paragraph
from preview import READY, SANDBOXES, preview_document

# The recorded viewer frame the scripts-only preview frame replays: 1100 by 700, as open_preview's.
STATE = "preview-viewer-frame"


def keep_screenshot(page, name: str) -> None:
    """Save a screenshot to $OBS_HTML_SCREENSHOTS, when set, for a field report to show; the fake
    paints nothing, so it keeps none."""
    if os.environ.get("OBS_HTML_SCREENSHOTS") and hasattr(page, "screenshot"):
        page.screenshot(path=str(Path(os.environ["OBS_HTML_SCREENSHOTS"]) / f"{name}.png"))


def preview_artifact() -> str:
    return artifact_html(preview_document())


def open_page(fake_page, path: Path, errors: list[str]):
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    fake_page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    fake_page.goto(path.as_uri())
    return fake_page


def open_sandboxed(tmp_path: Path, fake_page, errors: list[str], artifact: str | None = None):
    """Claude's preview: the HTML as srcdoc of a frame sandboxed to scripts only, the recorded viewer frame."""
    return open_fake_viewer(fake_page, tmp_path, errors, artifact or preview_artifact())


def open_kind(tmp_path: Path, fake_page, errors: list[str], frame_kind: str, artifact: str | None = None):
    """The preview frame ``frame_kind``: the recorded scripts-only frame, or the same-origin frame,
    which refuses nothing the fake replays and so is the page itself."""
    if frame_kind == "null-origin":
        return open_sandboxed(tmp_path, fake_page, errors, artifact)
    path = tmp_path / f"preview-{frame_kind}.html"
    path.write_text(artifact or preview_artifact(), encoding="utf-8")
    page = open_page(fake_page, path, errors)
    expect(page.locator("html")).to_have_attribute("data-artifact-status", "ready")
    return page, page


@pytest.mark.dom
def test_artifact_runs_as_srcdoc_of_a_scripts_only_sandbox(tmp_path: Path, fake_page) -> None:
    """Claude's preview shows HTML as srcdoc of a sandboxed frame that cannot change its URL."""
    errors: list[str] = []
    _page, frame = open_sandboxed(tmp_path, fake_page, errors)
    chapter_element = frame.locator("[data-active-chapter]")
    expect(chapter_element).to_have_attribute("data-chapter", "home")

    # One chapter at a time; paged, these two short chapters share a page.
    frame.locator("html").evaluate("() => globalThis.obsPages.setPaged(false)")
    frame.locator('[data-step="1"]').first.click()
    expect(chapter_element).to_have_attribute("data-chapter", "one")
    expect(frame.locator("[data-chapter-body]")).to_contain_text("First chapter text.")
    frame.locator('[data-step="1"]').first.click()
    expect(chapter_element).to_have_attribute("data-chapter", "two")
    frame.locator('[data-step="-1"]').first.click()
    expect(chapter_element).to_have_attribute("data-chapter", "one")
    assert errors == []



@pytest.fixture
def shared_sandboxed(tmp_path, fake_page):
    """The preview artifact opened in the scripts-only sandbox, and the errors it raises, for the
    module's checks that only read what its canaries found."""
    errors: list[str] = []
    _page, frame = open_sandboxed(tmp_path, fake_page, errors)
    return frame, errors


@pytest.mark.dom
def test_canaries_find_what_a_scripts_only_sandbox_limits(shared_sandboxed) -> None:
    frame, errors = shared_sandboxed
    # The frame hides its sandbox flags and obs-html serve did not serve it, so the canaries that read
    # either cannot decide (test/canaries.py); a scripts-only sandbox refuses every other one.
    undecided = undecided_where_flags_hidden(preview_artifact())
    limits = frame.locator("html").evaluate("() => globalThis.obsCapabilities.limits")
    assert [entry["key"] for entry in limits] == [
        key for key in canaries(preview_artifact()) if key not in undecided]
    assert all(entry["refused"] and entry["reason"] and entry["remedy"] for entry in limits)
    results = frame.locator("html").evaluate("() => globalThis.obsCapabilities.results")
    assert [entry["key"] for entry in results if not entry["decided"]] == undecided
    assert errors == []


@pytest.mark.dom
def test_a_sandboxed_frame_lists_its_limits_as_warning_notices(tmp_path: Path, fake_page) -> None:
    errors: list[str] = []
    page, frame = open_sandboxed(tmp_path, fake_page, errors)
    keys = frame.locator("html").evaluate("() => globalThis.obsCapabilities.limits.map(({key}) => key)")
    icon = frame.locator('[data-header-notices] [data-notice-icon="warning"]')
    expect(icon.locator("[data-notice-count]")).to_have_text(str(len(keys)))
    expect(frame.locator("[data-header-notices] [data-notice-icon]").filter(visible=True)).to_have_count(1)
    warnings = frame.locator('[data-notice-list="warning"]')
    entries = warnings.locator('[data-notice^="capability-"]')
    expect(entries).to_have_count(len(keys))
    expect(warnings).to_be_hidden()
    keep_screenshot(page, "limited-functionality-collapsed")
    icon.click()
    storage = warnings.locator('[data-notice="capability-storage"]')
    expect(storage.locator("[data-notice-title]")).to_have_text("Limited functionality: Saved settings")
    storage.locator("[data-notice-title]").click()
    details = storage.locator("[data-notice-details]")
    expect(details).to_be_visible()
    expect(details).to_contain_text("Saved settings")
    expect(details).to_contain_text("browser storage")
    expect(details).to_contain_text("Open the HTML file directly in a browser to keep reader settings.")
    expect(warnings.locator('[data-notice="capability-printing"]')).to_have_count(0)
    expect(warnings.locator('[data-notice="capability-dialogs"]')).to_have_count(0)
    keep_screenshot(page, "limited-functionality-expanded")
    frame.locator("html").evaluate("() => globalThis.obsFilter.setExpression('file.name == \\'One\\'')")
    information = frame.locator('[data-notice-icon="information"]')
    expect(information).to_be_visible()
    information.click()
    frame.locator('[data-notice="applied-filter"] [data-notice-title]').click()
    frame.locator('[data-notice="applied-filter"] [data-filter-clear]').click()
    expect(information).to_be_hidden()
    expect(icon).to_be_visible()
    page.emulate_media(media="print")
    expect(icon).to_be_hidden()
    assert errors == []


@pytest.mark.dom
def test_the_same_artifact_opened_normally_shows_no_notice(tmp_path: Path, fake_page) -> None:
    path = tmp_path / "artifact.html"
    path.write_text(preview_artifact(), encoding="utf-8")
    errors: list[str] = []
    page = open_page(fake_page, path, errors)
    expect(page.locator("html")).to_have_attribute("data-artifact-status", "ready")
    assert page.evaluate("globalThis.obsCapabilities.limits.length") == 0
    expect(page.locator('[data-notice^="capability-"]')).to_have_count(0)
    assert errors == []

@pytest.mark.dom
def test_print_to_pdf_in_a_sandboxed_frame_ends_in_an_inline_message(tmp_path: Path, fake_page) -> None:
    errors: list[str] = []
    _page, frame = open_sandboxed(tmp_path, fake_page, errors)
    frame.locator("[data-menu-button]").click()
    frame.locator('[data-dock-bar="settings"]').first.click()
    frame.locator("[data-export-pdf]").click()
    status = frame.locator("[data-export-status]")
    expect(status).to_be_visible()
    expect(status).to_contain_text("PDF export failed: Print to PDF is limited here")
    expect(status).to_contain_text("Open the HTML file directly in a browser to print.")
    # Ctrl+P has no visible control, so its failure reveals the printing entry.
    revealed = frame.locator('[data-notice="capability-printing"] [data-notice-details]')
    expect(revealed).to_be_hidden()
    frame.locator("html").evaluate(
        "() => document.dispatchEvent(new KeyboardEvent('keydown', {key: 'p', ctrlKey: true}))")
    expect(revealed).to_be_visible()
    expect(frame.locator("html")).not_to_have_class(re.compile("preparing-print"))
    # The browser reports the ignored print() call itself; the export logs its own inline failure.
    assert [error for error in errors if "print" not in error.lower()] == []


@pytest.mark.dom
def test_a_message_without_modal_dialogs_appears_beside_its_control(tmp_path: Path, fake_page) -> None:
    errors: list[str] = []
    dialogs: list[str] = []
    page, frame = open_sandboxed(tmp_path, fake_page, errors)
    page.on("dialog", lambda dialog: dialogs.append(dialog.message))
    frame.locator("[data-chapter-body]").evaluate("""(body) => {
        const link = document.createElement("a");
        link.href = "#tag";
        link.dataset.tagKind = "nothing";
        link.dataset.tagLabel = "nowhere";
        link.textContent = "untabled tag";
        body.append(link);
    }""")
    frame.locator("a", has_text="untabled tag").dispatch_event("click")
    expect(frame.locator("[data-capability-message]")).to_have_text("No table here includes this tag.")
    assert dialogs == []
    assert errors == []



def open_chapters(tmp_path: Path, fake_page, errors: list[str], frame_kind: str, page_mode: str):
    """The preview artifact in the preview frame ``frame_kind`` on the fake, replaying the state
    preview-viewer-chapters-<page_mode>: at each chapter, the boxes of the next arrow, the chapter
    chooser's toggle and Home, and what Chromium's hit test finds on top at their centres in the
    scripts-only frame of the same size. The same-origin frame refuses nothing, so it replays them
    without the frame's refusals. Returns the page and ``reach(chapter)``, which has the page answer
    from the step that opened that chapter."""
    name = f"preview-viewer-chapters-{page_mode}"
    state = door.states()[name]
    recording = door.load_recording(name)
    if frame_kind != "null-origin":
        recording = {**recording, "context": {**recording["context"], "frame": "top"},
                     "answers": [{key: value for key, value in answer.items() if key != "viewer-frame"}
                                 for answer in recording["answers"]]}
    path = tmp_path / f"preview-{frame_kind}.html"
    path.write_text(preview_artifact(), encoding="utf-8")
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    fake_page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    fake_page.replay(recording)
    door.fake_context(fake_page, state)
    chapters = {step["id"]: index for index, step in enumerate(state["steps"]) if step.get("open") == "chapter"}
    for index, step in enumerate(state["steps"]):
        if step.get("open") == "chapter":
            break
        fake_page.reach(index)
        if index == 0:
            fake_page.goto(path.as_uri())
        door.run_step(fake_page, step)

    def reach(chapter: str) -> None:
        fake_page.reach(chapters[chapter])

    return fake_page, reach


def click_where_visible(page, reach, selector: str) -> None:
    """test/preview.py's click_where_visible on the fake, at the step of the chapter now open, so the
    boxes and what covers them are Chromium's, recorded."""
    reach(page.evaluate("() => document.querySelector('[data-active-chapter]').dataset.chapter"))
    element = page.locator(selector).first
    element.scroll_into_view_if_needed()
    covering = element.evaluate("""(element) => {
        const box = element.getBoundingClientRect();
        const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
        if (!top || element.contains(top)) return "";
        const owner = top.closest("[data-step], [data-bar], button, a") || top;
        return owner.outerHTML.slice(0, 120);
    }""")
    assert covering == "", f"{selector} is covered at its visible position by {covering}"
    box = element.bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


@pytest.mark.dom
@pytest.mark.parametrize("frame_kind", SANDBOXES)
@pytest.mark.parametrize("page_mode", ["pages", "continuous"])
def test_home_and_the_chapter_chooser_are_not_covered_by_the_previous_arrow(
        tmp_path: Path, fake_page, frame_kind: str, page_mode: str) -> None:
    """Home opens Home from every chapter when clicked where it is shown, in both preview frames. The
    boxes and the hit test are Chromium's, recorded in preview-viewer-chapters-pages and -continuous."""
    errors: list[str] = []
    page, reach = open_chapters(tmp_path, fake_page, errors, frame_kind, page_mode)
    frame = page
    chapter_element = frame.locator("[data-active-chapter]")
    for steps in (1, 2, 3):
        for _ in range(steps):
            click_where_visible(page, reach, '[data-step="1"] .chapter-nav-icon')
        expect(chapter_element).not_to_have_attribute("data-chapter", "home")
        click_where_visible(page, reach, ".chapter-breadcrumb-toggle")
        expect(frame.locator(".chapter-breadcrumb-chooser[open]")).to_have_count(1)
        page.keyboard.press("Escape")
        click_where_visible(page, reach, ".chapter-home-link")
        expect(chapter_element).to_have_attribute("data-chapter", "home")
    assert errors == []


@pytest.mark.dom
@pytest.mark.parametrize("frame_kind", SANDBOXES)
def test_applying_or_clearing_a_filter_does_not_claim_the_html_changed(
        tmp_path: Path, fake_page, frame_kind: str) -> None:
    """A filter is reader state, not a content change (obs artifact-ui.md, input-model.md)."""
    errors: list[str] = []
    page, frame = open_kind(tmp_path, fake_page, errors, frame_kind)
    frame.locator("html").evaluate("() => globalThis.obsArtifact.openBar('filter')")
    frame.locator("[data-filter-input]").fill("file.name == 'nothing'")
    expect(frame.locator('[data-notice="applied-filter"]')).to_have_count(1)
    expect(frame.locator('[data-notice="changed-html"]')).to_have_count(0)
    frame.locator('[data-notice="applied-filter"] [data-filter-clear]').dispatch_event("click")
    expect(frame.locator('[data-notice="applied-filter"]')).to_have_count(0)
    expect(frame.locator('[data-notice="changed-html"]')).to_have_count(0)
    keep_screenshot(page, f"filtered-without-changed-notice-{frame_kind}")
    assert errors == []


@pytest.mark.dom
def test_each_canary_says_what_it_observed(shared_sandboxed) -> None:
    """The notice's details name each canary and what it saw, so its count can be read off."""
    frame, errors = shared_sandboxed
    results = frame.locator("html").evaluate("() => globalThis.obsCapabilities.results")
    assert [entry["key"] for entry in results] == canaries(preview_artifact())
    assert all(entry["observation"] for entry in results)
    observed = {entry["key"]: entry["observation"] for entry in results}
    assert observed["history"].startswith("it threw SecurityError:")
    assert observed["printing"] == "an enclosing frame hides its sandbox flags (cross-origin host)"
    for entry in results:
        notice = frame.locator(f'[data-notice="capability-{entry["key"]}"]')
        if not entry["refused"]:
            expect(notice).to_have_count(0)
        else:
            observed = notice.locator("[data-notice-details] dt", has_text="Observed")
            expect(observed).to_have_count(1)
            assert observed.evaluate("(term) => term.nextElementSibling.textContent") == entry["observation"]
    assert errors == []


@pytest.mark.dom
@pytest.mark.parametrize("frame_kind", list(SANDBOXES))
def test_opening_a_preview_fails_at_once_when_the_artifact_cannot_start(
        tmp_path: Path, fake_page, frame_kind: str) -> None:
    """open_preview waits on the artifact's ready event (test/preview.py, READY); a failed startup
    fails it at once, naming its owner."""
    artifact = re.sub(r"(<script[^>]*data-artifact-data[^>]*>)[^<]*", r"\1{}", preview_artifact(), count=1)
    assert artifact != preview_artifact(), "the artifact's data island was not found"
    path = tmp_path / "artifact.html"
    path.write_text(artifact, encoding="utf-8")
    if frame_kind == "null-origin":
        fake_page.replay(door.frame_answers(STATE))
        door.fake_context(fake_page, door.states()[STATE])
        fake_page.reach(0)
    fake_page.goto(path.as_uri())
    with pytest.raises(FakeBrowserError, match="test/preview.py"):
        fake_page.evaluate(READY)


@pytest.mark.dom
def test_the_reader_in_a_sandbox_starts_without_a_focus_error_and_scrolls_by_key_after_a_click(
        tmp_path: Path, fake_page) -> None:
    """obs-html#74: no startup focus() in the sandboxed frame (Chrome 158 reports it as
    focus-without-user-activation); the reader's first click gives the chapter its keys."""
    from documents import chapter, document, heading

    long_document = document("Long", chapter("one", "One", heading(1, "One"),
                                             *(paragraph(f"Line {n} of a long chapter.") for n in range(200))))
    errors: list[str] = []
    page, frame = open_sandboxed(tmp_path, fake_page, errors, artifact_html(long_document))
    expect(frame.locator("[data-active-chapter]")).to_have_attribute("data-chapter", "home")
    assert errors == []
    frame.locator('[data-step="1"]').first.click()
    expect(frame.locator("[data-active-chapter]")).to_have_attribute("data-chapter", "one")
    page.keyboard.press("PageDown")
    frame.wait_for_function("document.querySelector('[data-chapter-scroll]').scrollTop > 0")
    assert errors == []
