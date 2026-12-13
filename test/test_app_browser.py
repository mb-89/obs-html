"""Fake-browser tier: an app's views as tabs in the top band and its live connection (artifact-ui.md,
App and Live connection; features.py, app and live).

Reader: whoever changes the app layout, its tabs, the live status or how the page lays a server's
rows and keeps its state over a rebuilt page's reload.

The artifact declares ``obsHtml.layout: app``: three top-level chapters, Cockpit (with a child),
Queue and Settings, each with front matter. The tabs follow the WAI-ARIA APG tabs pattern and reuse
the table detail's tab control. Opened as a file, the page is standalone: the band says so. The
server's side and the event stream are test_serve_live.py's; the page's event-stream client is
live.test.js's, since the fake browser has no EventSource.
"""
from pathlib import Path

import pytest

from artifacts import artifact_html
from browser.fake_page import expect
from documents import chapter, document, heading, paragraph

pytestmark = pytest.mark.dom

TABS = "[data-top-band] [data-app-tabs]"
TAB = f"{TABS} [role=tab]"
SELECTED = f"{TAB}[aria-selected=true]"
CHAPTER = "[data-active-chapter]"
STATUS = "[data-top-band] [data-live-status]"
STATE = """() => ({
    active: document.querySelector('[data-active-chapter]').dataset.chapter,
    selected: document.querySelector('[data-app-tabs] [aria-selected=true]')?.textContent,
    stops: [...document.querySelectorAll('[data-app-tabs] [role=tab]')].map(tab => tab.tabIndex),
    focused: document.activeElement?.textContent,
})"""


def app() -> dict:
    """Three views, the first with a child, each note with a status in its front matter."""
    cockpit = chapter("cockpit", "Cockpit", heading(1, "Cockpit"), paragraph("The cockpit."),
                      metadata={"status": "open"},
                      children=(chapter("cockpit-detail", "Detail", heading(1, "Detail"), paragraph("A detail."),
                                        metadata={"status": "open"}),))
    queue = chapter("queue", "Queue", heading(1, "Queue"), paragraph("The queue."), metadata={"status": "open"})
    settings = chapter("settings", "Settings", heading(1, "Settings"), paragraph("The settings."),
                       metadata={"status": "done"})
    return document("Cockpit app", cockpit, queue, settings, metadata={"obsHtml": {"layout": "app"}})


@pytest.fixture(scope="module")
def artifact(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("app") / "app.html"
    path.write_text(artifact_html(app()), encoding="utf-8")
    return path


@pytest.fixture
def opened(artifact, fake_page):
    errors: list[str] = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    fake_page.goto(artifact.as_uri())
    expect(fake_page.locator("html")).to_have_attribute("data-artifact-status", "ready")
    return fake_page, errors


def test_an_app_shows_its_top_level_chapters_as_tabs_in_the_band_and_no_walk(opened) -> None:
    page, errors = opened
    classes = page.evaluate("() => [...document.documentElement.classList]")
    assert {"app-mode", "screens-mode"} <= set(classes) and "paged-mode" not in classes
    tabs = page.locator(TABS)
    expect(tabs).to_have_attribute("role", "tablist")
    expect(tabs).to_have_attribute("aria-label", "Views")
    assert page.locator(TAB).all_text_contents() == ["Cockpit", "Queue", "Settings"]
    assert page.evaluate(STATE)["active"] == "cockpit", "Home opens the first chapter, as in screens"
    selected = page.locator(SELECTED)
    expect(selected).to_have_text("Cockpit")
    panel = page.locator(CHAPTER)
    expect(panel).to_have_attribute("role", "tabpanel")
    assert panel.get_attribute("aria-labelledby") == selected.get_attribute("id")
    assert selected.get_attribute("aria-controls") == panel.get_attribute("id")
    assert page.evaluate(STATE)["stops"] == [0, -1, -1], "one tab stop: the selected tab"
    assert not page.locator("[data-step]").first.is_visible(), "an app has no chapter arrows"
    assert not page.locator("[data-screens-title]").is_visible(), "the tabs take the title's room"
    page.evaluate("obsArtifact.activateChapter('cockpit-detail')")
    expect(page.locator(SELECTED)).to_have_text("Cockpit")
    crumbs = page.locator("[data-top-band-path] .chapter-breadcrumbs > a").all_text_contents()
    assert crumbs[-2:] == ["Cockpit", "Detail"], "a tab's own children stay in its breadcrumbs"
    assert errors == []


def test_the_tab_list_is_one_tab_stop_whose_arrow_keys_select_and_open_a_view(opened) -> None:
    page, errors = opened
    page.locator(SELECTED).focus()
    page.keyboard.press("ArrowRight")
    assert page.evaluate(STATE) == {"active": "queue", "selected": "Queue", "stops": [-1, 0, -1], "focused": "Queue"}
    page.keyboard.press("End")
    assert page.evaluate(STATE)["active"] == "settings"
    page.keyboard.press("ArrowRight")
    assert page.evaluate(STATE)["active"] == "cockpit", "the arrows wrap around"
    page.keyboard.press("ArrowLeft")
    assert page.evaluate(STATE) == {"active": "settings", "selected": "Settings", "stops": [-1, -1, 0],
                                    "focused": "Settings"}
    page.keyboard.press("Home")
    assert page.evaluate(STATE)["focused"] == "Cockpit"
    page.locator(TAB).nth(1).click()
    assert page.evaluate(STATE)["active"] == "queue"
    assert errors == []


def test_show_as_pages_is_the_document_view_without_the_tabs_and_back(opened) -> None:
    page, errors = opened
    page.evaluate("obsPages.setPaged(true)")
    assert "app-mode" not in page.evaluate("() => [...document.documentElement.classList]")
    assert not page.locator(TABS).is_visible()
    assert page.locator(CHAPTER).get_attribute("role") is None, "no tab panel without its tabs"
    page.evaluate("obsPages.setPaged(false)")
    assert "app-mode" in page.evaluate("() => [...document.documentElement.classList]")
    assert page.locator(TABS).is_visible()
    expect(page.locator(CHAPTER)).to_have_attribute("role", "tabpanel")
    assert errors == []


def test_a_filter_hides_the_tab_of_a_view_that_neither_matches_nor_holds_a_match(opened) -> None:
    page, errors = opened
    page.evaluate("obsArtifact.setFilter(obsQuery.compile('status:done'))")
    assert [tab for tab in page.locator(TAB).all() if tab.is_visible()][0].text_content() == "Settings"
    assert len([tab for tab in page.locator(TAB).all() if tab.is_visible()]) == 1
    page.evaluate("obsArtifact.setFilter(obsQuery.compile(''))")
    assert len([tab for tab in page.locator(TAB).all() if tab.is_visible()]) == 3
    assert errors == []


def test_opened_as_a_file_the_app_is_standalone_and_says_so(opened) -> None:
    page, errors = opened
    status = page.locator(STATUS)
    expect(status).to_have_text("Standalone")
    expect(status).to_have_attribute("role", "status")
    expect(status).to_have_attribute("data-live-status", "standalone")
    assert errors == []


def test_rows_lay_front_matter_fields_over_the_notes_as_the_served_build_not_the_readers(opened) -> None:
    page, errors = opened
    page.evaluate("obsArtifact.activateChapter('queue')")
    laid = page.evaluate("""() => obsArtifact.layLiveRows({
        generation: {timestamp: '2026-12-13T02:00:00+00:00'},
        changes: [{slug: 'queue', fields: {status: 'done'}, fieldsHtml: {}}]})""")
    assert laid is True
    assert page.evaluate("() => obsArtifact.records.find(record => record.slug === 'queue').frontmatter.status") == "done"
    assert page.evaluate("obsQuery.compile('status:done').match(obsArtifact.records.find(r => r.slug === 'queue'))")
    assert page.evaluate("() => obsNotices.has('changed-html')") is False, "a laid row is no reader change"
    assert page.evaluate(STATE)["active"] == "queue", "the view stays"
    assert page.evaluate("""() => obsArtifact.layLiveRows({changes: [{slug: 'gone', fields: {status: 'x'}}]})""") is False
    assert errors == []


def test_a_rebuilt_page_reloads_keeping_its_view_scroll_and_filter(opened) -> None:
    page, errors = opened
    page.evaluate("obsArtifact.activateChapter('queue')")
    page.evaluate("obsArtifact.setFilter(obsQuery.compile('status:open'))")
    page.evaluate("document.querySelector('[data-chapter-scroll]').scrollTop = 40")
    page.evaluate("obsLive.keep()")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-artifact-status", "ready")
    assert page.evaluate(STATE)["active"] == "queue"
    assert page.evaluate("obsArtifact.readerState().filterExpression") == "status:open"
    assert page.evaluate("document.querySelector('[data-chapter-scroll]').scrollTop") == 40
    assert page.evaluate("() => sessionStorage.length") == 0, "the kept state is taken once"
    assert errors == []
