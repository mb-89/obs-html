"""A two-column block stands side by side at its weights and stacks in a narrow
reader, in every layout and on paper, and the reader's tools reach the blocks in its columns.

Reader: whoever changes columns.css, render.py's _columns, or a reader tool that walks a chapter's blocks.

The design owners are obs capabilities/columns (the block) and spec/artifact-ui.md (weighted columns
stack only where the reader's width cannot hold readable columns). The artifact is the columns
fixture Document (test/fixtures/build_documents.py, columns), whose first chapter holds a 1:2 block
with a card on the left and a heading, a marked paragraph and a Base table on the right.
"""
import copy
import json

import pytest

from browser import door
from conftest import ROOT

FIXTURE = ROOT / "test" / "fixtures" / "documents" / "columns.json"
COLUMNS = json.loads(FIXTURE.read_text(encoding="utf-8"))
BLOCK = '[data-chapter-body] [data-content-columns="1:2"]'
STATE = "columns-desktop"
"""The browser door's state the logic tests open: the columns fixture's chapter at 1280 by 900."""
def _with_layout(layout: str | None) -> dict:
    source = copy.deepcopy(COLUMNS)
    if layout:
        source["manifest"]["metadata"]["obsHtml"] = {"layout": layout}
    return source


def _side_by_side(columns: list[dict]) -> bool:
    first, second = columns
    return abs(first["top"] - second["top"]) < 1 and first["left"] + first["width"] <= second["left"]


def _stacked(columns: list[dict]) -> bool:
    first, second = columns
    return abs(first["left"] - second["left"]) < 1 and first["bottom"] <= second["top"]


def paged_columns() -> dict:
    """The columns fixture in the paged layout: the browser door's state columns-paged."""
    return _with_layout("paged")


def scrolling_columns() -> dict:
    """The columns fixture in the scrolling layout: the browser door's state columns-scrolling."""
    return _with_layout("scrolling")


def screens_columns() -> dict:
    """The columns fixture in the screens layout: the browser door's state columns-screens."""
    return _with_layout("screens")


# The block's columns' boxes as the page reads them now, with no step of its own: each state's
# recording answers them at the step the test has reached.
BOXES_NOW = f"""() => [...(document.querySelector('{BLOCK}')?.children ?? [])].map((column) => {{
    const box = column.getBoundingClientRect();
    return {{left: box.left, top: box.top, width: box.width, bottom: box.bottom}};
}})"""
SIDEWAYS = """() => [document.documentElement, document.querySelector('.chapter-scroll')]
    .map((element) => element && element.scrollWidth - element.clientWidth)"""


def _steps(fake_page, door_artifact, name: str, read: str) -> tuple[list, list[str]]:
    """``read`` after each step of the state ``name`` on the fake, with its recording, and the page's errors."""
    errors: list[str] = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    taken: list = []
    door.open_state(fake_page, name, door_artifact(name), door.load_recording(name),
                    after_step=lambda index: taken.append(fake_page.evaluate(read)))
    return taken, errors


@pytest.mark.dom
def test_a_weighted_block_stands_at_its_ratio_and_stacks_in_a_narrow_reader(fake_page, door_artifact) -> None:
    """At 1280 px the columns are side by side at 1:2; narrowing the reader alone, the chapter scroll,
    stacks them at the same viewport; at 390 px they are stacked, first above second, and nothing scrolls
    sideways. The boxes are Chromium's, recorded in the states columns-desktop and columns-narrow."""
    desktop, errors = _steps(fake_page, door_artifact, "columns-desktop", BOXES_NOW)
    wide, narrowed = desktop[1], desktop[2]
    phone, phone_errors = _steps(fake_page, door_artifact, "columns-narrow", f"() => [({BOXES_NOW})(), ({SIDEWAYS})()]")

    assert _side_by_side(wide), wide
    assert wide[1]["width"] / wide[0]["width"] == pytest.approx(2, abs=0.01)
    assert _stacked(narrowed), narrowed
    assert _stacked(phone[-1][0]), phone[-1][0]
    assert phone[-1][1] == [0, 0]
    assert errors == [] and phone_errors == []


@pytest.mark.dom
@pytest.mark.parametrize("layout", ["paged", "scrolling", "screens"])
def test_the_block_stands_side_by_side_in_each_layout(fake_page, door_artifact, layout: str) -> None:
    taken, errors = _steps(fake_page, door_artifact, f"columns-{layout}",
                           f"() => [({BOXES_NOW})(), document.querySelector('{BLOCK}')?.checkVisibility()]")
    columns, shown = taken[-1]

    assert shown and _side_by_side(columns), (layout, columns)
    assert errors == []


COMMENT_ON_THE_RIGHT = f"""async () => {{
    await obsArtifact.activateChapter("columns");
    await obsArtifact.whenChapterReady();
    obsArtifact.openBar("comments", "right");
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const paragraph = document.querySelector('{BLOCK} > :last-child [data-mark-kind] .semantic-mark-content');
    const range = document.createRange();
    range.setStart(paragraph.firstChild, 0);
    range.setEnd(paragraph.firstChild, 8);
    const selected = new Promise((resolve) => document.addEventListener("selectionchange", resolve, {{once: true}}));
    getSelection().removeAllRanges();
    getSelection().addRange(range);
    await selected;
    document.querySelector("[data-comment-add]").click();
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    return {{target: obsComments.data.annotations.at(-1).target,
             node: paragraph.closest("[data-node-id]").dataset.nodeId}};
}}"""
ANCHORED = f"""async (node) => {{
    await obsArtifact.activateChapter("columns");
    await obsArtifact.whenChapterReady();
    obsArtifact.openBar("comments", "right");
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const block = document.querySelector(`[data-chapter-body] [data-node-id="${{node}}"]`);
    return {{
        column: block.closest('{BLOCK} > *') === document.querySelector('{BLOCK}').lastElementChild,
        targets: obsComments.data.annotations.map((annotation) => annotation.target),
        // The fake browser has no CSS highlights, which paint the comment's range (bars/comments.js,
        // repaintHighlights): the block holds the text the range anchors to.
        quoted: obsComments.data.annotations.map((annotation) => block.textContent.includes(annotation.target.quote)),
    }};
}}"""


def _recorded(fake_page, door_artifact, url: str | None = None):
    """The columns fixture on the fake browser at its recorded state (or the page at ``url``, a copy of
    it, with the same recording), with its page errors."""
    errors: list[str] = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    door.open_recorded(fake_page, STATE, door_artifact(STATE), through=0, url=url)
    return fake_page, errors


@pytest.mark.dom
def test_a_comment_on_a_block_in_the_right_column_anchors_to_it_after_a_reload(tmp_path, fake_page,
                                                                               door_artifact) -> None:
    page, errors = _recorded(fake_page, door_artifact)
    made = page.evaluate(COMMENT_ON_THE_RIGHT)
    reviewed = tmp_path / "reviewed.html"
    reviewed.write_text(page.evaluate("obsComments.reviewedHtml()"), encoding="utf-8")
    reopened, _ = _recorded(fake_page, door_artifact, reviewed.as_uri())
    shown = reopened.evaluate(ANCHORED, made["node"])

    assert made["target"]["chapter"] == "columns" and made["target"]["node"] == made["node"]
    assert made["target"]["quote"] == "Question"
    assert shown["column"]
    assert [target["node"] for target in shown["targets"]] == [made["node"]]
    assert shown["quoted"] == [True]
    assert errors == []


SEARCH_AND_FILTER = """async () => {
    const input = document.querySelector("[data-search-input]");
    obsArtifact.openBar("search");
    input.value = "Second right";
    // The search bar lists its results in its input listener (bars/search.js), before dispatchEvent returns.
    input.dispatchEvent(new Event("input", {bubbles: true}));
    const results = [...document.querySelectorAll("[data-search-result]")].map((link) => link.dataset.searchResult);
    await obsArtifact.activateSearchResult("more", obsQuery.compile(input.value), {kind: "chapter"});
    const hits = [...document.querySelectorAll("[data-chapter-body] .search-highlight")]
        .map((hit) => [hit.textContent, Boolean(hit.closest(".content-column"))]);
    obsFilter.setExpression("mark.open_point: columns");
    const marked = obsArtifact.documentRecords().filter((record) => obsArtifact.matchesFilter(record))
        .map((record) => record.slug);
    obsFilter.setExpression("");
    return {results, hits, marked};
}"""


@pytest.mark.dom
def test_search_finds_a_columns_text_and_the_filter_reads_its_marked_paragraph(fake_page, door_artifact) -> None:
    page, errors = _recorded(fake_page, door_artifact)
    found = page.evaluate(SEARCH_AND_FILTER)

    assert found["results"] == ["more"]
    assert ["Second", True] in found["hits"] and ["right", True] in found["hits"]
    assert found["marked"] == ["columns"]
    assert errors == []


# Where a text stands in the print book: its sheet's index and its element's box, the smallest element
# of the columns block whose text starts with it.
PRINTED_AT = """(text) => {
    const sheets = [...document.querySelectorAll('.print-book .paper-sheet')];
    const found = [...document.querySelectorAll('.print-book [data-content-columns="1:2"] *')]
        .filter((element) => element.textContent.trim().startsWith(text))
        .sort((a, b) => a.querySelectorAll('*').length - b.querySelectorAll('*').length)[0];
    if (!found) return null;
    const box = found.getBoundingClientRect();
    return [sheets.indexOf(found.closest('.paper-sheet')), {left: box.left, right: box.right, bottom: box.bottom}];
}"""


@pytest.mark.dom
def test_a_printed_block_stays_side_by_side(fake_page, door_artifact) -> None:
    """On paper the card's title, left, and the right column's marked paragraph stand side by side: the
    paragraph starts right of the card and above the card's end. The boxes are Chromium's print book,
    recorded in the state columns-print."""
    door.open_recorded(fake_page, "columns-print", door_artifact("columns-print"))
    (left_page, left), (right_page, right) = (fake_page.evaluate(PRINTED_AT, text) for text in ("Coverage", "Question"))
    _, below = fake_page.evaluate(PRINTED_AT, "See")  # The card body's link, the card's last line.

    assert left_page == right_page
    # The right column starts well right of the card's title: more than an inch right of where it starts
    # (the PDF's check read the box of the title's first letter, an inch to its right).
    assert right["left"] > left["left"] + 96
    assert right["bottom"] < below["bottom"]  # The paragraph stands higher on the page than the card's last line.


@pytest.mark.dom
def test_in_review_mode_the_columns_stand_one_below_the_other(fake_page, door_artifact) -> None:
    """The one review gutter left of the prose column holds every item's controls, so the columns stack
    there, as card groups do, and their review buttons never share a line. The boxes are Chromium's,
    recorded in the state columns-review."""
    taken, errors = _steps(fake_page, door_artifact, "columns-review", BOXES_NOW)
    reading, reviewing = taken[1], taken[2]

    assert _side_by_side(reading), reading
    assert _stacked(reviewing), reviewing
    assert errors == []


# A copy of the table in another part of the page, as the paged reader shows a table's rows on a further sheet, with
# widths of its own; then the table, out of the page, fits its columns again.
DROPPED = """async () => {
    const shell = document.querySelector("[data-chapter-body] [data-data-table]"), copy = shell.cloneNode(true);
    shell.after(copy);
    const widths = () => [...copy.querySelectorAll("colgroup > *")].map((column) => column.style.width);
    copy.querySelectorAll("colgroup > *").forEach((column) => { column.style.width = "123px"; });
    const place = document.createComment("");
    shell.replaceWith(place);
    const columns = [...shell.querySelectorAll("thead th[data-column-key]")].map((cell) => cell.dataset.columnKey);
    shell.dispatchEvent(new CustomEvent("obs-table-set-columns", {detail: {columns}}));
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const outside = widths();
    place.replaceWith(shell);
    shell.dispatchEvent(new CustomEvent("obs-table-set-columns", {detail: {columns}}));
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    return {columns: columns.length, outside, inside: widths()};
}"""


@pytest.mark.dom
def test_a_table_out_of_the_page_sets_no_widths_of_the_ones_a_reader_sees(fake_page, door_artifact) -> None:
    door.open_recorded(fake_page, "columns-scrolling", door_artifact("columns-scrolling"))
    found = fake_page.evaluate(DROPPED)
    assert found["columns"] and set(found["outside"]) == {"123px"}, found
    assert "123px" not in found["inside"], found
