"""The faults the feature fixture's card group found, each at the widths it
showed at, and the Home chooser's close on a click on the menu or a docked bar.

Reader: whoever changes the card group's width, the review gutter or the breadcrumb choosers.

The design owners are spec/artifact-ui.md (card groups: within the reader and clear of the chapter
controls; Comments: the review gutter; Reading shell: the breadcrumb choosers). The artifact is the
feature fixture (test/fixtures/build_documents.py, features), whose last chapter, references, ends
with the card group. The checks apply the covered-control sweep's rule (test/browser/control-coverage.js),
which found these faults first, to that chapter alone in the continuous view, on the fake browser
(test/browser/browser-door.md): each control of a check's kind is scrolled to the centre, and what
lies on top at its centre is Chromium's hit test, recorded in the states features-cover-*. The
headings' left edges read the states features-edges-*.
"""
import pytest

from browser import door

CARDS = "references"


# A control scrolled to the centre of its scroller, and what lies on top at its centre: null where it
# is the control, one of its descendants or its label (control-coverage.js's rule), else the fault
# [control, covering] as the sweep names them.
COVERED = """([selector, nth]) => {
    const name = (element) => {
        const text = (element.getAttribute("aria-label") || element.getAttribute("title") ||
            element.textContent || element.getAttribute("placeholder") || "").trim().replace(/\\s+/g, " ").slice(0, 40);
        const kind = element.tagName.toLowerCase() + (element.classList[0] ? `.${element.classList[0]}` : "");
        return text ? `${kind} "${text}"` : kind;
    };
    const control = document.querySelectorAll(selector)[nth];
    const box = control.getBoundingClientRect();
    const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    const fine = hit && (hit === control || control.contains(hit) || hit.closest("label")?.contains(control));
    return fine ? null : [name(control), hit ? name(hit) : "nothing"];
}"""


def faults(fake_page, door_artifact, case: str) -> list[tuple[str, str]]:
    """Each control the state features-cover-<case> scrolls to the centre that something covers there,
    and what covers it: the card group's chapter in the continuous view, with the case's bar, at its
    width; what lies on top is Chromium's hit test, recorded after each scroll (hit: true)."""
    state = f"features-cover-{case}"
    steps = door.states()[state]["steps"]
    found: list[tuple[str, str]] = []
    errors: list[str] = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))

    def read(index: int) -> None:
        step = steps[index]
        if step.get("hit"):
            fault = fake_page.evaluate(COVERED, [step["scroll"], step["nth"]])
            if fault:
                found.append(tuple(fault))

    door.open_state(fake_page, state, door_artifact(state), door.load_recording(state), after_step=read)
    assert errors == []
    return found


@pytest.mark.dom
@pytest.mark.parametrize("width", [1100, 1600])
def test_cards_side_by_side_in_review_mode_keep_their_review_buttons_apart(fake_page, door_artifact, width: int) -> None:
    found = faults(fake_page, door_artifact, f"review-{width}")
    assert [fault for fault in found if fault[0].startswith("button.review-action")] == [], found


@pytest.mark.dom
@pytest.mark.parametrize("width", [360, 700])
def test_a_card_metric_at_the_document_end_is_clear_of_the_next_chapter_arrow(fake_page, door_artifact, width: int) -> None:
    found = faults(fake_page, door_artifact, f"metric-{width}")
    assert [fault for fault in found if fault[0].startswith("a.record-metric-value")] == [], found


@pytest.mark.dom
def test_a_card_quantity_link_scrolls_into_view_with_the_filter_bar_docked_aside(fake_page, door_artifact) -> None:
    found = faults(fake_page, door_artifact, "link-left") + faults(fake_page, door_artifact, "link-right")
    assert [fault for fault in found if fault[0].startswith("a.internal-link")] == [], found


CHOOSER = ".chapter-breadcrumb-chooser"
# The browser door's state the chooser's logic test opens: the feature fixture at 1100 by 800, its card
# group's chapter opened (test/browser/expectations.yaml), as a top-level page.
STATE = "features-cards-desktop"


@pytest.mark.dom
def test_the_home_chooser_closes_on_a_click_on_the_menu_or_a_docked_bar(door_artifact, fake_page) -> None:
    """At Home, Enter on Home opens its chooser; a click on the menu button, on a menu row's dock
    direction or inside a docked bar closes it, as a click anywhere outside the breadcrumbs does.
    The fixture opens in screens, which have no Home (artifact-ui.md, Screens): shown as pages."""
    page, errors = fake_page, []
    page.on("pageerror", lambda error: errors.append(str(error)))
    door.open_recorded(page, STATE, door_artifact(STATE), through=0)
    page.evaluate("() => { obsPages.setPaged(true); obsArtifact.activateChapter('home'); }")
    home = page.locator(".chapter-home-link")
    chooser = page.locator(f"{CHOOSER}[open]")

    def open_chooser() -> None:
        home.focus()
        page.keyboard.press("Enter")
        assert chooser.count() == 1, "Enter on Home at Home opens the top-level chooser"

    open_chooser()
    page.locator("[data-menu-button]").first.click()
    assert chooser.count() == 0, "a click on the menu button closes the chooser"
    open_chooser()
    page.locator('[data-dock-bar="toc"][data-dock-direction="right"]').first.click()
    assert chooser.count() == 0, "a click on a menu row's dock direction closes the chooser"
    page.locator("[data-menu-button]").first.click()  # The menu, which overlays the bar's top, closes.
    open_chooser()
    page.locator("[data-toc-action]").first.click()
    assert chooser.count() == 0, "a click inside a docked bar closes the chooser"
    page.evaluate("() => { obsArtifact.closeBar('toc'); obsPages.setPaged(false); }")
    assert errors == []


# The left edge of each heading's text below the chapter title and of the body text beside it:
# paragraphs, lists and tables that are a chapter's or a heading section's own blocks.
EDGES = """() => {
    const body = document.querySelector('[data-chapter="prose"] .chapter-body');
    const own = ':is(.chapter-body, .heading-section-body) >';
    const left = (element) => Math.round(element.getBoundingClientRect().left * 10) / 10;
    const headings = [...body.querySelectorAll('h2, h3, h4, h5, h6')].map((heading) => {
        const range = document.createRange();
        range.selectNodeContents(heading);
        return [heading.tagName + ' ' + heading.textContent.trim(), Math.round(range.getBoundingClientRect().left * 10) / 10];
    });
    const blocks = [...body.querySelectorAll(`${own} p, ${own} ul, ${own} ol, ${own} table`)]
        .map((block) => [block.tagName + ' ' + block.textContent.trim().slice(0, 20), left(block)]);
    return {headings, blocks};
}"""


@pytest.mark.dom
@pytest.mark.parametrize("layout", ["screens", "scrolling"])
@pytest.mark.parametrize("width", [390, 1100])
def test_a_headings_text_starts_at_the_left_edge_of_the_body_under_it(fake_page, door_artifact, layout: str,
                                                                      width: int) -> None:
    """A heading's text and the paragraphs, lists and tables under it share one left edge, in the
    screens and the scrolling layout (artifact-ui.md, Content sections), so no text reads as if it
    belonged to no heading. The layout is the root's screens-mode class (pages.js, reader-startup.js),
    the only switch the stylesheets read; the feature fixture opens in screens. The state
    features-edges-<layout>-<width> takes that switch and opens prose; the blocks' boxes and the
    headings' text rects are Chromium's."""
    state = f"features-edges-{layout}-{width}"
    errors: list[str] = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    door.open_recorded(fake_page, state, door_artifact(state))
    edges = fake_page.evaluate(EDGES)
    assert {name.split()[0] for name, _ in edges["headings"]} >= {"H2"}, edges
    assert {name.split()[0] for name, _ in edges["blocks"]} >= {"P", "OL", "UL"}, edges
    body = {left for _, left in edges["blocks"]}
    assert len(body) == 1, edges
    assert [(name, left) for name, left in edges["headings"] if abs(left - next(iter(body))) > 0.5] == [], edges
    assert errors == []
