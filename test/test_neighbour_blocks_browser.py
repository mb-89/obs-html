"""Every kind of block the fixture Documents hold is the same in a neighbour chapter as in the open one, and
what a reader does with it does the same (spec/artifact-ui.md, Short chapters share a page; pages.js, adopt).

Reader: whoever changes how the paged reader puts neighbour chapters on the open chapter's sheet, or
adds a block kind: a kind the fixture Documents hold is checked here by itself.

Each artifact is a fixture Document with one more pair of chapters for each block kind, the block in one
and a plain text in the other. A pair has a style class of its own, so it shares a sheet with nobody else.
Chromium looks at each block twice, once with its chapter open and once with the plain one open, and both times
takes a real mouse and keyboard to its controls and marks its longest text. What the reader finds has to be
the same. A kind that shows nothing (SILENT), and one whose chapter stands alone (ALONE), is named here.
"""
import copy
import functools
import json
import re

import pytest

from artifacts import artifact_html
from browser import door
from documents import chapter, heading, paragraph

FIXTURES = door.ROOT / "test" / "fixtures" / "documents"
# The two that hold the most first. Each other Document adds only the kinds not seen before it.
FIRST = ["features", "structural"]
DOCUMENTS = [*FIRST, *sorted(path.stem for path in FIXTURES.glob("*.json") if path.stem not in FIRST)]
# These draw their figure on the page (pages.js, drawsFigure) or, the table Items, are longer than a sheet: the
# chapter stands alone.
ALONE = {"figures:equations", "figures:plot", "figures:pugh", "figures:timeline", "bases:Items"}
# These show nothing of their own in a chapter that holds nothing else: they are its title or its metadata, or
# they say what the build did.
SILENT = {"chapter-inclusion", "markdown", "profiles", "references", "quantities", "queries", "count-query", "templates:slot"}
STATES = {"artifact-change": "neighbours-artifact-change", "features": "neighbours-features", "structural": "neighbours-structural", "figures": "neighbours-figures",
          "document": "neighbours-document", "template": "neighbours-template", "callouts": "neighbours-callouts"}
CONTROLS = "button, summary, input, select, textarea, [role='button'], label, th, a[href^='#']"


def _nodes(node: dict):
    yield node
    for child in node.get("children") or []:
        if isinstance(child, dict):
            yield from _nodes(child)


def _chapters(chapters: list[dict]):
    for each in chapters:
        yield each
        yield from _chapters(each.get("children") or [])


def _kinds(node: dict) -> set[str]:
    """The block kinds in ``node``, a figure's and a callout's with its own kind, a Base's with its view's name."""
    found = set()
    for each in _nodes(node):
        attrs = each.get("attrs") or {}
        part = attrs.get("kind") or attrs.get("part") or each["type"] == "bases" and attrs["spec"]["views"][0].get("name")
        found.add(f"{each['type']}:{part}" if part else each["type"])
    return found - {"text", "markdown-frontmatter"}


@functools.cache
def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@functools.cache
def blocks() -> dict[str, list[tuple[dict, dict, list[str]]]]:
    """By fixture Document, each block that holds a kind no block before it held, with its chapter and those kinds."""
    seen, found = set(), {}
    for name in DOCUMENTS:
        for note in _chapters(_fixture(name)["chapters"]):
            for node in note.get("content") or []:
                if node["type"] != "markdown-frontmatter" and (new := _kinds(node) - seen):
                    seen |= new
                    found.setdefault(name, []).append((note, node, sorted(new)))
    return found


def _pair(at: int, note: dict, node: dict) -> list[dict]:
    """A plain chapter and one with the block ``node`` as the note of its chapter has it."""
    metadata = {**copy.deepcopy(note.get("metadata") or {}), "cssclasses": [f"pair-{at}"]}
    metadata.pop("obs", None)  # Which says that the note is no chapter.
    return [chapter(f"plain-{at}", f"Plain {at}", heading(1, f"Plain {at}"), paragraph("A text beside it."),
                    metadata={"cssclasses": [f"pair-{at}"]}),
            {**chapter(f"block-{at}", f"Block {at}", heading(1, f"Block {at}"), copy.deepcopy(node)), "metadata": metadata}]


def _artifact(name: str) -> str:
    document = copy.deepcopy(_fixture(name))
    pairs = [each for at, (note, node, _new) in enumerate(blocks()[name]) for each in _pair(at, note, node)]
    # Where each walk below starts anew, for a chapter that opens from another sheet is made new.
    elsewhere = chapter("elsewhere", "Elsewhere", heading(1, "Elsewhere"), paragraph("Another sheet."),
                        metadata={"cssclasses": ["elsewhere"]})
    document["chapters"] = [elsewhere, *pairs, *document["chapters"]]
    metadata = document["manifest"].setdefault("metadata", {})
    metadata["obsHtml"] = {**(metadata.get("obsHtml") or {}), "layout": "paged"}
    return artifact_html(document)


artifact_change, features, structural, figures, document_fixture, template, callouts = (
    functools.partial(_artifact, name) for name in STATES)

READY = """() => document.documentElement.dataset.artifactStatus === "ready"
    && /^Page/.test(document.querySelector(".paged-reader .paper-page-number")?.textContent || "")"""
# The chapter opens, and the page has painted what followed from it.
OPEN = "async (slug) => { await obsArtifact.activateChapter(slug, 'replace'); await obsArtifact.whenChapterReady(); }"
# The sheets the page makes in its next 120 frames, two seconds.
COUNT_SHEETS = """() => {
    globalThis.sheetsMade = 0;
    new MutationObserver((records) => records.forEach((record) => record.addedNodes.forEach((node) => {
        if (node.classList?.contains("paper-sheet")) globalThis.sheetsMade += 1;
    }))).observe(document.querySelector(".paged-reader"), {childList: true});
    let left = 120;
    globalThis.idle = new Promise((resolve) => {
        const next = () => { left -= 1; if (left) requestAnimationFrame(next); else resolve(globalThis.sheetsMade); };
        requestAnimationFrame(next);
    });
}"""
# The controls of the block's section, without those that review adds to the open chapter.
OWN = """const own = ([section, controls]) => [...(document.querySelector(section)?.querySelectorAll(controls) || [])]
        .filter((each) => !each.closest("[data-review-gutter]"));"""
# The places among the controls of those a reader sees, and what each is: the first two of each sort, such as
# the row arrows of a table or its column heads.
SHOWN = "(asked) => {" + OWN + """
    const sorts = {};
    return own(asked).map((each, at) => [at, each])
    .filter(([, each]) => each.getClientRects().length && getComputedStyle(each).visibility !== "hidden")
    .filter(([, each]) => {
        const sort = `${each.localName} ${each.getAttribute("class")}`;
        sorts[sort] = (sorts[sort] || 0) + 1;
        return sorts[sort] <= 2;
    })
    .map(([at, each]) => [at, `${each.localName} ${(each.getAttribute("aria-label") || each.textContent).trim().slice(0, 40)}`]);
}"""
# Where a reader points at the control: a line of a figure on its middle, all else near its start.
SPOT = "([section, controls, at]) => {" + OWN + """
    const each = own([section, controls])[at];
    if (!each) return null;
    each.scrollIntoView({block: "nearest"});
    if (each.getPointAtLength) {
        const spot = each.getPointAtLength(each.getTotalLength() / 2).matrixTransform(each.getScreenCTM());
        return [spot.x, spot.y];
    }
    const box = each.getClientRects()[0];
    return box ? [box.x + Math.min(box.width / 2, 60), box.y + box.height / 2] : null;
}"""
FOCUS = "([section, controls, at]) => {" + OWN + """
    const each = own([section, controls])[at];
    each?.focus();
    return Boolean(each) && document.activeElement === each;
}"""
# The longest text of the block that a reader can mark: where it starts and where it ends, and how long it is.
WORDS = """(section) => {
    const walker = document.createTreeWalker(document.querySelector(section), NodeFilter.SHOW_TEXT);
    let longest = null;
    while (walker.nextNode()) {
        const node = walker.currentNode, text = node.data.trim();
        if (text.length < 2 || text.length <= longest?.[4] || node.parentElement.closest("h1, button, th, label, a, svg, summary, textarea")) continue;
        const range = document.createRange();
        range.setStart(node, node.data.search(/\\S/));
        range.setEnd(node, node.data.trimEnd().length);
        const boxes = [...range.getClientRects()].filter((box) => box.width && box.height), first = boxes[0], last = boxes.at(-1);
        if (!first || first.top < 60 || last.bottom > innerHeight - 20 || getComputedStyle(node.parentElement).userSelect === "none") continue;
        longest = [first.x + 0.5, first.y + first.height / 2, last.right - 0.5, last.y + last.height / 2, text.length];
    }
    return longest;
}"""
# What the reader has before them, whichever chapter was open before: the block's section as it stands
# without what names the open chapter or changes with each opening, the open chapter, the fields' values, the focus and the marked text.
FOUND = """(section) => {
    const root = document.querySelector(section), active = document.activeElement;
    const own = (each) => !each.matches("[data-review-gutter]");
    const path = (node, steps = []) => !node || node === root || node === document.body
        ? [node === root ? "in the block's chapter" : "outside", ...steps].join(" > ")
        : path(node.parentElement, [`${node.localName} ${node.parentElement ? [...node.parentElement.children].filter(own).indexOf(node) : 0}`, ...steps]);
    const shown = root?.cloneNode(true);
    shown?.querySelectorAll("[data-review-gutter]").forEach((each) => each.replaceWith());
    shown?.querySelectorAll("*").forEach((node) => [...node.attributes].forEach(({name, value}) => {
        if (/^data-(neighbour-)?node-id$|^style$|^data-review|^data-hover-help$/.test(name) || value.startsWith("blob:") || name === "class" && !value) node.removeAttribute(name);
    }));
    return {open: document.querySelector("[data-active-chapter]").dataset.chapter,
        sheets: document.querySelectorAll(".paged-reader .paper-sheet").length,
        shows: [...(root?.children || [])].filter((each) => own(each) && each !== root.querySelector("h1"))
            .some((each) => each.checkVisibility() && (each.innerText.trim() || each.querySelector("img, svg, input, hr") || each.localName === "hr")),
        overlays: document.querySelectorAll("dialog[open], .figure-overlay, :popover-open").length,
        focus: path(active), marked: String(getSelection()),
        values: [...(root?.querySelectorAll("input, select, textarea") || [])].map((each) => `${each.value} ${each.checked}`),
        html: shown?.innerHTML ?? null};
}"""


def _section(at: int) -> str:
    return f'[data-shared-chapter="block-{at}"]'


def _open(target, slug: str, bar: bool = False):
    """The state's artifact in a page of its own, at the chapter ``slug``; its errors are in ``page.heard``."""
    page = target.context.new_page()
    page.set_viewport_size(target.viewport_size)
    page.heard = []
    page.on("pageerror", lambda error: page.heard.append(str(error)))
    page.goto(target.url.split("#")[0] + f"#{slug}")
    page.wait_for_function(READY)
    if bar:
        page.evaluate("() => obsArtifact.openBar('comments', 'right')")
    page.evaluate(door.SETTLED)
    return page


def _walk(page, at: int, start: str, keys: bool) -> dict:
    """What the reader finds after each act on block ``at``, with the chapter ``start`` open before each: by
    mouse, and with ``keys`` by Enter and Tab too."""
    section, found = _section(at), {}

    def fresh() -> None:
        page.keyboard.press("Escape")
        page.evaluate("() => getSelection().removeAllRanges()")
        page.evaluate(OPEN, "elsewhere")
        page.evaluate(OPEN, start)
        # An edit has the pages measured anew, and until then a chapter stands alone.
        page.wait_for_function("(section) => Boolean(document.querySelector(section))", arg=section)
        page.evaluate(door.SETTLED)

    def note(act: str) -> None:
        page.evaluate(door.SETTLED)
        found[act] = page.evaluate(FOUND, section)

    fresh()
    note("untouched")
    for name in ("open", "focus"):  # Which chapter is open is what the two walks differ in.
        found["untouched"].pop(name)
    shown = page.evaluate(SHOWN, [section, CONTROLS])
    for place, name in shown:
        fresh()
        if spot := page.evaluate(SPOT, [section, CONTROLS, place]):
            page.mouse.click(*spot)
            note(f"{place} {name}: click")
            if page.evaluate("() => document.activeElement.matches('textarea, input:not([type=checkbox], [type=radio])')"):
                page.keyboard.type("ab")
                note(f"{place} {name}: click and type")
        if not keys:
            continue
        fresh()
        if page.evaluate(FOCUS, [section, CONTROLS, place]):
            page.keyboard.press("Enter")
            note(f"{place} {name}: Enter")
            page.keyboard.press("Tab")
            note(f"{place} {name}: Enter and Tab")
    fresh()
    if words := page.evaluate(WORDS, section):
        page.mouse.move(words[0], words[1])
        page.mouse.down()
        page.mouse.move(words[2], words[3], steps=4)
        page.mouse.up()
        note("mark")
        found["mark"]["whole"] = len(found["mark"]["marked"].strip()) >= words[4] or [found["mark"]["marked"], words]
    return found


def _difference(alone: dict, beside: dict) -> list[str]:
    """What differs between the acts in the open chapter and the same acts in the neighbour."""
    if alone.keys() != beside.keys():
        return [f"only in the open chapter: {sorted(alone.keys() - beside.keys())}, "
                f"only in the neighbour: {sorted(beside.keys() - alone.keys())}"]
    found = []
    for act, wanted in alone.items():
        for part in [part for part in wanted if wanted[part] != beside[act][part]]:
            one, two = str(wanted[part]), str(beside[act][part])
            at = next((at for at, (a, b) in enumerate(zip(one, two)) if a != b), min(len(one), len(two)))
            found.append(f"{act}: {part} is {one[max(0, at - 40):at + 80]!r} in the open chapter, "
                         f"{two[max(0, at - 40):at + 80]!r} in the neighbour")
    return found


def _taken(target, part: list[int]) -> list[int]:
    """The blocks of the artifact that a state takes: with the part [1, 8] the second of eight shares."""
    count = target.evaluate("() => obsArtifact.records.filter(({slug}) => /^block-\\d+$/.test(slug)).length")
    return [*range(part[0], count, part[1])]


def idle(target, part: list[int]) -> dict:
    """For each block beside the open plain chapter: whether it is on its sheet, and the
    sheets the page made in the 120 frames, two seconds, in which nobody touched it."""
    found, taken = {}, _taken(target, part)
    for first in range(0, len(taken), 8):
        pages = {at: _open(target, f"plain-{at}") for at in taken[first:first + 8]}
        for page in pages.values():
            page.evaluate(COUNT_SHEETS)
        for at, page in pages.items():
            found[str(at)] = {"beside": page.evaluate("(section) => Boolean(document.querySelector(section))", _section(at)),
                              "sheets": page.evaluate("() => globalThis.idle"), "errors": page.heard}
            page.close()
    return found


def acts(target, asked: dict) -> dict:
    """For each block of the ``part``, with the comments bar open where ``bar``, and then by mouse alone: the acts
    taken, and what differs between its open chapter and the neighbour."""
    found, ready, taken = {}, {}, _taken(target, asked["part"])
    for kind in ("block", "plain"):
        page = ready[kind] = _open(target, "elsewhere", asked["bar"])
        for at in taken:
            page.evaluate(OPEN, f"plain-{at}")
            if page.evaluate("(section) => Boolean(document.querySelector(section))", _section(at)):
                found.setdefault(str(at), {})[kind] = _walk(page, at, f"{kind}-{at}", keys=not asked["bar"])
    errors = [error for page in ready.values() for error in page.heard]
    return {"errors": errors, "blocks": {at: {"acts": sorted(both["block"]), "differs": _difference(both["block"], both["plain"]),
                                              "shows": both["block"]["untouched"]["shows"],
                                              "whole": both["plain"].get("mark", {}).get("whole", True)}
                                         for at, both in found.items()}}


def _probed(name: str) -> dict:
    """The answers for a Document, which needs a state of its own (test/browser/expectations.yaml). A Document
    with many blocks has more, ``<state>-2`` and so on, each with a share of them: they are recorded side by side."""
    states = [state for state in door.states() if re.fullmatch(re.escape(STATES[name]) + r"(-\d+)?", state)]
    answers = [door.probed(state) for state in states]
    assert answers, f"add the state {STATES[name]} to test/browser/expectations.yaml"
    return {"idle": {at: each for answer in answers for at, each in answer["idle"].items()},
            **{probe: {"errors": [error for answer in answers for error in answer[probe]["errors"]],
                       "blocks": {at: each for answer in answers for at, each in answer[probe]["blocks"].items()}}
               for probe in ("acts", "acts-reviewed")}}


@pytest.mark.parametrize("name", blocks())
def test_every_block_kind_works_in_a_neighbour_as_in_the_open_chapter(name: str) -> None:
    probed = _probed(name)
    kinds = [new for _note, _node, new in blocks()[name]]
    still = probed["idle"]
    assert sorted(map(int, still)) == [*range(len(kinds))]
    assert {", ".join(kinds[int(at)]): each["sheets"] for at, each in still.items() if each["sheets"]} == {}
    assert [", ".join(kinds[int(at)]) for at, each in still.items() if each["beside"] == bool(ALONE & {*kinds[int(at)]})] == []
    assert [error for each in still.values() for error in each["errors"]] == []
    beside = {", ".join(new) for new in kinds if not ALONE & {*new}}
    for probe in ("acts", "acts-reviewed"):
        taken = probed[probe]
        # Every block that is beside another was looked at, and what shows nothing is known.
        assert {", ".join(kinds[int(at)]) for at in taken["blocks"]} == beside
        assert [", ".join(kinds[int(at)]) for at, each in taken["blocks"].items() if "untouched" not in each["acts"]] == []
        assert {kind for at, each in taken["blocks"].items() if not each["shows"] for kind in kinds[int(at)]} == {
            kind for new in kinds if SILENT & {*new} for kind in new}
        assert [", ".join(kinds[int(at)]) for at, each in taken["blocks"].items() if not each["whole"]] == []
        assert {", ".join(kinds[int(at)]): each["differs"] for at, each in taken["blocks"].items() if each["differs"]} == {}
        assert taken["errors"] == []


def test_the_acts_reach_the_controls_a_reader_uses() -> None:
    """A check that found no control would pass: these blocks have to be acted on."""
    acted = {kind: acts for name, found in blocks().items() for at, (_note, _node, new) in enumerate(found)
             for kind in new if (acts := _probed(name)["acts"]["blocks"].get(str(at), {}).get("acts"))}
    for kind in ("bases", "table", "property-editors", "figures:image", "figures:svg", "figures:mermaid", "figures:sankey"):
        assert any(act.endswith("click") for act in acted[kind]) and any(act.endswith("Enter and Tab") for act in acted[kind]), kind
    for kind in ("bases", "callouts:note", "paragraph", "math"):
        assert "mark" in acted[kind], kind
