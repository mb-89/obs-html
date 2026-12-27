"""What a reader has under their hands stays while the pages are numbered (spec/artifact-ui.md, Short
chapters share a page; pages.js, arrange and atWork).

Reader: whoever changes when the paged reader lays its sheets out again.

Every edit has the pages measured anew, which takes a while in a Document of many chapters. Each check below
makes an edit, holds the measuring (HOLD), does the next thing with a real mouse, keyboard or finger, lets the
numbers come, and tells what is left.
Chromium answers them in the recorder (test/browser/browser-door.md, Probes).
"""
import base64
import copy

import pytest

from artifacts import artifact_html
from browser import door
from documents import chapter, document, heading, node, paragraph
from live_viewer import tracker
from test_file_offers_browser import BUILD
from test_local_themes import fixture_choice
from test_property_editors_browser import EDITOR
from test_table_rows_one_line_browser import PIPE_TEXT, _cell, _pipe, _row

STATE = "sheet-at-work"
TABLE = {"obs": {"records": "note"}, "views": [{"type": "table", "order": ["title"]}]}
MARKED = "Mark these words, not those."
LINES = "A paragraph of a chapter of more than one sheet, with words for several lines of it. " * 5


HEIGHTS = {"tall": 560, "high": 560, "small": 60, "little": 60}  # In pixels; a sheet has room for some 970.


def _drawn(name: str) -> str:
    size = f'width="300" height="{HEIGHTS[name]}"'
    return base64.b64encode(f'<svg xmlns="http://www.w3.org/2000/svg" {size}><title>{name}</title><rect {size}/></svg>'
                            .encode()).decode()


def _picture(name: str) -> dict:
    image = node("image", mediaType="image/svg+xml", data=_drawn(name))
    return {"type": "figures", "attrs": {"kind": "image", "caption": [paragraph(f"The picture {name}.")], "blockId": ""},
            "children": [image]}


def _rows(name: str) -> dict:
    return _pipe(f"{name}-table", _row(f"{name}-head", _cell("Key", header=True), _cell("Meaning", header=True)),
                 _row(f"{name}-row", _cell("long"), _cell(PIPE_TEXT)))


def _edited(name: str, *more: dict) -> dict:
    return chapter(name, name.title(), heading(1, name.title()), EDITOR, *more,
                   metadata={"explanation": "Before.", "title": name.title()})


def _busy(name: str, *more: dict) -> dict:
    """A chapter with a field, a text to mark, a picture and a table with a menu, then ``more``."""
    title = name.title()
    return chapter(name, title, heading(1, title), EDITOR, {**paragraph(MARKED), "id": f"{name}-text"}, _picture("little"),
                   node("bases", source="", spec={"filters": f'title == "{title}"',
                                                  "views": [{"type": "table", "order": ["title"]}]}),
                   *more, metadata={"explanation": "Before.", "title": title})


def _short(name: str) -> dict:
    return chapter(name, name.title(), heading(1, name.title()), paragraph("Beside the table."))


def edited_chapters() -> str:
    """Two chapters on one sheet, a field in each; one of two sheets; one between two plain ones on their sheet."""
    return artifact_html(document(
        "At work",
        _edited("first", {**paragraph(MARKED), "id": "first-text"}),
        _edited("second", _rows("second")),
        _busy("long", *(paragraph(LINES) for _ in range(12))),
        _short("before"),
        _busy("table"),
        _short("end"),
        records=tuple({"id": name, "type": "note", "path": f"{name}.md",
                       "fields": {"explanation": "Before.", "title": name.title()}}
                      for name in ("first", "second", "long", "table")),
        metadata={"obsHtml": {"layout": "paged"}}), style_choice=fixture_choice())


def pictures() -> str:
    """Two chapters whose pictures fill more than half a sheet each, and two whose pictures are small. The file
    keeps the pictures in its source archive, so the page has none of their sizes when it starts."""
    built = document("Pictures", *(chapter(name, name.title(), heading(1, name.title()), _picture(name)) for name in HEIGHTS),
                     metadata={"obsHtml": {"layout": "paged"}})
    built["sourceArchive"] = {
        "files": [{"path": f"{name}.svg", "data": _drawn(name)} for name in HEIGHTS],
        "build": copy.deepcopy(BUILD)}
    return artifact_html(built)


NUMBERED = """() => /^Page/.test(document.querySelector(".paged-reader .paper-page-number")?.textContent || "")"""
# The measuring stops before its last chapter, once the one before it was measured, until LET: a long
# Document has it take its time.
HOLD = """() => {
    const startup = globalThis.obsStartup;
    const held = new Promise((resolve) => { globalThis.letNumbersCome = resolve; });
    let measured = "";
    const note = (records) => records.forEach((record) => record.addedNodes.forEach((sheet) => {
        measured = [...sheet.querySelectorAll("[data-shared-chapter]")].at(-1)?.dataset.sharedChapter || sheet.dataset.pageChapter;
    }));
    const observer = new MutationObserver(note);
    observer.observe(document.querySelector(".print-book"), {childList: true});
    globalThis.obsStartup = {...startup, yield: async () => {
        note(observer.takeRecords());
        if (measured === "table") {
            globalThis.numbersHeld = true;
            await held;
        }
        await startup.yield();
    }};
}"""
LET = "() => globalThis.letNumbersCome()"
FOUND = """() => {
    const active = document.activeElement, status = document.querySelector("[data-export-status]");
    return {open: document.querySelector("[data-active-chapter]").dataset.chapter,
        paged: document.documentElement.classList.contains("paged-mode"),
        failure: status?.hidden === false ? status.textContent : "",
        focus: active.closest("[data-shared-chapter]")?.dataset.sharedChapter || "",
        on: active.localName, value: active.value ?? null, marked: String(getSelection()).trim(),
        menus: document.querySelectorAll(".options-menu:popover-open").length,
        rows: document.querySelectorAll("tr[data-pipe-row-open]").length,
        sharing: [...document.querySelectorAll("[data-shared-chapter]")].map((each) => each.dataset.sharedChapter)};
}"""


def _field(slug: str) -> str:
    return f'textarea[data-property-note="{slug}"]'


def _opened(target, slug: str, hold: bool = True, **context):
    """The artifact at the chapter ``slug`` with its pages numbered, in a context of its own; what follows
    has them measured only up to HOLD, where it holds."""
    page = target.context.browser.new_context(viewport=target.viewport_size, **context).new_page()
    page.goto(target.url.split("#")[0] + f"#{slug}")
    page.wait_for_function(NUMBERED)
    if hold:
        page.evaluate(HOLD)
    page.evaluate(door.SETTLED)
    return page


def _edit(page, slug: str) -> None:
    """Edits the chapter's field and leaves it, so that the pages are being measured anew."""
    page.locator(_field(slug)).click()
    page.keyboard.press("End")
    page.keyboard.type("a")
    page.keyboard.press("Enter")
    page.wait_for_function("() => globalThis.numbersHeld")
    page.evaluate(door.SETTLED)


def _numbered(page, act=None) -> dict:
    """What is left once the pages are numbered, and ``act`` is done after it."""
    page.evaluate(door.SETTLED)
    page.evaluate(LET)
    page.wait_for_function(f"() => ({NUMBERED})() || !document.documentElement.classList.contains('paged-mode')")
    page.evaluate(door.SETTLED)
    if act:
        act()
        page.evaluate(door.SETTLED)
    found = page.evaluate(FOUND)
    page.context.close()
    return found


def typing(target, slug: str) -> dict:
    """Types in the field while the numbers come, and one letter more after."""
    page = _opened(target, slug)
    _edit(page, slug)
    page.locator(_field(slug)).click()
    page.keyboard.press("End")
    page.keyboard.type("b")
    return _numbered(page, lambda: page.keyboard.type("c"))


def marking(target, _argument) -> dict:
    page = _opened(target, "first")
    _edit(page, "first")
    page.locator("p", has_text="Mark these words").first.click(click_count=3)
    return _numbered(page)


def marking_home(target, _argument) -> dict:
    """Marks the title on Home, which is laid out anew when the numbers come."""
    page = _opened(target, "home")
    page.evaluate("() => document.dispatchEvent(new CustomEvent('obs-artifact-filter'))")
    page.wait_for_function("() => globalThis.numbersHeld")
    page.evaluate(door.SETTLED)
    page.locator(".paged-reader h1:visible").first.click(click_count=3)
    return _numbered(page)


def menu(target, _argument) -> dict:
    page = _opened(target, "table")
    _edit(page, "table")
    page.locator(".paged-reader .data-table-options-toggle").click()
    return _numbered(page)


def tabbing(target, _argument) -> dict:
    """Edits the first chapter's field and leaves it by Tab: the next stop is in its neighbour."""
    page = _opened(target, "first")
    page.locator(_field("first")).click()
    page.keyboard.press("End")
    page.keyboard.type("a")
    page.keyboard.press("Tab")
    while page.evaluate("() => document.activeElement.closest('[data-shared-chapter]')?.dataset.sharedChapter") == "first":
        page.keyboard.press("Tab")
    return _numbered(page)


def tapping(target, _argument) -> dict:
    """On a phone's screen: edits the first chapter's field, then taps a row's arrow in its neighbour, once."""
    page = _opened(target, "first", has_touch=True)
    toggle = page.locator('[data-shared-copy] [data-pipe-row-toggle]:visible')
    page.locator(_field("first")).tap()
    page.keyboard.type("a")
    toggle.tap()
    return _numbered(page)


# What lays the sheets out anew, or could: each waits until all that follows from it is done.
EVENTS = {
    "an edit elsewhere": "() => obsArtifact.commitProperty('second', 'explanation', `Edited ${performance.now()}`)",
    "a filter": "() => obsArtifact.setFilter(obsQuery.compile('explanation:Before'))",
    "no filter": "() => obsArtifact.setFilter(obsQuery.compile(''))",
    "a theme": "() => { document.documentElement.dataset.style = document.documentElement.dataset.style === 'contrast' ? '' : 'contrast'; }",
    "another count of sheets": """() => {
        const larger = document.getElementById("larger-text");
        if (larger) larger.remove();
        else document.head.insertAdjacentHTML("beforeend", "<style id='larger-text'>.paper-content p { font-size: 30px !important; }</style>");
        document.dispatchEvent(new CustomEvent("obs-artifact-filter"));
    }""",
    "a picture": """() => new Promise((resolve) => {
        const image = document.querySelector(".paged-reader .obs-figure > img");
        image.addEventListener("load", resolve, {once: true});
        image.src = image.src;
    })""",
    "a print": "() => ['beforeprint', 'afterprint'].forEach((name) => window.dispatchEvent(new Event(name)))",
    "the comments bar": """() => (obsArtifact.isBarOpen("comments") ? obsArtifact.closeBar("comments")
        : obsArtifact.openBar("comments", "right"))""",
    "a smaller window": (1100, 1200),
    "a wider window": (1280, 1300),
}
# These take the focus or the pointer to a bar themselves, so nobody drags or presses meanwhile, and what
# was typed stays where it is.
FROM_A_BAR = {"a filter", "no filter", "the comments bar"}


def matrix(target, slug: str) -> dict:
    """For each event and each state of the chapter ``slug``: what the reader finds after the event, and
    with ``wanted`` what they would without it."""
    page = _opened(target, slug, hold=False)
    text = page.locator(".paged-reader p", has_text=MARKED).first
    field = page.locator(_field(slug))
    toggle = page.locator(".paged-reader .data-table-options-toggle").first

    def happen(event) -> None:
        if isinstance(event, tuple):
            page.set_viewport_size({"width": event[0], "height": event[1]})
        else:
            page.evaluate(event)
        page.evaluate(door.SETTLED)
        page.wait_for_function(NUMBERED)
        page.evaluate(door.SETTLED)

    def done() -> None:
        """All that waited for the reader has happened."""
        page.mouse.click(3, 3)
        page.evaluate("() => { getSelection().removeAllRanges(); document.activeElement.blur(); }")
        page.wait_for_function(NUMBERED)
        page.evaluate(door.SETTLED)

    def ends() -> tuple[float, float, float]:
        text.scroll_into_view_if_needed()
        box = text.evaluate("""(each) => { const range = document.createRange(); range.selectNodeContents(each);
            const box = range.getBoundingClientRect(); return [box.x + 1, box.right - 1, box.y + box.height / 2]; }""")
        return box[0], box[1], box[2]

    def typing(event) -> list:
        field.click()
        page.keyboard.press("End")
        page.keyboard.type("b")
        happen(event)
        if event in [EVENTS[name] for name in FROM_A_BAR]:  # The next key is the bar's.
            return ["textarea", field.input_value()[-1:] + "c"]
        page.keyboard.type("c")
        return page.evaluate("() => [document.activeElement.localName, (document.activeElement.value || '').slice(-2)]")

    def marked(event) -> list:
        text.click(click_count=3)
        happen(event)
        return page.evaluate("() => String(getSelection()).trim()")

    def dragging(event) -> list:
        left, right, middle = ends()
        page.mouse.move(left, middle)
        page.mouse.down()
        page.mouse.move((left + right) / 2, middle, steps=3)
        happen(event)
        left, right, middle = ends()
        page.mouse.move(right, middle, steps=3)
        page.mouse.up()
        return page.evaluate("() => String(getSelection()).trim()")

    def menu(event) -> int:
        toggle.click()
        happen(event)
        found = page.locator(".options-menu:popover-open").count()
        page.keyboard.press("Escape")
        return found

    def pressing(event) -> int:
        toggle.scroll_into_view_if_needed()
        toggle.hover()
        page.mouse.down()
        happen(event)
        # The hand is still: a mouse that moves with its button down drags the table's column. Only where the
        # button went from under it does it follow.
        if not toggle.evaluate("(each) => each.matches(':hover')"):
            toggle.hover()
        page.mouse.up()
        found = page.locator(".options-menu:popover-open").count()
        page.keyboard.press("Escape")
        return found

    def focused(event) -> bool:
        toggle.focus()
        happen(event)
        return page.evaluate("() => document.activeElement.matches('.data-table-options-toggle')")

    states = {"typing": (typing, ["textarea", "bc"]), "marked text": (marked, MARKED), "a drag": (dragging, MARKED),
              "an open menu": (menu, 1), "a press": (pressing, 1), "the focus": (focused, True)}
    found, sheets = {}, {}
    page.evaluate("""() => {
        globalThis.layouts = 0;
        document.addEventListener("obs-pages-layout", () => { globalThis.layouts += 1; });
    }""")
    for name, event in EVENTS.items():
        page.evaluate("() => { globalThis.layouts = 0; }")
        happen(event)
        if not page.evaluate("() => globalThis.layouts") and name != "the comments bar":  # It lies beside the sheets.
            found[name] = "laid nothing out"
        sheets[name] = page.locator(".paged-reader .paper-sheet").count()
        happen(event)
        done()
        for state, (act, wanted) in states.items():
            if name in FROM_A_BAR and state in ("a drag", "a press"):
                continue
            left = act(event)
            done()
            found[f"{name}, {state}"] = "kept" if left == wanted else f"{left!r}, not {wanted!r}"
    found["paged"] = page.evaluate(FOUND)["paged"]
    found["sheets"] = sheets
    page.context.close()
    return found


def live_rows() -> str:
    """A chapter of more than one sheet with a live table."""
    built = tracker()
    built["manifest"]["metadata"]["obsHtml"] = {"layout": "paged"}
    live = next(each for each in built["chapters"] if each["id"] == "live")
    live["content"] += [{**paragraph(MARKED), "id": "live-text"}, *(paragraph(LINES) for _ in range(12))]
    return artifact_html(built)


def new_rows(target, _argument) -> dict:
    """Marks a text; then a live table has new rows, which nobody asked for now."""
    page = _opened(target, "live", hold=False)
    page.locator(".paged-reader p", has_text=MARKED).first.click(click_count=3)
    page.evaluate("() => document.dispatchEvent(new CustomEvent('obs-table-rows-change', {detail: {key: document.querySelector('.paged-reader [data-data-table]').dataset.dataTable}}))")
    page.evaluate(door.SETTLED)
    found = {**page.evaluate(FOUND), "sheets": page.locator(".paged-reader .paper-sheet").count()}
    page.context.close()
    return found


def waiting(target, then: str) -> dict:
    """Marks a text and has its chapter ``first`` need more than its sheet, a layout that waits; ``then`` the reader
    takes the mark away or opens the neighbour. The chapters on the sheet and the sheets, before and after."""
    page = _opened(target, "first", hold=False)
    page.locator(".paged-reader p", has_text=MARKED).first.click(click_count=3)
    page.evaluate("""() => {
        document.head.insertAdjacentHTML("beforeend",
            "<style>[id^=first-text], [data-node-id=first-text] { font-size: 180px !important; }</style>");
        document.dispatchEvent(new CustomEvent("obs-artifact-filter"));
    }""")
    page.wait_for_function(NUMBERED)
    page.evaluate(door.SETTLED)
    read = """() => {
        const slug = document.querySelector("[data-active-chapter]").dataset.chapter;
        return {open: slug, marked: String(getSelection()).trim(), wanted: obsPages.sharing(slug) || [slug],
            sheets: document.querySelectorAll(".paged-reader .paper-sheet").length,
            present: [...document.querySelectorAll("[data-shared-chapter]")].map((each) => each.dataset.sharedChapter)};
    }"""
    before = page.evaluate(read)
    if then == "neighbour":
        page.locator('[data-shared-copy][data-shared-chapter="second"] h1').click()
    else:
        page.mouse.click(3, 3)
        page.evaluate("() => getSelection().removeAllRanges()")
    page.evaluate(door.SETTLED)
    page.evaluate(door.SETTLED)
    after = page.evaluate(read)
    page.context.close()
    return {"before": before, "after": after}


def printed(target, _argument) -> dict:
    """The sheets the numbers count and those that the print has, each with its chapters."""
    page = target.context.new_page()
    page.goto(target.url)
    page.wait_for_function(NUMBERED)
    return page.evaluate("""() => {
        const total = Number(document.querySelector(".paged-reader .paper-page-number").textContent.split(" of ")[1]);
        const sharing = ["tall", "high", "small", "little"].map((slug) => obsPages.sharing(slug) || [slug]);
        window.dispatchEvent(new Event("beforeprint"));
        const sheets = [...document.querySelectorAll(".print-book > .paper-sheet")]
            .map((sheet) => [...sheet.querySelectorAll("h1")].map((each) => each.textContent));
        const over = [...document.querySelectorAll(".print-book .paper-content")]
            .filter((each) => each.scrollHeight > each.clientHeight + 1).length;
        window.dispatchEvent(new Event("afterprint"));
        return {total, sharing, printed: sheets.length, last: sheets.slice(-3), over};
    }""")


def _left(probe: str, **expected) -> None:
    found = door.probed(STATE)[probe]
    assert (found["paged"], found["failure"]) == (True, "")
    assert {name: found[name] for name in expected} == expected


def test_typing_goes_on_while_the_pages_are_numbered() -> None:
    _left("typing", open="first", focus="first", on="textarea", value="Before.abc", sharing=["first", "second"])


def test_typing_in_a_chapter_of_several_sheets_goes_on_too() -> None:
    _left("typing-long", open="long", on="textarea", value="Before.abc")


def test_marked_text_stays_marked_when_the_numbers_come() -> None:
    _left("marking", open="first", marked="Mark these words, not those.", sharing=["first", "second"])


def test_marked_text_on_home_stays_marked_when_the_numbers_come() -> None:
    _left("marking-home", open="home", marked="At work")


def test_an_open_menu_stays_open_when_the_numbers_come() -> None:
    _left("menu", open="table", menus=1, sharing=["before", "table", "end"])


def test_tab_goes_on_into_the_neighbour_after_an_edit() -> None:
    _left("tabbing", open="second", focus="second", on="textarea")


def test_the_first_tap_after_an_edit_acts() -> None:
    _left("tapping", open="second", rows=1)


@pytest.mark.parametrize("state", ["sheet-events-shared", "sheet-events-several"])
def test_nothing_under_the_readers_hands_is_lost_by_a_new_layout(state: str) -> None:
    """Each event that lays out anew against each state a reader can be in: on a shared sheet, and in a chapter
    of several sheets."""
    found = door.probed(state)["matrix"]
    assert found.pop("paged")
    sheets = found.pop("sheets")
    if state == "sheet-events-several":  # The event of that name does change it.
        assert sheets["another count of sheets"] > sheets["no filter"] > 1
    assert len(found) == 54 and {cell: left for cell, left in found.items() if left != "kept"} == {}


def test_the_print_has_the_pages_the_numbers_count_where_chapters_hold_pictures() -> None:
    found = door.probed("sheet-pictures")["printed"]
    assert found["sharing"] == [["tall"], ["high", "small"], ["high", "small"], ["little"]]
    assert (found["printed"], found["over"]) == (found["total"], 0)
    assert found["last"] == [["Tall"], ["High", "Small"], ["Little"]]


def test_marked_text_stays_marked_when_a_live_table_has_new_rows() -> None:
    found = door.probed("sheet-live-rows")["new-rows"]
    assert found["sheets"] > 1 and (found["marked"], found["failure"]) == (MARKED, "")


def test_a_layout_that_waited_comes_once_the_reader_is_done() -> None:
    found = door.probed("sheet-at-work")["waiting"]
    assert (found["before"]["marked"], found["before"]["present"]) == (MARKED, ["first", "second"])
    assert found["after"]["open"] == "first" and found["after"]["sheets"] > found["before"]["sheets"] == 1


def test_a_layout_that_waited_comes_when_the_reader_opens_the_neighbour() -> None:
    found = door.probed("sheet-at-work")["waiting-neighbour"]
    assert found["before"]["present"] == ["first", "second"]
    assert found["after"]["open"] == "second" and found["after"]["present"] == found["after"]["wanted"]
    assert "first" not in found["after"]["present"]


def test_no_check_heard_an_error() -> None:
    assert [error for state in door.states() if state.startswith("sheet-") for error in door.page_errors(state)] == []
