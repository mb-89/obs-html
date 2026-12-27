"""Short chapters share a page of the paged view and of the PDF (spec/artifact-ui.md, Short chapters
share a page; pages.js, sheetSharing).

Reader: whoever changes how the paged reader lays out chapters, its arrows or its page numbers.

The page is five chapters that fit one paper sheet together, one longer than a sheet, two more
short ones and one with a style class of its own. What it shows is layout, so Chromium's answers to
the probes below are recorded (test/browser/browser-door.md, Probes) and held by the door's contract.
"""
from artifacts import artifact_html
from browser import door
from documents import chapter, document, heading, paragraph
from test_property_editors_browser import EDITOR
from test_table_rows_one_line_browser import PIPE_TEXT, _cell, _pipe, _row

STATE = "shared-pages"
CONTROLS = "shared-controls"
SHORT = ["one", "two", "three", "four", "five"]
FIRST, SECOND, LAST = SHORT, ["long"], ["six", "seven"]


def _short(name: str, **options) -> dict:
    title = f"Chapter {name}"
    return chapter(name, title, heading(1, title), {**paragraph(f"The text of {name}."), "id": f"{name}-text"},
                   heading(2, "Detail"), paragraph("One more line."), **options)


def short_chapters() -> str:
    long = chapter("long", "Long", heading(1, "Long"), *[
        paragraph("A long chapter's paragraph, with enough words to take several lines of its sheet. " * 6)
        for _ in range(24)])
    return artifact_html(document(
        "Short chapters", *map(_short, FIRST), long, *map(_short, LAST),
        _short("styled", metadata={"cssclasses": ["special"]}), metadata={"obsHtml": {"layout": "paged"}}))


# Once the page numbers are known: each sheet with the chapters whose headings it holds.
SHEETS = """async () => {
    const numbered = () => /^Page/.test(document.querySelector(".paged-reader .paper-page-number")?.textContent);
    if (!numbered()) await new Promise((resolve) => document.addEventListener("obs-pages-layout",
        () => numbered() && resolve()));
    const result = [];
    for (const name of ["one", "long", "six", "styled"]) {
        await obsArtifact.activateChapter(name);
        await obsArtifact.whenChapterReady();
        result.push([...document.querySelectorAll(".paged-reader .paper-sheet")].map((sheet) => ({
            chapters: [...sheet.querySelectorAll("h1")].map((heading) => heading.textContent),
            page: sheet.querySelector(".paper-page-number").textContent,
        })));
    }
    return result;
}"""
# The chapter open after each step of the next arrow from Home to the end, then of the previous one back.
WALK = """async () => {
    const open = () => document.querySelector("[data-active-chapter]").dataset.chapter;
    const walk = async (step) => {
        const button = document.querySelector(`[data-step="${step}"]`), found = [];
        while (!button.disabled) {
            button.click();
            await obsArtifact.whenChapterReady();
            found.push(open());
        }
        return found;
    };
    await obsArtifact.activateChapter("styled");
    const labels = [...document.querySelectorAll("[data-step]")].map((button) => [button.title, button.getAttribute("aria-label")]);
    await obsArtifact.activateChapter("home");
    return {next: await walk(1), previous: await walk(-1), labels};
}"""
# Each short chapter opened by its link in the contents menu: whether its heading is in view.
CONTENTS = """async () => {
    const reader = document.querySelector("[data-chapter-scroll]"), found = {};
    for (const name of ["one", "two", "three", "four", "five"]) {
        await obsArtifact.activateChapter("long");
        document.querySelector(`[data-toc-link="${name}"]`).click();
        await obsArtifact.whenChapterReady();
        const heading = document.querySelector("[data-shared-open] h1");
        const box = heading.getBoundingClientRect(), frame = reader.getBoundingClientRect();
        found[name] = {open: document.querySelector("[data-active-chapter]").dataset.chapter,
            heading: heading.textContent, inView: box.top >= frame.top - 1 && box.bottom <= frame.bottom + 1,
            sheets: document.querySelectorAll(".paged-reader .paper-sheet").length};
    }
    return found;
}"""
# A click on a neighbour opens it where it stands; with the comments bar open, only the open
# chapter's items have review controls.
CLICK = """async () => {
    await obsArtifact.activateChapter("one");
    const top = () => document.querySelector('[data-shared-chapter="three"] h1').getBoundingClientRect().top;
    const before = top();
    document.querySelector('[data-shared-chapter="three"] p').click();
    await obsArtifact.whenChapterReady();
    const moved = Math.abs(top() - before);
    obsArtifact.openBar("comments", "right");
    const gutters = [...document.querySelectorAll("[data-review-gutter]")]
        .map((gutter) => gutter.closest("[data-shared-chapter]").dataset.sharedChapter);
    const opened = document.querySelector("[data-active-chapter]").dataset.chapter;
    // A search marks the open chapter alone, and its marks go when a neighbour opens.
    const marked = () => [...document.querySelectorAll("mark.search-highlight")]
        .map((mark) => mark.closest("[data-shared-chapter]").dataset.sharedChapter);
    await obsArtifact.activateSearchResult("three", obsQuery.compile("text"));
    const found = marked();
    document.querySelector('[data-shared-chapter="two"] p').click();
    await obsArtifact.whenChapterReady();
    return {open: opened, stays: moved < 2, marks: [found, marked()],
        reviewed: [...new Set(gutters)]};
}"""
# The print book's sheets, the place each contents entry links to and the page number beside it.
PRINT = """() => {
    window.dispatchEvent(new Event("beforeprint"));
    const book = document.querySelector(".print-book");
    const result = {
        sheets: [...book.querySelectorAll(".paper-sheet")]
            .map((sheet) => [...sheet.querySelectorAll("h1")].map((heading) => heading.textContent)),
        contents: [...book.querySelectorAll("[data-contents-chapter]")].map((number) => {
            const target = document.getElementById(number.closest("a").getAttribute("href").slice(1));
            const sheet = target.closest(".paper-sheet");
            return {chapter: number.dataset.contentsChapter, page: number.textContent,
                onPage: String([...book.children].indexOf(sheet) + 1)};
        }),
    };
    window.dispatchEvent(new Event("afterprint"));
    return result;
}"""


def neighbour_controls() -> str:
    """A plain chapter and, on its sheet, one with a table row cut to one line and a field to fill; then a
    note in the contents that is no chapter to open."""
    return artifact_html(document(
        "Neighbours", _short("plain"),
        chapter("busy", "The busy chapter", heading(1, "Busy"), {**paragraph("Mark these words, not those."), "id": "busy-text"},
                _pipe("busy-table", _row("busy-head", _cell("Key", header=True), _cell("Meaning", header=True)),
                      _row("busy-row", _cell("long"), _cell(PIPE_TEXT))),
                heading(2, "Field"), EDITOR, metadata={"explanation": "As it was."}),
        _short("unlisted", metadata={"obs": {"document": False}}),
        metadata={"obsHtml": {"layout": "paged"}}))


# What each check below starts from: the plain chapter open, and beside it its neighbour with its row's disclosure.
FRESH = """
    const open = () => document.querySelector("[data-active-chapter]").dataset.chapter;
    const until = async (found) => {
        for (let wait = 0; wait < 120 && !found(); wait += 1) await new Promise((resolve) => requestAnimationFrame(resolve));
        return found();
    };
    const sheets = () => document.querySelectorAll(".paged-reader .paper-sheet").length;
    const beside = () => document.querySelector('[data-shared-copy][data-shared-chapter="busy"]');
    await obsArtifact.activateChapter("plain");
    await obsArtifact.whenChapterReady();
    await until(() => beside()?.querySelector("[data-pipe-row-toggle] svg, [data-pipe-row-toggle] *"));
"""
# A click on the glyph of a row's disclosure in the neighbour, and the chapters on the sheet.
GLYPH = "async () => {" + FRESH + """
    const toggle = beside().querySelector("[data-pipe-row-toggle]");
    (toggle.querySelector("svg, *") || toggle).dispatchEvent(new MouseEvent("click", {bubbles: true, cancelable: true}));
    await until(() => document.querySelector('[data-shared-open] tr[data-pipe-row-open]'));
    return {open: open(), sheets: sheets(), rows: document.querySelectorAll("[data-shared-open] tr[data-pipe-row-open]").length,
        chapters: [...document.querySelectorAll("[data-shared-chapter]")].map((each) => each.dataset.sharedChapter)};
}"""
# A field entered in the neighbour: the field that then has the focus.
FIELD = "async () => {" + FRESH + """
    beside().querySelector("textarea").focus();
    await until(() => document.activeElement.closest("[data-shared-open]"));
    return {open: open(), sheets: sheets(), field: document.activeElement.matches("[data-shared-open] [data-property-editor]"),
        value: document.activeElement.value};
}"""
# Words marked in the neighbour: what is marked once the chapter is open, and whether it can be commented.
MARK = "async () => {" + FRESH + """
    obsArtifact.openBar("comments", "right");
    let settling = 6;  // The bar narrows the sheet, which is laid out anew.
    await until(() => --settling < 0 && beside());
    const words = [...beside().querySelectorAll("p")].find((each) => each.textContent.startsWith("Mark")).firstChild;
    getSelection().setBaseAndExtent(words, 5, words, 16);
    await until(() => open() === "busy" && !getSelection().isCollapsed);
    const add = document.querySelector("[data-comment-add]");
    await until(() => !add.disabled);
    return {open: open(), marked: String(getSelection()), sheets: sheets(), disabled: add.disabled};
}"""


def _numbered(target, slug: str, **context):
    """The state's artifact at the chapter ``slug``, its pages numbered, in a context of its own."""
    page = target.context.browser.new_context(**{"viewport": target.viewport_size, **context}).new_page()
    page.goto(target.url.split("#")[0] + f"#{slug}")
    page.wait_for_function("""() => /^Page/.test(document.querySelector(".paged-reader .paper-page-number")?.textContent || "")""")
    page.evaluate(door.SETTLED)
    return page


# How far below the reader's top the open chapter begins, and what the window around it says of it.
PLACE = """() => {
    const reader = document.querySelector("[data-chapter-scroll]").getBoundingClientRect();
    const heading = [...document.querySelectorAll("[data-active-chapter] h1")]
        .find((each) => !each.closest("[data-shared-copy]") && each.getClientRects().length);
    return {top: Math.round((heading.closest("[data-shared-open]") || heading).getBoundingClientRect().top - reader.top),
        heading: heading.textContent, header: document.querySelector(".paged-reader .paper-header span + span")?.textContent ?? null,
        breadcrumb: document.querySelector("[data-top-band-path]").textContent.trim(), hash: location.hash};
}"""


def arriving(target, _argument) -> dict:
    """In a low window, where a chapter in the middle of its sheet can stand at the top: a link to it, then
    its pages switched off and on again."""
    page = _numbered(target, "three", viewport={"width": 1280, "height": 400})
    found = {"arrived": page.evaluate(PLACE)}
    for act, paged in (("unpaged", "false"), ("paged", "true")):
        page.evaluate(f"() => obsPages.setPaged({paged})")
        page.evaluate(door.SETTLED)
        found[act] = page.evaluate(PLACE)
    page.context.close()
    return found


def entering(target, _argument) -> dict:
    """Enter on the row arrow of the neighbour, then on the same again; then a comment on its text."""
    page = _numbered(target, "plain")
    before = page.evaluate(PLACE)
    page.locator("[data-shared-copy] [data-pipe-row-toggle]:visible").focus()
    held = "() => [document.activeElement.matches('[data-pipe-row-toggle]'), document.querySelectorAll('tr[data-pipe-row-open]').length]"
    found = {}
    for act in ("opened", "closed"):
        page.keyboard.press("Enter")
        page.evaluate(door.SETTLED)
        found[act] = page.evaluate(held)
    found |= {"before": before, "after": page.evaluate(PLACE)}
    page.evaluate("() => { obsArtifact.activateChapter('plain'); obsArtifact.openBar('comments', 'right'); }")
    page.evaluate(door.SETTLED)
    page.locator("[data-shared-copy] p", has_text="Mark these").click(click_count=3)
    page.evaluate(door.SETTLED)
    page.locator("[data-comment-add]").click()
    page.evaluate(door.SETTLED)
    found["comment"] = page.evaluate("""() => {
        const {chapter, node, quote} = obsComments.data.annotations.at(-1).target;
        return {chapter, node, quote: quote.trim()};
    }""")
    page.context.close()
    return found


def tap(target, _argument) -> dict:
    """On a phone's screen: the open chapter after a finger touches the neighbour, as at the start of a scroll,
    after it taps the row's disclosure there, and after the reader goes back."""
    context = target.context.browser.new_context(viewport=target.viewport_size, has_touch=True)
    try:
        page = context.new_page()
        page.goto(target.url.split("#")[0] + "#plain")
        toggle = page.locator('[data-shared-copy][data-shared-chapter="busy"] [data-pipe-row-toggle]:visible')
        toggle.wait_for()
        chapter_open = lambda: page.evaluate("() => document.querySelector('[data-active-chapter]').dataset.chapter")
        toggle.dispatch_event("pointerdown", {"pointerType": "touch", "bubbles": True})
        found = {"touched": chapter_open()}
        toggle.tap()
        page.evaluate(door.SETTLED)
        found |= {"tapped": chapter_open(), "rows": page.locator("tr[data-pipe-row-open]").count()}
        page.go_back()
        page.evaluate(door.SETTLED)
        return found | {"back": chapter_open()}
    finally:
        context.close()


def titles(names: list[str]) -> list[str]:
    return ["Long" if name == "long" else f"Chapter {name}" for name in names]


def test_short_chapters_share_a_page_and_a_long_one_stands_alone() -> None:
    first, long, last, styled = door.probed(STATE)["sheets"]
    assert [sheet["chapters"] for sheet in first] == [titles(FIRST)]
    assert len(long) > 1 and [title for sheet in long for title in sheet["chapters"]] == ["Long"]
    assert [sheet["chapters"] for sheet in last] == [titles(LAST)]
    assert [sheet["chapters"] for sheet in styled] == [["Chapter styled"]]  # A style class of its own.
    pages = [int(sheet["page"].split()[1]) for sheet in [*first, *long, *last, *styled]]
    assert pages == list(range(pages[0], pages[0] + len(pages)))
    assert door.page_errors(STATE) == []


def test_the_arrows_turn_whole_pages() -> None:
    walk = door.probed(STATE)["walk"]
    # An arrow that can pass over chapters says so: a shared page comes before the last chapter, none after it.
    assert walk.pop("labels") == [["Previous page"] * 2, ["Next chapter"] * 2]
    assert walk == {"next": ["one", "long", "six", "styled"], "previous": ["six", "long", "one", "home"]}


def test_the_contents_menu_reaches_each_short_chapter_at_its_heading() -> None:
    assert door.probed(STATE)["contents"] == {
        name: {"open": name, "heading": f"Chapter {name}", "inView": True, "sheets": 1} for name in SHORT}


def test_a_click_opens_a_neighbour_in_place_and_reviews_stay_with_the_open_chapter() -> None:
    assert door.probed(STATE)["click"] == {
        "open": "three", "stays": True, "reviewed": ["three"], "marks": [["three"], []]}


def test_the_pdf_has_the_same_pages_and_its_contents_name_them() -> None:
    printed = door.probed(STATE)["print"]
    chapters = [sheet for sheet in printed["sheets"] if set(sheet) & set(titles([*SHORT, *LAST, "styled"]))]
    assert chapters == [titles(FIRST), titles(LAST), ["Chapter styled"]]
    assert [entry["chapter"] for entry in printed["contents"]] == [*SHORT, *SECOND, *LAST, "styled"]
    assert all(entry["page"] == entry["onPage"] for entry in printed["contents"]), printed["contents"]


def test_a_chapter_whose_figure_the_page_draws_stands_alone() -> None:
    """The equations fixture's two chapters look short until their curves are drawn, so they are never
    joined: Chromium's answer to the state equations-desktop names no shared sheet."""
    recording = door.load_recording("equations-desktop")
    assert recording["artifact"] == "test/fixtures/documents/equations.json"
    assert "sharedSheets" not in recording


def test_a_control_of_a_neighbour_acts_in_its_chapter() -> None:
    """Of every block kind: test_neighbour_blocks_browser.py. A note that no reader can open shares no sheet."""
    assert door.probed(CONTROLS)["glyph"] == {"open": "busy", "sheets": 1, "rows": 1, "chapters": ["plain", "busy"]}
    assert door.probed(CONTROLS)["field"] == {"open": "busy", "sheets": 1, "field": True, "value": "As it was."}
    assert door.page_errors(CONTROLS) == []


def test_a_finger_opens_a_neighbour_by_a_tap_and_not_by_a_scroll() -> None:
    assert door.probed(CONTROLS)["tap"] == {"touched": "plain", "tapped": "busy", "rows": 1, "back": "plain"}


def test_the_window_names_the_chapter_that_a_key_opened_and_the_focus_stays_on_its_control() -> None:
    found = door.probed(CONTROLS)["entering"]
    assert (found["opened"], found["closed"]) == ([True, 1], [True, 0])
    assert (found["before"]["header"], found["after"]["header"]) == ("", "The busy chapter")
    assert (found["before"]["hash"], found["after"]["hash"]) == ("#plain", "#busy")
    assert found["before"]["breadcrumb"].endswith("Chapter plain")
    assert found["after"]["breadcrumb"].endswith("The busy chapter")


def test_a_comment_on_a_neighbours_text_is_the_neighbours() -> None:
    assert door.probed(CONTROLS)["entering"]["comment"] == {
        "chapter": "busy", "node": "busy-text", "quote": "Mark these words, not those."}


def test_a_chapter_in_the_middle_of_its_sheet_stands_at_the_top_when_a_link_opens_it() -> None:
    """When its neighbours come with the page numbers, and when the pages are switched off and on."""
    for act, found in door.probed(STATE)["arriving"].items():
        assert (found["heading"], found["hash"]) == ("Chapter three", "#three"), act
        # At the reader's top, or below the head of a sheet, where it stood alone before its neighbours came.
        assert -1 <= found["top"] <= 92, (act, found)


def test_text_marked_in_a_neighbour_can_be_commented() -> None:
    assert door.probed(CONTROLS)["mark"] == {"open": "busy", "marked": "these words", "sheets": 1, "disabled": False}
