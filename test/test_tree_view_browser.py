"""Fake-browser tier: a table view shown as a tree (obsHtml.tree: {parent: <property>}).

Provisional, from SE's UI direction (decision O6, 13 Dec 2026). The owner is generic-tables.md (Tree
view): the rows sit under the notes their parent property links to; a note with two parents shows
under each, the later ones as an "also under" row with no children of its own, counted once; a
filter keeps each match with its ancestors; the other columns are compact cells; and the table is
an APG treegrid whose rows are one tab stop, with arrow keys, Home, End and type-ahead. The pure
layer (treeRows, keepAncestors, typeAheadIndex) is tested in Node (tree-view.test.js), the build's
side in test_tree_and_progress.py.
"""
import json

import pytest

from artifacts import artifact_html
from documents import chapter, document as build, heading, node, paragraph


pytestmark = pytest.mark.dom
SHELL = "[data-active-chapter] .data-table-shell"
ROWS = f"{SHELL} tbody tr[data-row-key]"
# The plan: a root with two phases; the review step sits under both phases.
STEPS = (("plan", ()), ("design", ("plan",)), ("build", ("plan",)), ("sketch", ("design",)),
         ("review", ("design", "build")), ("weld", ("build",)))


def _link(target: str) -> dict:
    return {"type": "text", "attrs": {"link": target}, "children": [], "text": target.title()}


def _note(identifier: str, parents: tuple[str, ...]) -> dict:
    metadata = {"kind": "step", **({"parent": [f"[[{parent}]]" for parent in parents]} if parents else {})}
    fields = {f"parent.{index}": [_link(parent)] for index, parent in enumerate(parents)}
    return {**chapter(identifier, identifier.title(), paragraph(f"The {identifier} step."), metadata=metadata,
                      fields=fields or None), "toc": False}


def _base(tree: bool = True) -> dict:
    view = {"type": "table", "name": "Steps", "order": ["file.name", "kind"]}
    if tree:
        view["obsHtml"] = {"tree": {"parent": "parent"}}
    return node("bases", source="", spec={"filters": 'kind == "step"', "views": [view]})


TREE = build(
    "Plan",
    chapter("tree", "Tree", heading(1, "Tree"), _base()),
    chapter("table", "Table", heading(1, "Table"), _base(tree=False)),
    *(_note(name, parents) for name, parents in STEPS),
    records=tuple({"id": name, "type": "note", "path": f"{name.title()}.md",
                   "fields": {"kind": "step", **({"parent": [f"[[{p}]]" for p in parents]} if parents else {})}}
                  for name, parents in STEPS))
TREE["links"] = [{"id": name, "href": f"{name.title()}.md", "label": name.title()} for name, _ in STEPS]


@pytest.fixture(scope="module")
def artifact(tmp_path_factory) -> str:
    path = tmp_path_factory.mktemp("tree-view") / "tree.html"
    path.write_text(artifact_html(TREE), encoding="utf-8")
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

    def open_(slug: str = "tree"):
        page.evaluate(f"obsArtifact.activateChapter({json.dumps(slug)})")
        page.locator(SHELL).wait_for()
        return page

    yield open_
    assert errors == []


# Each shown row: its first cell's text, its aria-level and its aria-expanded.
SHOWN = """rows => rows.filter(row => !row.hidden).map(row => [
    row.querySelector('.data-table-tree-value').textContent.trim(),
    row.getAttribute('aria-level'), row.getAttribute('aria-expanded')])"""


def _shown(page) -> list[list]:
    return page.locator(ROWS).evaluate_all(SHOWN)


def _focused(page) -> str:
    return page.evaluate("document.activeElement.closest('tr')?.querySelector('.data-table-tree-value')"
                         "?.textContent.trim() ?? ''")


def test_a_tree_view_is_a_treegrid_whose_rows_sit_under_their_parents(open_chapter):
    page = open_chapter()
    assert page.locator(f"{SHELL} table").get_attribute("role") == "treegrid"
    assert page.locator(f"{SHELL} table").get_attribute("aria-label") == "Steps"
    assert _shown(page) == [
        ["Plan", "1", "true"], ["Design", "2", "true"], ["Sketch", "3", None],
        ["Review", "3", None], ["Build", "2", "true"], ["Review also under Design", "3", None],
        ["Weld", "3", None]]
    # The view's other columns are compact cells.
    assert page.locator(SHELL).get_attribute("data-compact") == "true"


def test_the_later_parents_row_says_also_under_and_the_note_counts_once(open_chapter):
    page = open_chapter()
    also = page.locator(f"{ROWS}[data-also-under]")
    assert also.count() == 1
    assert also.locator(".data-table-also-under").text_content() == "also under Design"
    # Its row opens the same note, and it has no disclosure of children.
    assert also.locator(".data-table-tree-toggle").count() == 0 or \
        also.locator(".data-table-tree-toggle").get_attribute("aria-label").endswith("details")
    assert page.locator(f"{SHELL} .data-table-footer").text_content().startswith("6 of 6 items")


def test_without_the_option_the_view_is_the_plain_table(open_chapter):
    page = open_chapter("table")
    assert page.locator(f"{SHELL} table").get_attribute("role") is None
    assert page.locator(f"{ROWS}[aria-level]").count() == 0
    assert page.locator(ROWS).count() == 6


def test_a_filter_keeps_each_match_with_its_ancestors(open_chapter):
    page = open_chapter()
    page.locator(f"{SHELL} .data-table-filter").first.evaluate(
        "input => { input.value = 'weld'; input.dispatchEvent(new Event('input', {bubbles: true})); }")
    page.wait_for_function(f"document.querySelectorAll('{ROWS}:not([hidden])').length === 3")
    assert [label for label, _, _ in _shown(page)] == ["Plan", "Build", "Weld"]


def test_the_rows_are_one_tab_stop_and_the_arrow_keys_walk_open_and_close(open_chapter):
    page = open_chapter()
    stops = page.locator(ROWS).evaluate_all("rows => rows.map(row => row.tabIndex)")
    assert stops == [0, -1, -1, -1, -1, -1, -1]
    page.locator(ROWS).first.focus()
    assert _focused(page) == "Plan"
    page.keyboard.press("ArrowDown")
    assert _focused(page) == "Design"
    # Left on an open row closes it; its children are hidden; Left again moves to the parent.
    page.keyboard.press("ArrowLeft")
    assert ["Design", "2", "false"] in _shown(page)
    assert "Sketch" not in [label for label, _, _ in _shown(page)]
    page.keyboard.press("ArrowLeft")
    assert _focused(page) == "Plan"
    # Right on a closed row opens it; Right on an open row moves to its first child.
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowRight")
    assert ["Design", "2", "true"] in _shown(page)
    page.keyboard.press("ArrowRight")
    assert _focused(page) == "Sketch"
    page.keyboard.press("End")
    assert _focused(page) == "Weld"
    page.keyboard.press("Home")
    assert _focused(page) == "Plan"
    page.keyboard.press("ArrowUp")
    assert _focused(page) == "Plan"
    # Only the focused row is in the tab order.
    page.keyboard.press("ArrowDown")
    assert page.locator(ROWS).evaluate_all("rows => rows.filter(row => row.tabIndex === 0).length") == 1


def test_type_ahead_moves_to_the_next_row_that_starts_with_the_characters(open_chapter):
    page = open_chapter()
    page.locator(ROWS).first.focus()
    page.keyboard.press("w")
    assert _focused(page) == "Weld"
    page.keyboard.press("r")
    assert _focused(page) == "Review"
