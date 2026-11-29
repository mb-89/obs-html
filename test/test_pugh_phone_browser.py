"""Decision figures on a phone: rows over columns, letters as keys, a chapter's sections as tabs
(pugh-figure.js; artifact-ui.md, Decision figures; obs input-model, Pugh decision figures).

Reader: whoever changes how a decision figure is laid out at a narrow width, or what its tabs hold.

The artifact is the phone deck (fixtures/phone-deck), built through the core once per run: a
chapter whose figure has three options and two ``##`` sections after it, and one of five
options. Every test opens it on the fake browser at recorded states of Chromium: phones in
Playwright's emulation (touch, a mobile viewport, a phone's device scale; conftest.py,
PHONE_CONTEXT) at 360, 390 and 1200 px, and a desktop reader at 1100 and 1200 px.
"""

import pytest

from browser import door
from conftest import ROOT

DECK = ROOT / "test" / "fixtures" / "phone-deck" / "manifest.md"
THREE, FIVE = "three--figure-1", "five--figure-1"
WIDTHS = (360, 390)
DESKTOP, PHONE = "pugh-solutions-desktop", "pugh-solutions-phone"
"""The browser door's states the logic tests open (test/browser/expectations.yaml): the deck at
desktop size and on a phone, each opening "three" and then "five"."""
STEPS = {"three": 1, "five": 2}
"""The step of either state that opens a chapter."""


def details(anchor: str) -> str:
    """Where a decision chapter's figure draws its tabs: the chapter's Details (artifact-ui.md, Decision figures)."""
    return f'[data-pugh-details="{anchor}"]'


def _steps(fake_page, door_artifact, state: str, read) -> list[str]:
    """Open the state on the fake browser with its recording, calling ``read(index)`` after each step
    once the chapter's decision figure has drawn; the page's errors."""
    errors: list[str] = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))

    def after(index: int) -> None:
        if index:
            fake_page.wait_for_selector("[data-active-chapter] [data-figure-kind='pugh'].figure-pugh-ready")
        read(index)

    door.open_state(fake_page, state, door_artifact(state), door.load_recording(state), after_step=after)
    return errors


def _recorded(fake_page, door_artifact, state: str, chapter: str):
    """The deck on the fake browser at its recorded state, with ``chapter`` open."""
    errors: list[str] = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    door.open_recorded(fake_page, state, door_artifact(state), through=STEPS[chapter])
    fake_page.evaluate(f"obsArtifact.activateChapter('{chapter}')")
    fake_page.wait_for_selector(f"#{chapter}--figure-1.figure-pugh-ready")
    return fake_page, errors


LAYOUT = """anchor => {
    const figure = document.getElementById(anchor), width = innerWidth;
    const parts = [figure, document.querySelector(`[data-pugh-details="${anchor}"]`)];
    const all = selector => parts.flatMap(part => [...part.querySelectorAll(selector)]);
    const shown = node => node.getClientRects().length > 0;
    const keys = all('button, input').filter(shown);
    const outside = keys.filter(key => { const box = key.getBoundingClientRect(); return box.left < -0.5 || box.right > width + 0.5; });
    const covered = keys.filter(key => {
        key.scrollIntoView({block: 'center', inline: 'nearest'});
        const box = key.getBoundingClientRect(), hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
        return !(hit && (hit === key || key.contains(hit)));
    });
    scrollTo(0, 0);
    const sideways = all('*').filter(node => node.scrollWidth > node.clientWidth + 1
        && ['auto', 'scroll'].includes(getComputedStyle(node).overflowX));
    const describe = node => node.dataset.pughMark || node.dataset.pughStep || node.dataset.pughTab || node.className || node.tagName;
    return {page: document.scrollingElement.scrollWidth, width, form: all('[data-pugh-form]')[0]?.dataset.pughForm,
            outside: outside.map(describe), covered: covered.map(describe), sideways: sideways.map(describe),
            mobile: matchMedia('(pointer: coarse)').matches && devicePixelRatio > 1,
            heads: all('[data-pugh-form] [data-pugh-head]').map(node => node.textContent.trim()),
            names: all('[data-pugh-form="rows"] .pugh-column-name').length,
            tabs: all('[data-pugh-tab]').map(tab => tab.querySelector('.tab-label').textContent),
            order: [...figure.querySelector('.pugh-figure-view').children].map(part => part.dataset.pughPart),
            details: [...parts[1].querySelector('.pugh-figure-view').children].slice(0, 1).map(part => part.dataset.pughPart),
            counts: all('[data-pugh-form="rows"] [data-pugh-texts] [data-pugh-count]').map(count =>
                `${count.closest('[data-pugh-texts]').dataset.pughTexts} ${count.dataset.pughCount} ${count.textContent.trim()}`),
            lines: all('.pugh-row-cells').map(cells =>
                new Set([...cells.children].map(cell => Math.round(cell.getBoundingClientRect().bottom))).size)};
}"""


# Whether the nth key of a decision figure and its Details is covered once it is scrolled to the
# centre: the name LAYOUT gives it where what lies at its centre is neither it nor inside it, else
# null (and null for a key not shown).
COVERED = """([selector, nth]) => {
    const key = document.querySelectorAll(selector)[nth];
    if (!key.getClientRects().length) return null;
    key.scrollIntoView({block: 'center', inline: 'nearest'});
    const box = key.getBoundingClientRect(), hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    return hit && (hit === key || key.contains(hit)) ? null
        : key.dataset.pughMark || key.dataset.pughStep || key.dataset.pughTab || key.className || key.tagName;
}"""


def _covered(fake_page, door_artifact, width: int, anchor: str) -> list[str]:
    """The keys of ``anchor``'s figure and Details that something covers once each is scrolled to the
    centre, read from the state pugh-phone-cover-<width>, whose scroll steps record, after each, the
    key's box and what Chromium's hit test finds at its centre."""
    state = f"pugh-phone-cover-{width}"
    keys = f':is(#{anchor}, [data-pugh-details="{anchor}"]) :is(button, input)'
    steps = door.states()[state]["steps"]
    covered: list[str] = []

    def read(index: int) -> None:
        step = steps[index]
        if step.get("hit") and step["scroll"] == keys:
            found = fake_page.evaluate(COVERED, [keys, step["nth"]])
            if found:
                covered.append(found)

    door.open_state(fake_page, state, door_artifact(state), door.load_recording(state), after_step=read)
    return covered


@pytest.mark.dom
@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("anchor", [THREE, FIVE])
def test_on_a_phone_the_matrix_is_rows_of_letters_and_nothing_scrolls_sideways(fake_page, door_artifact, width, anchor):
    """The boxes are Chromium's, recorded on an emulated phone in the state pugh-phone-<width>, which
    opens "three" (step 1) and then "five" (step 3); whether a key is covered once scrolled to the
    centre is read from the state pugh-phone-cover-<width>, which scrolls to each key in turn."""
    taken: dict[int, dict] = {}
    at = 1 if anchor == THREE else 3
    errors = _steps(fake_page, door_artifact, f"pugh-phone-{width}",
                    lambda index: taken.update({index: fake_page.evaluate(LAYOUT, anchor)}) if index == at else None)
    layout = {**taken[at], "covered": _covered(fake_page, door_artifact, width, anchor)}
    letters = ["A", "B", "C"] if anchor == THREE else ["A", "B", "C", "D", "E"]

    assert layout["mobile"]
    assert layout["form"] == "rows"
    assert layout["page"] <= layout["width"] == width
    assert layout["sideways"] == [] and layout["outside"] == [] and layout["covered"] == []
    # Every option is its letter: a head per option and criterion line, no option name in the rows.
    assert layout["heads"][:len(letters)] == letters and set(layout["heads"]) == set(letters)
    assert layout["names"] == 0
    # Up to five options, the stepper and the cells of each line share one line.
    assert layout["lines"] and set(layout["lines"]) == {1}
    # Potential solutions, then Details: the order and the Wins and Losses counts are the table's (artifact-ui.md,
    # Decision figures on a phone); a count counts the option's own texts and its arguments.
    assert layout["order"] == ["options"]
    assert layout["details"] == ["tabs"]
    assert layout["counts"] == ["wins B 2", "losses A 1", "losses C 2"] if anchor == THREE else layout["counts"]
    # Without sections after the figure, the figure has its four tabs only.
    assert anchor == THREE or layout["tabs"] == ["Matrix", "Checklist", "Sensitivity", "Pareto"]
    assert errors == []


# What a tab shows on a phone (artifact-ui.md, Decision figures on a phone): nothing scrolls sideways,
# and the Sensitivity grid is one block per option, its letter, then a line per criterion.
TAB = """anchor => {
    const panel = document.querySelector(`[data-pugh-details="${anchor}"] [role="tabpanel"]:not([hidden])`);
    const outside = [...panel.querySelectorAll('*')].filter(node => node.getClientRects().length
        && (node.getBoundingClientRect().left < -0.5 || node.getBoundingClientRect().right > innerWidth + 0.5));
    return {page: document.scrollingElement.scrollWidth, outside: outside.map(node => node.className.baseVal ?? node.className),
            sideways: [...panel.querySelectorAll('*')].filter(node => node.scrollWidth > node.clientWidth + 1
                && ['auto', 'scroll'].includes(getComputedStyle(node).overflowX)).length,
            grid: panel.querySelector('[data-pugh-grid]')?.dataset.pughGrid ?? null,
            blocks: [...panel.querySelectorAll('[data-pugh-block]')].map(block => [block.dataset.pughBlock,
                block.querySelector('[data-pugh-column]').textContent.trim().slice(0, 1), block.querySelectorAll('.pugh-grid-line').length]),
            lines: panel.querySelectorAll('polyline[data-pugh-line]').length};
}"""


@pytest.mark.dom
@pytest.mark.parametrize("width", WIDTHS)
def test_on_a_phone_the_sensitivity_grid_is_a_block_per_option_and_both_tabs_fit(fake_page, door_artifact, width):
    """The boxes are Chromium's, recorded on an emulated phone in the state pugh-phone-tabs-<width>,
    whose steps tap the Sensitivity tab, its first cell and the Pareto tab."""
    figure = fake_page.locator(details(FIVE))
    taken: dict[int, object] = {}

    def read(index: int) -> None:
        if index == 1:
            taken["criteria"] = figure.locator("[data-pugh-form] [data-pugh-criterion]").count()
        elif index == 2:
            taken["sensitivity"] = fake_page.evaluate(TAB, FIVE)
        elif index == 3:
            taken["ruling"] = figure.locator("[data-pugh-ruling-for]").count()
        elif index == 4:
            taken["pareto"] = fake_page.evaluate(TAB, FIVE)

    errors = _steps(fake_page, door_artifact, f"pugh-phone-tabs-{width}", read)
    criteria, sensitivity, ruling, pareto = (taken[key] for key in ("criteria", "sensitivity", "ruling", "pareto"))

    for tab in (sensitivity, pareto):
        assert tab["page"] <= width and tab["outside"] == [] and tab["sideways"] == 0
    blocks = sensitivity["blocks"]
    assert sensitivity["grid"] == "blocks" and len(blocks) == 4 and ruling == 1
    assert all(letter == head for letter, head, _ in blocks) and {lines for *_, lines in blocks} == {criteria}
    assert pareto["lines"] == 5
    assert errors == []


@pytest.mark.dom
def test_on_a_phone_a_mark_a_weight_and_a_pick_take_one_tap_each(fake_page, door_artifact):
    page, errors = _recorded(fake_page, door_artifact, PHONE, "three")
    figure, matrix = page.locator(f"#{THREE}"), page.locator(details(THREE))

    matrix.locator('[data-pugh-mark="C:readable"] .pugh-mark-button').tap()
    matrix.locator('[data-pugh-mark="C:readable"] [data-pugh-choice="2"]').tap()
    matrix.locator('[data-pugh-step="effort:+"]').tap()
    figure.locator('[data-pugh-pick="C"]').tap()
    state = page.evaluate("obsPugh.readerState()")[THREE]
    picked = page.evaluate("obsBless.verdicts()")
    radios = f"Object.fromEntries([...document.querySelectorAll('#{THREE} [data-pugh-pick]')].map(radio => [radio.value, radio.checked]))"
    shown = page.evaluate(radios)
    figure.locator('[data-pugh-pick="none"]').tap()
    none = (page.evaluate(f"obsBless.picked('{THREE}')"), page.evaluate(radios)["none"])
    figure.locator('[data-pugh-pick="none"]').tap()
    cleared = (page.evaluate(f"obsBless.picked('{THREE}')"), page.evaluate(radios))

    assert state["marks"] == {"C": {"readable": 2}} and state["weights"] == {"effort": 1.5}
    # The options list's radios, one per option and None of the above: the band's pick state (artifact-ui.md, Decision figures).
    assert picked["three"]["pick"] == {"figure": THREE, "option": "C"}
    assert shown == {"A": False, "B": False, "C": True, "none": False}
    assert none == ("none", True)
    # The active pick, chosen again, clears to pending; the winner's radio shows again, recording nothing.
    assert cleared == (None, {"A": False, "B": True, "C": False, "none": False})
    assert sorted(matrix.locator(".pugh-changed").evaluate_all("nodes => nodes.map(n => n.dataset.pughMark || n.dataset.pughWeight)")) \
        == ["C:readable", "effort"]
    assert errors == []


@pytest.mark.dom
@pytest.mark.parametrize("width", WIDTHS)
def test_a_chapters_sections_after_the_figure_are_its_tabs(fake_page, door_artifact, width):
    """The boxes are Chromium's, recorded on an emulated phone in the state pugh-phone-<width>, whose
    second step taps the tab "The record". The wide reader is the figure's redraw at a root font size
    that puts it above its rows width, as the fake gives a resize (RESIZED)."""
    figure = fake_page.locator(details(THREE))
    taken: dict[str, object] = {}
    below_js = """anchor => [...document.querySelector('[data-active-chapter] .chapter-body, .chapter-body').querySelectorAll('*')]
        .filter(node => !node.closest(`#${anchor}, [data-pugh-details="${anchor}"]`) && node.childElementCount === 0 && /record of earlier verdicts/.test(node.textContent))
        .length"""

    def read(index: int) -> None:
        if index == 1:
            taken["tabs"] = figure.locator("[data-pugh-tab]").evaluate_all(
                "tabs => tabs.map(tab => tab.querySelector('.tab-label').textContent)")
            taken["below"] = fake_page.evaluate(below_js, THREE)
        elif index == 2:
            taken["shown"] = figure.locator('[role="tabpanel"]:not([hidden])').inner_text()
            taken["layout"] = fake_page.evaluate(LAYOUT, THREE)
            fake_page.evaluate(RESIZED, [THREE, "4px"])
            fake_page.wait_for_function(f"document.querySelector('{details(THREE)} [data-pugh-form]').dataset.pughForm === 'table'")
            taken["wide"] = figure.locator('[role="tabpanel"]:not([hidden])').inner_text()

    errors = _steps(fake_page, door_artifact, f"pugh-phone-{width}", read)
    tabs, below, shown, layout, wide = (taken[key] for key in ("tabs", "below", "shown", "layout", "wide"))

    assert tabs == ["Matrix", "Checklist", "Sensitivity", "Pareto", "The record", "Earlier attempts"]
    assert below == 0
    assert "record of earlier verdicts" in shown and "Kept answers" in shown and "comment export was tried" not in shown
    assert layout["page"] <= width and layout["outside"] == [] and layout["sideways"] == []
    assert wide == shown
    assert errors == []


@pytest.mark.dom
def test_a_link_to_a_section_in_a_tab_opens_the_tab_at_it_and_the_contents_lists_it(fake_page, door_artifact):
    page, errors = _recorded(fake_page, door_artifact, PHONE, "five")
    contents = page.evaluate("""[...document.querySelectorAll('a[href^="#three/"]')].map(link => [link.textContent.trim(), link.getAttribute('href')])""")

    page.evaluate("obsArtifact.activateChapter('three/the-record')")
    page.wait_for_selector(f"#{THREE}.figure-pugh-ready")
    shown = page.evaluate("""() => { const section = document.getElementById('three--the-record');
        return {tab: document.querySelector('[data-pugh-tab][aria-selected="true"]').dataset.pughTab,
                hidden: section.hidden, panel: section.closest('[role="tabpanel"]')?.hidden ?? null}; }""")

    # The heading stays in the chapter's contents, and the one link-following path opens its tab. Where
    # the section then lies on the screen is layout, which a logic test does not assert.
    assert ["The record", "#three/the-record"] in contents and ["Earlier attempts", "#three/earlier-attempts"] in contents
    assert shown["tab"] == "extra-1"
    assert shown["hidden"] is False and shown["panel"] in (False, None)
    assert errors == []


@pytest.mark.dom
@pytest.mark.parametrize("width", WIDTHS)
def test_on_a_phone_tapping_a_letter_shows_the_options_name_and_sentence(fake_page, door_artifact, width):
    """The card's box is Chromium's, recorded on an emulated phone in the state pugh-phone-letter-<width>,
    whose last step taps the letter."""
    page = fake_page
    head = page.locator(f'{details(THREE)} [data-pugh-mark="B:places"] [data-pugh-head]')
    card = "#hover-card"
    shown = f"(() => {{ const node = document.querySelector('{card}'); return Boolean(node && !node.hidden && node.getClientRects().length); }})()"
    taken: dict[str, object] = {}

    def read(index: int) -> None:
        if index == 2:
            page.wait_for_selector(f"{card}:not([hidden])")
            taken["text"] = page.locator(card).inner_text()
            taken["described"] = head.evaluate("node => node.getAttribute('aria-describedby')")
            taken["box"] = page.locator(card).bounding_box()

    errors = _steps(page, door_artifact, f"pugh-phone-letter-{width}", read)
    text, described, box, viewport = taken["text"], taken["described"], taken["box"], page.viewport_size
    page.locator("[data-chapter-body] h1").tap()
    elsewhere = page.evaluate(shown)

    # The letter's card is the artifact's hover card (artifact-ui.md, Overlays), the letter's description.
    assert described == card[1:]
    # The label "Answered artifact" says no more than the short name "Artifact", so it is not shown.
    assert "B · Artifact" in text and "Answered artifact" not in text and "obs-document --answers builds the artifact" in text
    assert box["x"] >= 0 and box["x"] + box["width"] <= viewport["width"]
    assert elsewhere is False
    assert page.evaluate("document.querySelectorAll('dialog[open]').length") == 0
    assert errors == []


@pytest.mark.dom
def test_where_there_is_room_an_option_reads_as_its_letter_and_short_name(fake_page, door_artifact):
    """On an emulated phone at 1200 px, the state pugh-phone-wide, which opens "three" and then "five"."""
    page = fake_page
    figure, matrix = page.locator(f"#{THREE}"), page.locator(details(THREE))
    heads_js = "cells => cells.map(cell => cell.querySelector('.pugh-column-name')?.textContent ?? '')"
    taken: dict[str, object] = {}

    def read(index: int) -> None:
        if index == 1:
            taken["heads"] = matrix.locator("thead [data-pugh-option]").evaluate_all(heads_js)
            taken["listed"] = figure.locator(".pugh-option-list summary").first.inner_text()
            matrix.locator('[data-pugh-tab="sensitivity"]').click()
            taken["share"] = matrix.locator("[data-pugh-share]").inner_text()
        elif index == 2:
            page.wait_for_selector(f"#{FIVE}.figure-pugh-ready")
            taken["five"] = page.locator(f"{details(FIVE)} thead [data-pugh-option]").evaluate_all(heads_js)

    errors = _steps(page, door_artifact, "pugh-phone-wide", read)
    heads, listed, share, five = (taken[key] for key in ("heads", "listed", "share", "five"))

    # A short name is the fence's short, else a label of at most 5 words; a longer label leaves the letter alone.
    assert heads == ["Comment export", "Artifact", "Answers file alone"]
    assert listed == "A · Comment export"
    assert share.startswith("B · Artifact wins ")
    assert five[3] == "" and five[1] == "An object bucket"
    assert errors == []


# The table's rows, heads and columns (artifact-ui.md, The decision matrix).
MATRIX = """anchor => {
    const table = document.querySelector(`[data-pugh-details="${anchor}"] .pugh-matrix`), box = node => node.getBoundingClientRect();
    // Its text's lines: the text's boxes, those whose middles lie within 8 px of each other one line.
    const lines = node => { const range = document.createRange(); range.selectNodeContents(node);
        const middles = [...range.getClientRects()].filter(rect => rect.width > 0).map(rect => rect.top + rect.height / 2).sort((a, b) => a - b);
        return middles.filter((middle, index) => !index || middle - middles[index - 1] > 8).length; };
    const names = [...table.querySelectorAll('tbody th.pugh-criterion')];
    const heads = [...table.querySelectorAll('thead [data-pugh-option]')];
    return {heights: [...table.querySelectorAll('tbody tr')].map(row => Math.round(box(row).height)),
            names: names.map(name => [name.textContent, name.scrollWidth <= name.clientWidth + 1 && lines(name) === 1]),
            heads: heads.map(head => lines(head.querySelector('[data-pugh-head]') || head)),
            criterion: box(names[0]).width, options: heads.map(head => box(head).width)};
}"""


@pytest.mark.dom
def test_at_1100_px_criteria_read_in_full_options_are_narrow_and_every_row_is_one_line(fake_page, door_artifact):
    """The boxes and the text's line rects are Chromium's, recorded at 1100 px in the state pugh-phone-matrix-1100."""
    page, errors = _recorded(fake_page, door_artifact, "pugh-phone-matrix-1100", "three")

    matrix = page.evaluate(MATRIX, THREE)

    # Every criterion name in full, on one line ("Readable as the decision it answers").
    assert [name for name, _ in matrix["names"]][:3] == [
        "Places that hold the verdict", "Readable as the decision it answers", "Effort for the reader"]
    assert all(full for _, full in matrix["names"])
    # One line each: every data row of one height, and each option's head one line.
    assert len(set(matrix["heights"])) == 1 and set(matrix["heads"]) == {1}
    # The criterion column takes the free width; the option columns are narrow.
    assert all(matrix["criterion"] > 1.5 * width for width in matrix["options"])
    assert errors == []


# A resize the fake browser can give: the redraw the figure's ResizeObserver runs once the figure's
# width crosses ROWS_BELOW rem (pugh-figure.js, fit), here crossed by the root font size instead of the
# viewport, since the fake opens a page at its state's viewport and resizes none.
RESIZED = """([anchor, size]) => {
    document.documentElement.style.fontSize = size;
    const figure = document.getElementById(anchor);
    obsPugh.render(figure, JSON.parse(figure.dataset.figureSpec), figure.querySelector('.figure-live'));
}"""


@pytest.mark.dom
def test_the_readers_changes_survive_a_resize_between_the_table_and_the_rows(fake_page, door_artifact):
    page, errors = _recorded(fake_page, door_artifact, DESKTOP, "three")
    figure = page.locator(details(THREE))
    form = f"document.querySelector('{details(THREE)} [data-pugh-form]').dataset.pughForm"

    wide = page.evaluate(form)
    field = figure.locator('[data-pugh-weight="places"]')
    field.fill("1")
    field.press("Enter")
    page.evaluate(RESIZED, [THREE, "100px"])
    page.wait_for_function(f"{form} === 'rows'")
    narrow = page.evaluate(f"""() => ({{weight: document.querySelector('{details(THREE)} [data-pugh-weight="places"]').textContent,
        winner: document.getElementById('{THREE}').dataset.pughWinner}})""")
    figure.locator('[data-pugh-mark="B:effort"] .pugh-mark-button').tap()
    figure.locator('[data-pugh-mark="B:effort"] [data-pugh-choice="-2"]').tap()
    page.evaluate(RESIZED, [THREE, ""])
    page.wait_for_function(f"{form} === 'table'")
    back = page.evaluate(f"""() => ({{weight: document.querySelector('{details(THREE)} [data-pugh-weight="places"]').value,
        mark: document.querySelector('{details(THREE)} [data-pugh-mark="B:effort"]').textContent}})""")

    assert wide == "table"
    assert narrow["weight"] == "1"
    assert back == {"weight": "1", "mark": "−−"}
    assert page.evaluate("obsPugh.readerState()")[THREE]["weights"] == {"places": 1}
    assert errors == []


# What a walk arrow lies over in the active chapter's screen (artifact-ui.md, Screens): each text and
# matrix element sampled at its start, middle and end on its middle line, and the side gutters
# beside the text, where the arrows float, every 40 px down the screen; each point where the
# topmost element is an arrow is named.
UNDER_ARROWS = """() => {
    const body = document.querySelector('[data-active-chapter] .chapter-body');
    const arrow = (x, y) => document.elementFromPoint(x, y)?.closest('.chapter-nav-zone');
    const shown = node => node.getClientRects().length > 0;
    const leaves = [...body.querySelectorAll('h1, h2, h3, p, li, dt, dd, th, td, button, [data-pugh-head], [data-pugh-mark]')]
        .filter(node => shown(node) && node.textContent.trim());
    const text = leaves.filter(node => {
        const box = node.getBoundingClientRect(), y = box.top + box.height / 2;
        return y > 0 && y < innerHeight && [box.left + 1, box.left + box.width / 2, box.right - 1].some(x => arrow(x, y));
    }).map(node => node.dataset.pughMark || node.dataset.pughHead || node.textContent.trim().slice(0, 30));
    const top = body.closest('[data-chapter-scroll]').getBoundingClientRect().top, gutters = [];
    for (let y = top + 20; y < innerHeight; y += 40) for (const x of [4, innerWidth - 4]) if (arrow(x, y)) gutters.push(`gutter ${x},${Math.round(y)}`);
    return [...text, ...gutters];
}"""


@pytest.mark.dom
def test_in_screens_on_a_phone_no_walk_arrow_lies_over_the_screen(fake_page, door_artifact):
    """The boxes are Chromium's, recorded on an emulated phone at 390 px in the state
    pugh-phone-screens, whose steps after the chapter's scroll it down by 600 px each, as far as it goes."""
    page = fake_page
    scroll = "document.querySelector('[data-active-chapter] .chapter-body').closest('[data-chapter-scroll]')"
    covered: list[str] = []
    taken: dict[str, object] = {}
    tops = [0] + [step["to"][1] for step in door.states()["pugh-phone-screens"]["steps"][2:]]

    def read(index: int) -> None:
        if index == 1:
            taken["height"] = page.evaluate(f"{scroll}.scrollHeight")
        if index and tops[index - 1] < taken["height"]:
            covered.extend(page.evaluate(UNDER_ARROWS))
        if index == 1:
            taken["margins"] = page.evaluate(
                "getComputedStyle(document.querySelector('[data-active-chapter] .chapter-body')).paddingInline")
            taken["screens"] = page.evaluate("document.documentElement.classList.contains('screens-mode')")

    errors = _steps(page, door_artifact, "pugh-phone-screens", read)

    assert tops[-1] >= taken["height"] - 600, "the state pugh-phone-screens stops before the chapter's end"
    assert taken["screens"]
    assert covered == []
    # The gutter the arrows held goes to the content: a text margin is left on each side.
    assert taken["margins"] == "12px"
    assert errors == []


@pytest.mark.dom
def test_with_a_mouse_the_walk_arrows_stay_in_screens(fake_page, door_artifact):
    """The arrows' boxes are Chromium's, recorded with a mouse at 1200 px in the state pugh-phone-mouse."""
    page = fake_page
    errors = _steps(page, door_artifact, "pugh-phone-mouse", lambda index: None)
    zones = page.evaluate("""() => [...document.querySelectorAll('.chapter-nav-zone')]
        .map(zone => Math.round(zone.getBoundingClientRect().width))""")
    margins = page.evaluate("getComputedStyle(document.querySelector('[data-active-chapter] .chapter-body')).paddingInline")

    assert page.evaluate("document.documentElement.classList.contains('screens-mode')")
    assert zones == [28, 28] and margins == "28px"
    assert errors == []


# Each option of the options list, expanded: its line, and the label and sentence it shows
# (artifact-ui.md, Decision figures).
LISTED = """anchor => [...document.querySelectorAll(`#${anchor} .pugh-option-list details`)].map(item => {
    item.open = true;
    const line = selector => { const node = item.querySelector(selector); return node && node.getClientRects().length ? node.textContent.trim() : null; };
    return {name: line('summary'), label: line('.pugh-option-label'), what: line('.pugh-option-what')};
})"""


@pytest.mark.parametrize("anchor, names", [
    (THREE, ["A · Comment export", "B · Artifact ★", "C · Answers file alone"]),
    (FIVE, ["A · A local disk", "B · An object bucket", "C · The repository ★", "D · A page of the team wiki",
            "E · Mail to the owner"])])
@pytest.mark.dom
def test_the_options_list_says_each_name_once(fake_page, door_artifact, anchor, names):
    page, errors = _recorded(fake_page, door_artifact, PHONE, anchor.split("--")[0])

    listed = page.evaluate(LISTED, anchor)

    # Without a short name the line carries the label ("D · A page of the team wiki"), so no option
    # here says its label again inside.
    assert [item["name"] for item in listed] == names
    assert [item["label"] for item in listed] == [None] * len(names)
    assert all(item["what"] for item in listed)
    assert errors == []


# The options list, read through the print projection that shows it expanded, and each column head's hover
# card (artifact-ui.md, Decision figures): a label is said only where it adds words to the short name.
SAID = """async anchor => {
    const copy = document.getElementById(anchor).cloneNode(true), book = document.createElement('div');
    book.append(copy);
    await obsFigures.preparePrint(book);
    const texts = nodes => [...nodes].map(node => node.textContent.trim());
    const card = head => { const node = document.createElement('div'); obsPugh.hover(head).render(node); return texts(node.children); };
    return {list: texts(copy.querySelectorAll('.pugh-option-list summary')),
            abouts: [...document.querySelectorAll(`[data-pugh-details="${anchor}"] [data-pugh-form] [data-pugh-head]`)]
                .filter((head, index, heads) => heads.findIndex(other => other.dataset.pughHead === head.dataset.pughHead) === index).map(card)};
}"""


@pytest.mark.dom
def test_the_options_list_and_the_popover_say_each_name_once(fake_page, door_artifact):
    page, errors = _recorded(fake_page, door_artifact, PHONE, "three")

    said = page.evaluate(SAID, THREE)

    assert said["list"] == ["A · Comment export", "B · Artifact ★", "C · Answers file alone"]
    assert said["abouts"] == [
        ["A · Comment export (the datum)", "A document-level comment in the comment export."],
        ["B · Artifact (the winner)", "obs-document --answers builds the artifact with the answers in it."],
        ["C · Answers file alone", "The answers.json the server writes."]]
    assert errors == []
