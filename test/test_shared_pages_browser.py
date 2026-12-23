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

STATE = "shared-pages"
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
    await obsArtifact.activateChapter("home");
    return {next: await walk(1), previous: await walk(-1)};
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
    return {open: document.querySelector("[data-active-chapter]").dataset.chapter, stays: moved < 2,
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
    assert walk == {"next": ["one", "long", "six", "styled"], "previous": ["six", "long", "one", "home"]}


def test_the_contents_menu_reaches_each_short_chapter_at_its_heading() -> None:
    assert door.probed(STATE)["contents"] == {
        name: {"open": name, "heading": f"Chapter {name}", "inView": True, "sheets": 1} for name in SHORT}


def test_a_click_opens_a_neighbour_in_place_and_reviews_stay_with_the_open_chapter() -> None:
    assert door.probed(STATE)["click"] == {"open": "three", "stays": True, "reviewed": ["three"]}


def test_the_pdf_has_the_same_pages_and_its_contents_name_them() -> None:
    printed = door.probed(STATE)["print"]
    chapters = [sheet for sheet in printed["sheets"] if set(sheet) & set(titles([*SHORT, *LAST, "styled"]))]
    assert chapters == [titles(FIRST), titles(LAST), ["Chapter styled"]]
    assert [entry["chapter"] for entry in printed["contents"]] == [*SHORT, *SECOND, *LAST, "styled"]
    assert all(entry["page"] == entry["onPage"] for entry in printed["contents"]), printed["contents"]


def test_a_chapter_whose_figure_the_page_draws_stands_alone() -> None:
    """The equations fixture's two chapters look short until their curves are drawn, so they are never
    joined: Chromium's answer to the state equations-desktop names no shared sheet."""
    recording = door.recording_header("equations-desktop")
    assert recording["artifact"] == "test/fixtures/documents/equations.json"
    assert "sharedSheets" not in recording
