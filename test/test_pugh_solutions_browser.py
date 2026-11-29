"""A decision chapter reads as its potential solutions, then its details (artifact-ui.md, Decision
figures; obs input-model, Pugh decision figures).

Reader: whoever changes what a decision page shows above its tabs, its Y-statement, its hovers or
its Pareto and Sensitivity framing.

The artifact is the phone deck (fixtures/phone-deck), built through the core once per run, as
test_pugh_phone_browser.py builds it: "three" has context, concern, success criteria and marks with
reasons, and two ``##`` sections after its figure; "five" is superseded, and one of its criteria's
labels starts with an acronym, another with a code span. The logic tests open it on the fake browser
at its recorded states, a desktop (1280 by 720) and a phone (390 by 844), and the hover card's at an
emulated phone (conftest.py, PHONE_CONTEXT) of 390 and of 1200 px; the hot test in the real browser,
a desktop reader (1200 px) or an emulated phone (390 px).
"""
import subprocess
import sys
from pathlib import Path

import pytest

from browser import door
from conftest import ROOT
from obs_html import cli

DECK = ROOT / "test" / "fixtures" / "phone-deck" / "manifest.md"
OTHERS_DECK = ROOT / "test" / "fixtures" / "others-deck" / "manifest.md"
OTHERS_STATE = "pugh-others-desktop"
THREE, FIVE = "three--figure-1", "five--figure-1"
CARD = "#hover-card"


DESKTOP, PHONE = "pugh-solutions-desktop", "pugh-solutions-phone"
"""The browser door's states the logic tests open (test/browser/expectations.yaml): the deck at
desktop size, opening "three" and then "five", and on a phone, opening "three"."""
STEPS = {(DESKTOP, "three"): 1, (DESKTOP, "five"): 2, (PHONE, "three"): 1}
"""The step of each state that opens a chapter."""


def phone_deck(source: Path = DECK) -> str:
    """The artifact of both states: the phone deck, built through the core in the current folder."""
    subprocess.run([sys.executable, "-m", "obs.document", "--source", str(source), "--document", "deck.json"], check=True)
    assert cli.main(["deck.json", "deck.html"]) == 0
    return Path("deck.html").read_text(encoding="utf-8")


def others_deck() -> str:
    """The artifact of the decision tabs' state: a decision beside a Mermaid figure, built as phone_deck builds."""
    return phone_deck(OTHERS_DECK)


@pytest.fixture
def deck(door_artifact) -> Path:
    """The phone deck's artifact, as the states build it, for the hot tests' real browser."""
    return door_artifact(DESKTOP)


def _opened(page, chapter: str):
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    return errors


def _open(fake_page, door_artifact, state: str, chapter: str):
    """The deck on the fake browser at its recorded state, with ``chapter`` open."""
    errors = _opened(fake_page, chapter)
    door.open_recorded(fake_page, state, door_artifact(state), through=STEPS[state, chapter])
    fake_page.evaluate(f"obsArtifact.activateChapter('{chapter}')")
    fake_page.wait_for_selector(f"#{chapter}--figure-1.figure-pugh-ready")
    return fake_page, errors


def _open_real(browser, deck: Path, width: int, chapter: str):
    """The deck in the real browser, for the hot tests."""
    page = browser.new_page(viewport={"width": width, "height": 780})
    errors = _opened(page, chapter)
    page.goto(deck.as_uri())
    page.wait_for_function("document.documentElement.dataset.artifactStatus === 'ready'")
    page.evaluate(f"obsArtifact.activateChapter('{chapter}')")
    page.wait_for_selector(f"#{chapter}--figure-1.figure-pugh-ready")
    return page, errors


def _card(page) -> str | None:
    """The hover card's text where it shows, else None."""
    return page.evaluate(f"""() => {{ const card = document.querySelector('{CARD}');
        return card && !card.hidden && card.getClientRects().length ? card.innerText.trim().replace(/\\n+/g, '\\n') : null; }}""")


# The chapter's headings in order, where the figure and its tabs sit, and the chapter's contents.
SECTIONS = """anchor => {
    const body = document.querySelector('[data-active-chapter] [data-chapter-body]');
    const figure = document.getElementById(anchor), details = document.querySelector(`[data-pugh-details="${anchor}"]`);
    const sectionOf = node => node?.closest('[data-heading-section]')?.dataset.headingSection ?? null;
    return {headings: [...body.querySelectorAll('h1, h2')].filter(node => !node.closest('.paged-reader'))
                .map(node => [node.tagName, node.textContent.trim(), Boolean(node.closest('.collapsible-heading'))]),
            figure: sectionOf(figure), tabs: sectionOf(details?.querySelector('[data-pugh-part="tabs"]')),
            options: Boolean(figure.querySelector('[data-pugh-part="options"]')),
            winnerLine: figure.querySelectorAll('.pugh-bottom, [data-pugh-part="winner"]').length,
            contents: [...document.querySelectorAll('a[href^="#three/"]')].map(link => [link.textContent.trim(),
                link.closest('[data-toc-children]')?.parentElement.querySelector('a')?.textContent.trim() ?? null])};
}"""


@pytest.mark.dom
def test_a_decision_chapter_reads_potential_solutions_then_details(fake_page, door_artifact):
    page, errors = _open(fake_page, door_artifact, DESKTOP, "three")

    sections = page.evaluate(SECTIONS, THREE)
    page.locator('[data-heading-section-target="three--details"]').click()
    folded = page.evaluate(f"""() => document.querySelector('[data-pugh-details="{THREE}"] [data-pugh-part="tabs"]')
        .getClientRects().length""")

    # The note's text, then the three sections the page draws, which fold like the note's own headings.
    assert [heading for heading in sections["headings"] if heading[0] == "H2"] == [
        ["H2", "Potential solutions", True], ["H2", "Details", True]]
    assert sections["figure"] == "three--potential-solutions" and sections["options"]
    assert sections["tabs"] == "three--details"
    assert sections["winnerLine"] == 0
    # They stand in the chapter's contents; the sections after the figure, now tabs, under Details.
    assert ["Potential solutions", "Three options and the record"] in sections["contents"]
    assert ["Details", "Three options and the record"] in sections["contents"]
    assert ["The record", "Details"] in sections["contents"] and ["Earlier attempts", "Details"] in sections["contents"]
    assert folded == 0
    assert page.locator("[data-pugh-proposed], [data-pugh-part='proposed']").count() == 0
    assert errors == []


# The options list: each row's letter, short name, radio, marks and whether it is expanded, and the
# reader's verdict.
SOLUTIONS = """anchor => {
    const figure = document.getElementById(anchor), list = figure.querySelector('[data-pugh-part="options"]');
    return {rows: [...list.querySelectorAll('[data-pugh-option]')].map(row => ({option: row.dataset.pughOption,
                line: row.querySelector('summary, .pugh-none-line')?.textContent.trim().replace(/\\s+/g, ' '),
                radio: row.querySelector('input[type="radio"][data-pugh-pick]')?.value ?? null,
                checked: row.querySelector('[data-pugh-pick]')?.checked ?? null,
                open: row.querySelector('details')?.open ?? null,
                tags: [...row.querySelectorAll('[data-pugh-tag]')].map(tag => [tag.dataset.pughTag, tag.getAttribute('role'),
                    tag.getAttribute('aria-label')])})),
            verdict: document.querySelector('[data-bless-pill]')?.textContent.trim() ?? null,
            proposed: document.querySelectorAll(`[data-pugh-proposed="${anchor}"], [data-pugh-part="proposed"], [data-pugh-part="statement"]`).length,
            matrixPicks: document.querySelectorAll(`[data-pugh-details="${anchor}"] [data-pugh-pick], #${anchor} .pugh-matrix [data-pugh-pick], #${anchor} [data-pugh-form] [data-pugh-pick]`).length};
}"""
STAR = [["winner", "img", "suggested option"]]


@pytest.mark.dom
def test_the_options_list_checks_stars_and_expands_the_winner_and_records_no_verdict_for_it(fake_page, door_artifact):
    page, errors = _open(fake_page, door_artifact, PHONE, "three")
    figure = page.locator(f"#{THREE}")

    shown = page.evaluate(SOLUTIONS, THREE), page.evaluate(f"obsBless.picked('{THREE}')"), page.evaluate("obsBless.payload()")
    figure.locator('[data-pugh-option="B"] summary').tap()
    figure.locator('[data-pugh-option="A"] summary').tap()
    folded = page.evaluate(SOLUTIONS, THREE)
    figure.locator('[data-pugh-option="C"] [data-pugh-pick]').tap()
    picked = page.evaluate(SOLUTIONS, THREE), page.evaluate(f"obsBless.picked('{THREE}')")
    page.evaluate(f"obsBless.pick('{THREE}', 'none')")  # The band's pick, as its Pick key gives it.
    none = page.evaluate(SOLUTIONS, THREE)
    figure.locator('[data-pugh-pick="none"]').tap()
    cleared = page.evaluate(SOLUTIONS, THREE), page.evaluate(f"obsBless.picked('{THREE}')")

    rows = shown[0]["rows"]
    assert [row["option"] for row in rows] == ["A", "B", "C", "none"]
    assert [row["line"] for row in rows] == [
        "A · Comment export", "B · Artifact ★", "C · Answers file alone", "None of the above"]
    assert [row["radio"] for row in rows] == ["A", "B", "C", "none"]
    # The winner: a small accessible star, its radio checked and its card expanded, with no Proposed winner box.
    assert [row["tags"] for row in rows] == [[], STAR, [], []]
    assert [row["checked"] for row in rows] == [False, True, False, False]
    assert [row["open"] for row in rows] == [False, True, False, None]
    assert shown[0]["proposed"] == 0 and shown[0]["matrixPicks"] == 0
    # The default radio records nothing: no pick, no verdict, nothing to send.
    assert shown[1] is None and shown[0]["verdict"] == "Bless pending" and shown[2] == {"verdicts": []}
    # What the reader expands or folds stays so through the redraws a pick makes.
    assert [row["open"] for row in folded["rows"]] == [True, False, False, None]
    assert [row["open"] for row in picked[0]["rows"]] == [True, False, False, None]
    # A pick is the band's pick; the band's pick checks its radio.
    assert picked[1] == "C" and [row["checked"] for row in picked[0]["rows"]] == [False, False, True, False]
    assert [row["checked"] for row in none["rows"]] == [False, False, False, True]
    assert none["verdict"].startswith("None of the above")
    # Cleared, the winner's radio is checked again and no verdict stands.
    assert cleared[1] is None and [row["checked"] for row in cleared[0]["rows"]] == [False, True, False, False]
    assert cleared[0]["verdict"] == "Bless pending"
    assert errors == []


@pytest.mark.dom
def test_the_winners_radio_accepts_the_proposal_as_a_bless_and_a_second_press_clears_it(fake_page, door_artifact):
    page, errors = _open(fake_page, door_artifact, PHONE, "three")
    figure = page.locator(f"#{THREE}")

    figure.locator('[data-pugh-option="B"] [data-pugh-pick]').tap()
    blessed = page.evaluate(SOLUTIONS, THREE), page.evaluate("obsBless.payload()")
    figure.locator('[data-pugh-option="B"] [data-pugh-pick]').tap()
    cleared = page.evaluate(SOLUTIONS, THREE), page.evaluate("obsBless.payload()")

    assert blessed[0]["verdict"] == "Blessed"
    [verdict] = blessed[1]["verdicts"]
    assert verdict["verdict"] == "bless" and "pick" not in verdict and verdict["figures"] == {THREE: {"winner": "B"}}
    assert [row["checked"] for row in blessed[0]["rows"]] == [False, True, False, False]
    assert cleared[0]["verdict"] == "Bless pending" and cleared[1] == {"verdicts": []}
    assert errors == []


@pytest.mark.dom
def test_a_superseded_decision_says_so_at_its_top(fake_page, door_artifact):
    page, errors = _open(fake_page, door_artifact, DESKTOP, "five")

    top = page.evaluate("""() => { const body = document.querySelector('[data-active-chapter] [data-chapter-body]');
        const note = body.querySelector('[data-pugh-superseded]'), heading = body.querySelector('h1');
        return {text: note?.textContent.trim(), after: Boolean(note && heading.compareDocumentPosition(note) & Node.DOCUMENT_POSITION_FOLLOWING),
                before: Boolean(note && [...body.querySelectorAll('p')].indexOf(note) === 0)}; }""")

    assert top == {"text": "Superseded by Decision 7, the deck moves to the wiki", "after": True, "before": True}
    assert errors == []


@pytest.mark.dom
def test_a_marks_reason_is_an_argument_in_the_hover_card_of_its_cell_and_its_count(fake_page, door_artifact):
    page, errors = _open(fake_page, door_artifact, DESKTOP, "three")
    figure = page.locator(f"#{THREE}")
    details = page.locator(f'[data-pugh-details="{THREE}"]')

    def hover(selector: str) -> str | None:
        page.mouse.move(0, 0)
        page.keyboard.press("Escape")
        details.locator(selector).first.hover()
        page.wait_for_selector(f"{CARD}:not([hidden])", timeout=1500)
        return _card(page)

    good = hover('[data-pugh-mark="B:readable"]')
    neutral = hover('[data-pugh-mark="A:readable"]')
    bad = hover('[data-pugh-mark="C:readable"]')
    bare = details.locator('[data-pugh-mark="B:effort"]').first.evaluate(
        "cell => [cell, ...cell.querySelectorAll('*')].some(node => node.dataset.pughHover?.startsWith('mark'))")
    wins = hover('[data-pugh-texts="wins"] [data-pugh-count="B"]')
    losses = hover('[data-pugh-texts="losses"] [data-pugh-count="C"]')
    counts = details.locator("[data-pugh-count]").evaluate_all(
        "nodes => nodes.map(node => `${node.closest('[data-pugh-texts]').dataset.pughTexts} ${node.dataset.pughCount} ${node.textContent.trim()}`)")
    expander = figure.locator('[data-pugh-option="B"]').inner_text()

    assert good == "Good, because the verdict sits in the decision it answers."
    assert neutral == "Neutral, because it is where comments live today."
    assert bad == "Bad, because the file holds no decision."
    # A mark without a reason has no card.
    assert bare is False
    assert wins is not None and wins.splitlines() == [
        "B · Artifact · 2 wins", "The changed artifact is its own record.",
        "Readable as the decision it answers: Good, because the verdict sits in the decision it answers."]
    assert losses is not None and losses.splitlines() == [
        "C · Answers file alone · 2 losses", "Read without the decision it answers.",
        "Readable as the decision it answers: Bad, because the file holds no decision."]
    assert counts == ["wins B 2", "losses A 1", "losses C 2"]
    # The arguments are hovers only, not more text in the option's expander.
    assert "because" not in expander
    assert errors == []


# Where the hover card shows against the matrix: in the top layer, outside the figure, over the matrix and
# whole at each corner (nothing of the matrix clips or covers it), with no scroll bar.
OVER = """anchor => {
    const card = document.getElementById('hover-card'), box = document.querySelector(`[data-pugh-details="${anchor}"] [data-pugh-form]`);
    const a = card.getBoundingClientRect(), b = box.getBoundingClientRect();
    const scrolls = [...document.querySelectorAll(`[data-pugh-details="${anchor}"] *`)].filter(node =>
        node.scrollHeight > node.clientHeight + 1 && ['auto', 'scroll'].includes(getComputedStyle(node).overflowY)).length;
    const corners = [[a.left + 10, a.top + 10], [a.right - 10, a.top + 10], [a.left + 10, a.bottom - 10], [a.right - 10, a.bottom - 10]];
    return {over: b.top < a.bottom && a.top < b.bottom && corners.every(([x, y]) => card.contains(document.elementFromPoint(x, y))),
            top: card.matches(':popover-open'),
            inside: Boolean(card.closest('[data-pugh-details], .obs-figure')), scrolls,
            sideways: document.scrollingElement.scrollWidth > innerWidth};
}"""


@pytest.mark.dom
@pytest.mark.parametrize("width", [390, 1200])
def test_a_counts_hover_card_lies_over_the_matrix_unclipped_and_a_tap_elsewhere_hides_it(fake_page, door_artifact, width):
    """The boxes are Chromium's, recorded on an emulated phone in the states pugh-solutions-card-390 and
    pugh-solutions-card-1200, whose last two steps scroll the count to the centre and tap it."""
    state = f"pugh-solutions-card-{width}"
    errors = _opened(fake_page, "three")
    shown: list = []

    def read(index: int) -> None:
        if index == 1:
            fake_page.wait_for_selector(f"#{THREE}.figure-pugh-ready")
        if index == 3:
            fake_page.wait_for_selector(f"{CARD}:not([hidden])", timeout=1500)
            shown.extend([_card(fake_page), fake_page.evaluate(OVER, THREE)])

    door.open_state(fake_page, state, door_artifact(state), door.load_recording(state), after_step=read)
    page = fake_page
    page.locator("[data-chapter-body] h1").tap()
    hidden = _card(page)

    assert shown[0] is not None and shown[0].startswith("C · Answers file alone · 2 losses")
    assert shown[1] == {"over": True, "top": True, "inside": False, "scrolls": 0, "sideways": False}
    assert hidden is None
    assert page.evaluate(f"document.querySelectorAll('#{THREE} .pugh-about, #{THREE} .pugh-texts-pop, [data-pugh-details] .pugh-texts-pop').length") == 0
    assert errors == []


@pytest.mark.dom
def test_sensitivity_leads_with_the_share_and_keeps_the_draw_range_in_its_hover_card(fake_page, door_artifact):
    page, errors = _open(fake_page, door_artifact, DESKTOP, "three")
    details = page.locator(f'[data-pugh-details="{THREE}"]')

    details.locator('[data-pugh-tab="sensitivity"]').click()
    share = details.locator("[data-pugh-share]").inner_text()
    grid = details.locator('[role="tabpanel"]:not([hidden])').inner_text()
    details.locator("[data-pugh-share] .pugh-share-bar").hover()
    page.wait_for_selector(f"{CARD}:not([hidden])", timeout=1500)
    card = _card(page)

    assert share == "B · Artifact wins 100.0 % of draws"
    assert "±" not in grid and "All weights together" not in grid and details.locator("[data-pugh-all]").count() == 0
    assert card is not None and "each weight within ±1 of its own" in card and "75.0 %" in card
    assert errors == []


# The Pareto tab: each line's colour beside its option's chip, the axes' labels and the sentence.
PARETO = """anchor => {
    const details = document.querySelector(`[data-pugh-details="${anchor}"]`), figure = document.getElementById(anchor);
    const chip = letter => getComputedStyle(figure.querySelector(`[data-pugh-option="${letter}"] .pugh-letter`)).backgroundColor;
    return {lines: [...details.querySelectorAll('polyline[data-pugh-line]')].map(line =>
                [line.dataset.pughLine, getComputedStyle(line).stroke === chip(line.dataset.pughLine), getComputedStyle(line).stroke,
                 parseFloat(getComputedStyle(line).strokeWidth)]),
            axes: [...details.querySelectorAll('[data-pugh-axis]')].map(label => [label.dataset.pughAxis, label.textContent.trim()]),
            said: details.querySelector('[data-pugh-pareto-said]').textContent.trim()};
}"""


@pytest.mark.dom
def test_the_pareto_plot_colours_each_option_as_its_chip_and_labels_its_axes(fake_page, door_artifact):
    page, errors = _open(fake_page, door_artifact, DESKTOP, "five")
    page.locator(f'[data-pugh-details="{FIVE}"] [data-pugh-tab="pareto"]').click()

    pareto = page.evaluate(PARETO, FIVE)

    lines = {letter: (same, colour, width) for letter, same, colour, width in pareto["lines"]}
    assert set(lines) == set("ABCDE") and all(same for same, _, _ in lines.values())
    assert len({colour for _, colour, _ in lines.values()}) == 5
    assert max(lines, key=lambda letter: lines[letter][2]) == "C"
    assert pareto["axes"] == [["y", "Mark against the datum, −− to ++"], ["x", "Criterion, numbered as in the key"]]
    assert pareto["said"] == ("An option is ruled out where another is at least as good on every criterion and better "
                              "on one: A · A local disk by C · The repository; D by C · The repository.")
    assert errors == []


@pytest.mark.dom
def test_a_print_shows_the_solutions_expanded_and_the_matrix_under_details(fake_page, door_artifact):
    """artifact-ui.md, Decision figures: print shows every option expanded, no Proposed winner box,
    then under Details the Matrix tab and the chapter's sections, with no tabs; the
    reader's view is as before afterwards."""
    page, errors = _open(fake_page, door_artifact, DESKTOP, "three")
    page.locator(f'[data-pugh-details="{THREE}"] [data-pugh-tab="pareto"]').click()

    printed = page.evaluate("""async anchor => {
        let shown;
        window.print = () => {
            dispatchEvent(new Event('beforeprint'));
            const book = document.querySelector('.print-book');
            const copy = [...book.querySelectorAll('[data-figure-kind="pugh"]')].find(node => node.dataset.pughAnchor === anchor);
            const details = [...book.querySelectorAll(`[data-pugh-details="${anchor}"]`)];
            const boxes = [...book.querySelectorAll(`[data-pugh-proposed="${anchor}"] [data-pugh-part="proposed"]`)];
            shown = {open: [...copy.querySelectorAll('.pugh-option-list details')].filter(item => item.open).length,
                     parts: [...copy.querySelector('.pugh-figure-view').children].map(part => part.dataset.pughPart),
                     proposed: boxes.map(box => [...box.children].map(part => part.dataset.pughPart)),
                     details: details.length, matrix: details.reduce((total, node) => total + node.querySelectorAll('.pugh-matrix').length, 0),
                     tabs: book.querySelectorAll('[data-pugh-tab], [data-pugh-pick]').length,
                     record: book.textContent.split('Every answer is kept with the version').length - 1};
        };
        await obsPages.exportPDF();
        dispatchEvent(new Event('afterprint'));
        await new Promise(requestAnimationFrame);
        return shown;
    }""", THREE)
    after = page.locator(f'[data-pugh-details="{THREE}"] [data-pugh-tab][aria-selected="true"]').get_attribute("data-pugh-tab")

    # Details may run over more than one sheet; the matrix and each section print once.
    assert printed["details"] >= 1
    assert {key: value for key, value in printed.items() if key != "details"} == {
        "open": 3, "parts": ["options"], "proposed": [], "matrix": 1, "tabs": 0, "record": 1}
    assert after == "pareto"
    assert errors == []


# Each option's success criterion in its expander.
SUCCESSES = """anchor => Object.fromEntries([...document.getElementById(anchor).querySelectorAll('[data-pugh-option] details')]
    .map(details => [details.closest('[data-pugh-option]').dataset.pughOption,
                     details.querySelector('[data-pugh-part="option-success"]')?.textContent.trim() ?? null]))"""
SUCCESS_B = "Success criterion: The answers check refuses an artifact without its answers."
SUCCESS_C = "Success criterion: The server keeps every answers file it writes."


@pytest.mark.dom
def test_each_option_says_its_success_in_its_expander(fake_page, door_artifact):
    """artifact-ui.md, Decision figures: each option's expander shows its own success criterion."""
    page, errors = _open(fake_page, door_artifact, PHONE, "three")

    assert page.evaluate(SUCCESSES, THREE) == {"A": None, "B": SUCCESS_B, "C": SUCCESS_C}
    assert errors == []


# Each options row's centre lines: the radio, the expander's arrow, the letter chip and the short
# name (the text after the chip), or the None of the above line; in px from the row's top.
CENTRES = """anchor => {
    const centre = node => { const box = node.getBoundingClientRect(); return (box.top + box.bottom) / 2; };
    const textCentre = (node, after) => {
        const range = document.createRange();
        range.setStartAfter(after);
        range.setEnd(node, node.childNodes.length);
        const box = range.getClientRects()[0];
        return box ? (box.top + box.bottom) / 2 : null;
    };
    return [...document.getElementById(anchor).querySelectorAll('[data-pugh-option]')].map(row => {
        const chip = row.querySelector('summary .pugh-letter'), arrow = row.querySelector('summary [data-pugh-arrow]');
        const parts = {radio: centre(row.querySelector('[data-pugh-pick]'))};
        if (chip) Object.assign(parts, {arrow: arrow ? centre(arrow) : null, chip: centre(chip), name: textCentre(chip.parentElement, chip)});
        else parts.line = centre(row.querySelector('.pugh-none-line'));
        return [row.dataset.pughOption, parts];
    });
}"""


@pytest.mark.hot("pugh-solutions-phone", "pugh-solutions-desktop")
@pytest.mark.browser
@pytest.mark.parametrize("width", [390, 1200])
def test_each_options_row_holds_its_radio_arrow_letter_and_name_on_one_centre_line(request, deck, width):
    """artifact-ui.md, Decision figures: in every row of Potential solutions, None of the above
    included, the radio, the expander's arrow, the letter chip and the short name share one
    vertical centre, on a phone and on a desktop."""
    browser = request.getfixturevalue("phone_browser" if width < 600 else "reader_browser")
    page, errors = _open_real(browser, deck, width, "three")

    rows = page.evaluate(CENTRES, THREE)

    assert [option for option, _ in rows] == ["A", "B", "C", "none"]
    for option, parts in rows:
        assert None not in parts.values(), (option, parts)
        assert max(parts.values()) - min(parts.values()) <= 1, (option, parts)
    assert errors == []


# Each Details chart's question line: the panel's questions in order, and what each comes before.
QUESTIONS = """anchor => [...document.querySelectorAll(`[data-pugh-details="${anchor}"] [role="tabpanel"]`)]
    .filter(panel => !panel.classList.contains('pugh-extra')).map(panel => [panel.id.split('--pugh-panel-')[1],
        [...panel.querySelectorAll('[data-pugh-question]')].map(line => {
            const next = line.nextElementSibling;
            return [line.textContent.trim(), next?.dataset.pughForm ?? (next?.dataset.pughShare !== undefined ? 'share' : null)
                ?? next?.dataset.pughGrid ?? next?.querySelector('[data-pugh-grid]')?.dataset.pughGrid ?? null];
        })])"""
MATRIX_QUESTION = "How does each option compare with the datum, criterion by criterion?"
SHARE_QUESTION = "Does the winner still win when every weight shifts a little at random?"
GRID_QUESTION = "How far must each weight move before another option wins?"


@pytest.mark.dom
@pytest.mark.parametrize("width", [390, 1200])
def test_each_chart_opens_with_the_question_it_answers(fake_page, door_artifact, width):
    """artifact-ui.md, Decision figures: the matrix, the Sensitivity bar and the Sensitivity grid each
    open with one line, the question it answers; the Checklist and Pareto have none."""
    page, errors = _open(fake_page, door_artifact, PHONE if width < 600 else DESKTOP, "three")

    questions = dict(page.evaluate(QUESTIONS, THREE))

    form, grid = ("rows", "blocks") if width < 600 else ("table", "table")
    assert questions["matrix"] == [[MATRIX_QUESTION, form]]
    assert questions["sensitivity"] == [[SHARE_QUESTION, "share"], [GRID_QUESTION, grid]]
    assert questions["checklist"] == [] and questions["pareto"] == []
    assert errors == []


# The details tabs of a decision chapter with another figure: each tab's label, and the What others
# do tab's table rows with their links.
OTHERS = """anchor => {
    const details = document.querySelector(`[data-pugh-details="${anchor}"]`);
    const section = details?.querySelector('[data-pugh-extra="What others do"]');
    return {tabs: [...(details?.querySelectorAll('[data-pugh-tab]') ?? [])].map(tab => tab.textContent.trim()),
            rows: [...(section?.querySelectorAll('tbody tr') ?? [])].map(row => [...row.cells].map(cell => cell.textContent.trim())),
            links: [...(section?.querySelectorAll('a[href^="http"]') ?? [])].map(link => link.getAttribute('href')),
            mermaid: Boolean(document.querySelector('[data-chapter-body] [data-figure-kind="mermaid"], [data-chapter-body] .figure-mermaid, [data-chapter-body] figure:not([data-figure-kind="pugh"])'))};
}"""


@pytest.mark.dom
def test_a_decision_beside_a_mermaid_figure_shows_what_others_do_as_a_details_tab(fake_page, door_artifact):
    """artifact-ui.md, Decision figures: the chapter's What others do section, before the figure,
    is a details tab holding its authored rows, links, descriptions and lessons, though the chapter
    also has a Mermaid figure."""
    errors = _opened(fake_page, "others")
    door.open_recorded(fake_page, OTHERS_STATE, door_artifact(OTHERS_STATE), through=1)
    fake_page.wait_for_selector('[data-active-chapter] [data-figure-kind="pugh"].figure-pugh-ready')
    anchor = fake_page.evaluate("document.querySelector('[data-active-chapter] [data-figure-kind=\"pugh\"]').id")

    shown = fake_page.evaluate(OTHERS, anchor)

    assert shown["tabs"][-1] == "What others do"
    assert shown["rows"] == [
        ["Architecture decision records", "One short file per decision with its status.", "One decision fits one page."],
        ["Python Enhancement Proposals", "One document per proposal, accepted by a named team.", "The answer stays with the proposal."]]
    assert shown["links"] == ["https://adr.github.io/", "https://peps.python.org/"]
    assert shown["mermaid"]
    assert errors == []
