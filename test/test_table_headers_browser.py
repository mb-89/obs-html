"""Fake-browser tier: a table's column headers sort and carry no hover help.

The owner is generic-tables.md (the sorting rules): a click on a header sorts, Shift-click adds or
reverses a further level, headers expose their sort state accessibly and carry no hover help, so a
tap on a phone sorts and opens no card. The card is the artifact's one hover card (artifact-ui.md,
Overlays); it shows a trigger's text after its configured delay.

Both tests run on the fake browser (test/browser/browser-door.md). The phone test opens the browser
door's state table-headers-phone (test/browser/expectations.yaml), a touch device, from its
recording, so the fake's pointer is coarse as Chromium's emulated phone's is.
"""
import json

import pytest

from artifacts import artifact_html
from browser import door
from documents import chapter, document as build, heading, node

CARD = "#hover-card"
HEADERS = "[data-active-chapter] thead th[data-column-key]"
ROWS = (("r1", "beta", 2), ("r2", "alpha", 2), ("r3", "gamma", 1))
TABLE = build(
    "Headers",
    chapter("register", "Register", heading(1, "Register"), node("bases", source="", spec={
        "filters": {"or": ['kind == "row"']},
        "views": [{"type": "table", "name": "Rows", "order": ["label", "rank"]}]})),
    records=tuple({"id": name, "type": "note", "path": f"{name}.md",
                   "fields": {"kind": "row", "label": label, "rank": rank}} for name, label, rank in ROWS))
# Whether a card is shown, or waits for its delay to show (hover-card.js, data-pending): a hover
# that shows no card leaves neither, so no test waits out the delay.
CARD_SHOWN = f"""(() => {{ const card = document.querySelector('{CARD}');
    return !card.hidden || 'pending' in card.dataset; }})()"""


def headers_document() -> dict:
    """The Document of the browser door's state table-headers-phone (test/browser/expectations.yaml)."""
    return TABLE


@pytest.fixture(scope="module")
def artifact(tmp_path_factory) -> str:
    path = tmp_path_factory.mktemp("table-headers") / "headers.html"
    path.write_text(artifact_html(TABLE), encoding="utf-8")
    return path.as_uri()


def _open(page, artifact: str, viewport: dict):
    page.set_viewport_size(viewport)
    page.set_default_timeout(5000)
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(artifact)
    page.wait_for_function("document.documentElement.dataset.artifactStatus === 'ready'")
    page.evaluate("obsPages.setPaged(false)")
    page.evaluate("obsArtifact.activateChapter('register')")
    page.locator("[data-active-chapter] .data-table-shell").wait_for()
    return page, errors


def _labels(page) -> list[str]:
    return page.locator("[data-active-chapter] tbody tr[data-row-key] td:first-child").all_inner_texts()


def _sorts(page) -> dict[str, str]:
    return dict(page.locator(HEADERS).evaluate_all(
        "cells => cells.map(cell => [cell.dataset.columnKey, cell.getAttribute('aria-sort')])"))


@pytest.mark.dom
def test_on_a_desktop_a_header_hover_shows_no_card_and_click_shift_click_and_enter_sort(fake_page, artifact):
    page, errors = _open(fake_page, artifact, {"width": 1280, "height": 900})
    helped = page.locator("[data-active-chapter] thead [data-hover-help]").count()
    label, rank = page.locator(f"{HEADERS}[data-column-key='label']"), page.locator(f"{HEADERS}[data-column-key='rank']")

    label.hover()
    hovered = page.evaluate(CARD_SHOWN)
    label.click()
    by_label = _labels(page), _sorts(page)
    rank.click(modifiers=["Shift"])
    by_label_then_rank = _sorts(page)
    rank.click()
    by_rank = _labels(page), _sorts(page)
    rank.click(modifiers=["Shift"])
    reversed_rank = _labels(page), _sorts(page)
    label.press("Enter")
    by_key = _labels(page), _sorts(page)

    assert hovered is False
    assert helped == 0
    assert by_label == (["alpha", "beta", "gamma"], {"label": "ascending", "rank": "none"})
    assert by_label_then_rank == {"label": "ascending", "rank": "ascending"}
    # A plain click keeps only its column and turns its direction; equal ranks keep source order.
    assert by_rank == (["beta", "alpha", "gamma"], {"label": "none", "rank": "descending"})
    assert reversed_rank == (["gamma", "beta", "alpha"], {"label": "none", "rank": "ascending"})
    assert by_key == (["alpha", "beta", "gamma"], {"label": "ascending", "rank": "none"})
    assert errors == []


@pytest.mark.dom
def test_on_a_phone_a_tap_on_a_header_sorts_and_opens_no_card(fake_page, door_artifact):
    errors: list[str] = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    door.open_recorded(fake_page, "table-headers-phone", door_artifact("table-headers-phone"))
    page = fake_page
    page.evaluate("obsPages.setPaged(false)")
    page.evaluate("obsArtifact.activateChapter('register')")
    page.locator("[data-active-chapter] .data-table-shell").wait_for()
    header = page.locator(f"{HEADERS}[data-column-key='label']")

    header.tap()
    tapped = page.evaluate(CARD_SHOWN), header.get_attribute("aria-describedby")
    sorted_once = _labels(page), _sorts(page)
    header.tap()
    again = page.evaluate(CARD_SHOWN), _labels(page), _sorts(page)

    assert page.evaluate("matchMedia('(pointer: coarse)').matches") is True
    assert tapped == (False, None)
    assert page.locator("[data-active-chapter] thead [data-hover-help]").count() == 0
    assert sorted_once == (["alpha", "beta", "gamma"], {"label": "ascending", "rank": "none"})
    assert again == (False, ["gamma", "beta", "alpha"], {"label": "descending", "rank": "none"})
    assert errors == []
