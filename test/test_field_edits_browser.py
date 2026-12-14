"""Fake-browser tier: Send hands committed field edits to the answer sink (provisional, SE's UI direction O3, O4).

spec/capabilities/bless.md (Contract) owns the payload's ``edits``, spec/artifact-ui.md (Bless verdicts) Send's
words, spec/input-model.md (Reviewed copy) the choice editor. Each page here has property editors, built as the
core emits them (``attrs.note``); a trusted test bundle registers the sink, as test_answers_browser.py does, and
obs-html serve runs as the real command (test/serving.py), on loopback only, every wait bounded.
"""
import json
from pathlib import Path

import pytest

import serving
from artifacts import artifact_html
from browser.fake_page import expect
from test_answers_browser import APPLICATION, SINK
from documents import chapter, document as build, heading, node, paragraph

pytestmark = pytest.mark.dom

STATE = {"version": 1, "field": "state", "label": "State", "options": ["open", "active", "done"]}
SUMMARY = {"version": 1, "field": "summary", "label": "Summary"}
BUNDLE = APPLICATION + SINK


def _editor(fence: dict, note: str) -> dict:
    return node("property-editors", source=json.dumps(fence), spec=fence, writes=[fence["field"]], note=note)


def _settings(bless: bool = False) -> dict:
    """A note with a choice and a text editor, and a second chapter that asks for a bless where ``bless``."""
    source = build("Settings", chapter("one", "One", heading(1, "One"), _editor(STATE, "work/one.md"),
                                       _editor(SUMMARY, "work/one.md"),
                                       metadata={"state": "open", "summary": "As built"}),
                   chapter("two", "Two", heading(1, "Two"), paragraph("Bless this.")))
    if bless:
        source["chapters"][1]["bless"] = {"version": "0" * 64}
    return source


def _open(page, url: str) -> object:
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url)
    expect(page.locator("html")).to_have_attribute("data-artifact-status", "ready")
    assert errors == []
    return page


def _write(tmp_path: Path, source: dict, bundle: str | None = BUNDLE) -> Path:
    artifact = tmp_path / "artifact.html"
    artifact.write_text(artifact_html(source, **({"trusted_runtime": ("sink-v1", bundle)} if bundle else {})),
                        encoding="utf-8")
    return artifact


def _choose(page, value: str) -> None:
    page.locator("[data-active-chapter] select[data-property-editor]").select_option(value)


def test_a_page_of_editors_alone_sends_its_committed_edits_and_then_has_none_to_send(tmp_path, fake_page) -> None:
    page = _open(fake_page, _write(tmp_path, _settings()).as_uri() + "#one")
    send = page.locator("[data-bless-send]")
    expect(send).to_be_visible()
    expect(send).to_have_text("Send")
    expect(send).to_be_disabled()
    assert page.locator("[data-bless-pill]").is_hidden() and page.locator('[data-bless-key="bless"]').is_hidden()

    text = page.locator("[data-active-chapter] textarea[data-property-editor]")
    text.fill("Changed")
    text.press("Tab")
    _choose(page, "done")
    one = "() => obsArtifact.records.find(note => note.slug === 'one').frontmatter"
    assert page.evaluate(one) == {"state": "done", "summary": "Changed"}
    expect(send).to_have_text("Send 2 edits")
    expect(send).to_have_attribute("aria-label", "Send 2 edits")
    send.click()
    page.wait_for_function("globalThis.received.length > 0")
    assert page.evaluate("() => globalThis.received") == [{"edits": [
        {"note": "work/one.md", "field": "state", "value": "done"},
        {"note": "work/one.md", "field": "summary", "value": "Changed"}]}]
    expect(send).to_have_text("Send")
    expect(send).to_be_disabled()
    expect(page.locator('[data-notice="bless-send"] [data-notice-details] > p')).to_have_text("2 edits sent.")

    # Back to the built value: no edit is due, so the next Send carries it as the reader's change.
    _choose(page, "open")
    expect(send).to_have_text("Send 1 edit")


def test_a_choice_commits_only_one_of_its_options(tmp_path, fake_page) -> None:
    page = _open(fake_page, _write(tmp_path, _settings()).as_uri() + "#one")
    select = page.locator("[data-active-chapter] select[data-property-editor]")
    expect(select).to_have_value("open")
    _choose(page, "active")
    state = "() => obsArtifact.records.find(note => note.slug === 'one').frontmatter.state"
    assert page.evaluate(state) == "active"
    refused = page.evaluate("""() => { try { obsArtifact.commitProperty('one', 'state', 'later'); return null; }
        catch (error) { return error.message; } }""")
    assert refused and "options" in refused
    assert page.evaluate(state) == "active"


def test_send_carries_verdicts_and_edits_in_one_payload(tmp_path, fake_page) -> None:
    page = _open(fake_page, _write(tmp_path, _settings(bless=True)).as_uri() + "#one")
    send = page.locator("[data-bless-send]")
    expect(send).to_have_text("Send 0/1")
    _choose(page, "active")
    expect(send).to_have_text("Send 0/1 · 1 edit")
    expect(send).to_have_attribute("aria-label", "Send 0 of 1 verdicts and 1 edit")
    page.evaluate("obsArtifact.activateChapter('two')")
    page.locator('[data-bless-key="bless"]').click()
    expect(send).to_have_text("Send 1/1 · 1 edit")
    send.click()
    page.wait_for_function("globalThis.received.length > 0")
    assert page.evaluate("() => globalThis.received") == [{
        "verdicts": [{"chapter": "two", "version": "0" * 64, "verdict": "bless"}],
        "edits": [{"note": "work/one.md", "field": "state", "value": "active"}]}]
    expect(page.locator('[data-notice="bless-send"] [data-notice-details] > p')).to_have_text(
        "1 verdict, 0 comments and 1 edit sent.")


def test_elsewhere_the_edits_are_shown_as_text_and_stay_due(tmp_path, fake_page) -> None:
    page = _open(fake_page, _write(tmp_path, _settings(), bundle=None).as_uri() + "#one")
    _choose(page, "done")
    send = page.locator("[data-bless-send]")
    send.click()
    notice = page.locator('[data-notice="answers"]')
    expect(notice.locator("[data-answers-text]")).to_be_attached()
    assert json.loads(notice.locator("[data-answers-text]").text_content()) == {
        "edits": [{"note": "work/one.md", "field": "state", "value": "done"}]}
    expect(page.locator('[data-notice="bless-send"] [data-notice-details] > p')).to_have_text(
        "Sending is not available here, so 1 edit was not sent. Your edits are kept in the page; send again.")
    expect(send).to_have_text("Send 1 edit")


def test_the_served_page_posts_its_edits_and_serve_wait_exits_with_them(tmp_path, fake_page) -> None:
    artifact = _write(tmp_path, _settings(), bundle=None)
    served = serving.started(artifact, "--wait", "--timeout", serving.WAIT)
    try:
        page = _open(fake_page, served.url + "#one")
        _choose(page, "done")
        page.locator("[data-bless-send]").click()
        code, out, err = served.finished()
    finally:
        served.stop()
    assert code == 0, err
    payload = {"edits": [{"note": "work/one.md", "field": "state", "value": "done"}]}
    assert json.loads(out.strip().splitlines()[-1]) == payload
    assert json.loads((tmp_path / "answers.json").read_text(encoding="utf-8")) == payload


def test_a_tables_editable_cell_of_a_choice_is_the_same_select(tmp_path, fake_page) -> None:
    """The choice shows in a Base table's editable cell as in the note (input-model.md, Reviewed copy)."""
    fields = {"state": "open"}
    table = {"obs": {"records": "note"}, "properties": {"state": {"obsHtml": {"editable": True}}},
             "views": [{"type": "table", "order": ["file.name", "state"]}]}
    source = build("Settings", chapter("one", "One", heading(1, "One"), _editor(STATE, "work/one.md"),
                                       node("bases", source="", spec=table), metadata=fields),
                   records=({"id": "one", "type": "note", "path": "one.md", "fields": fields},))
    page = _open(fake_page, _write(tmp_path, source).as_uri() + "#one")
    cell = page.locator("[data-active-chapter] .data-table-shell select[data-property-editor]")
    expect(cell).to_have_value("open")
    assert page.evaluate("""() => [...document.querySelector(
        '[data-active-chapter] .data-table-shell select[data-property-editor]').options].map(option => option.value)""") == [
        "open", "active", "done"]
    cell.select_option("done")
    assert page.evaluate("() => obsArtifact.records.find(note => note.slug === 'one').frontmatter.state") == "done"
    expect(page.locator("[data-bless-send]")).to_have_text("Send 1 edit")
