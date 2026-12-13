"""Fake-browser tier: a Base property presented as progress (properties.<field>.obsHtml.progress).

Provisional, from SE's UI direction (decision O5, 13 Dec 2026). The owner is generic-tables.md
(Progress): a cell holds a native progress element named by its column and its value as text, a
fraction as a whole percentage, a count with its total from another property or a fixed number; a
state property's listed values give the tone success or error, else active; a value it cannot show
is the plain value with no bar; sorting reads the note's own value; and a tree view's cells show the
bar too. The pure layer (progressReading, progressTone) is tested in Node (progress.test.js), the
build's side in test_tree_and_progress.py.
"""
import json

import pytest

from artifacts import artifact_html
from documents import chapter, document as build, heading, node, paragraph


pytestmark = pytest.mark.dom
SHELL = "[data-active-chapter] .data-table-shell"
ROWS = f"{SHELL} tbody tr[data-row-key]"
# Each task: its share done, its steps done of its steps, its status.
TASKS = {"t1": {"share": 0.4, "done": 2, "steps": 8, "status": "running"},
         "t2": {"share": 1, "done": 3, "steps": 3, "status": "done"},
         "t3": {"share": 0.1, "done": 1, "steps": 4, "status": "failed"},
         "t4": {"share": "soon", "done": 5, "steps": 4, "status": "running"}}
PROPERTIES = {
    "share": {"displayName": "Share", "obsHtml": {"progress": {}}},
    "done": {"displayName": "Steps", "obsHtml": {"progress": {"total": "steps", "state": "status",
                                                              "success": ["done"], "error": ["failed", "blocked"]}}},
    "fixed": {"displayName": "Fixed", "obsHtml": {"progress": {"total": 10}}},
}


def _note(identifier: str, fields: dict) -> dict:
    metadata = {"kind": "task", "fixed": 7, **fields}
    return {**chapter(identifier, identifier.title(), paragraph(f"Task {identifier}."), metadata=metadata),
            "toc": False}


def _base(*order: str, tree: bool = False) -> dict:
    view = {"type": "table", "name": "Tasks", "order": ["file.name", *order]}
    if tree:
        view["obsHtml"] = {"tree": {"parent": "parent"}}
    return node("bases", source="", spec={"filters": 'kind == "task"', "views": [view], "properties": PROPERTIES})


TABLES = build(
    "Progress",
    chapter("tasks", "Tasks", heading(1, "Tasks"), _base("share", "done", "fixed")),
    chapter("tree", "Tree", heading(1, "Tree"), _base("done", tree=True)),
    *(_note(name, fields) for name, fields in TASKS.items()),
    records=tuple({"id": name, "type": "note", "path": f"{name}.md", "fields": {"kind": "task", "fixed": 7, **fields}}
                  for name, fields in TASKS.items()))


@pytest.fixture(scope="module")
def artifact(tmp_path_factory) -> str:
    path = tmp_path_factory.mktemp("progress") / "progress.html"
    path.write_text(artifact_html(TABLES), encoding="utf-8")
    return path.as_uri()


@pytest.fixture
def open_chapter(artifact, fake_page):
    page = fake_page
    page.set_viewport_size({"width": 1280, "height": 900})
    page.set_default_timeout(5000)
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(artifact)
    page.wait_for_function("document.documentElement.dataset.artifactStatus === 'ready'")
    page.evaluate("obsPages.setPaged(false)")

    def open_(slug: str = "tasks"):
        page.evaluate(f"obsArtifact.activateChapter({json.dumps(slug)})")
        page.locator(SHELL).wait_for()
        return page

    yield open_
    assert errors == []


# Each row's cells of one column: the bar's value, maximum, name and tone, and the cell's text.
CELLS = """(rows, column) => rows.map(row => {
    const cell = row.children[column];
    const bar = cell.querySelector('progress');
    return bar ? [bar.getAttribute('value'), bar.getAttribute('max'), bar.getAttribute('aria-label'),
                  cell.querySelector('[data-progress-tone]').dataset.progressTone, cell.textContent.trim()]
               : [cell.textContent.trim()];
})"""


def _cells(page, column: int) -> list[list]:
    return page.locator(ROWS).evaluate_all(CELLS, column)


def test_a_fraction_shows_a_bar_and_its_whole_percentage(open_chapter):
    page = open_chapter()
    assert _cells(page, 1) == [
        ["0.4", "1", "Share", "active", "40%"], ["1", "1", "Share", "active", "100%"],
        ["0.1", "1", "Share", "active", "10%"], ["soon"]]


def test_a_count_shows_its_total_and_the_state_gives_its_tone(open_chapter):
    page = open_chapter()
    assert _cells(page, 2) == [
        ["2", "8", "Steps", "active", "2 of 8"], ["3", "3", "Steps", "success", "3 of 3"],
        ["1", "4", "Steps", "error", "1 of 4"], ["5"]]


def test_a_fixed_total_and_the_value_text_as_the_bars_value_text(open_chapter):
    page = open_chapter()
    assert _cells(page, 3)[0] == ["7", "10", "Fixed", "active", "7 of 10"]
    assert page.locator(f"{ROWS} progress").first.get_attribute("aria-valuetext") == "40%"


def test_sorting_reads_the_notes_own_value(open_chapter):
    page = open_chapter()
    page.locator(f"{SHELL} thead th").nth(1).click()
    assert [cell[-1] for cell in _cells(page, 1)] == ["10%", "40%", "100%", "soon"]


def test_a_tree_views_cells_show_the_bar(open_chapter):
    page = open_chapter("tree")
    assert [cell[-1] for cell in _cells(page, 1)] == ["2 of 8", "3 of 3", "1 of 4", "5"]
