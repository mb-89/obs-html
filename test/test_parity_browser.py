"""The feature fixture's artifact held to features.md's reading rows, in Claude-preview-like frames.

Reader: whoever changes how the artifact reads, navigates or prints, and the dispatcher reading
[parity/features.md](parity/features.md), whose rows name these tests.

The feature fixture, in which every registered feature appears
(test/fixtures/build_documents.py, features; conftest.py, feature_artifact), is opened
in both preview-like frames (test/preview.py). One interaction script walks it: Home,
previous/next by pointer and keyboard, the contents menu, the filter, a view selection, a figure
reference, and icon counts per region in every chapter. Each step is held to what the design
notes and the artifact's own contents say: the arrows and keys walk the contents' chapters in
order, Home returns to the first, a contents link opens its chapter, a filter that matches
nothing disables both arrows, reader state is never a change, and every icon is painted. The
expectations were the interim adapter's observations on obs's spec until obs#3 deleted it; the
checks moved from the spec to the feature fixture so that the browser tier does not grow with the
spec (obs quality.md, Testing boundaries).

A second check sweeps the artifact in the same frames for covered controls
(test/browser/control-coverage.js) at four widths, one test per frame and width, in both views and
with the bars open and closed, the contents bar with its contents collapsed and expanded: a
covered control fails. Its matrix is owned by artifact-ui.md (chapter controls).

Each test opens the artifact once, in one page its checks reuse. Pointer and keyboard steps are
real input, one round trip each; every other observation is computed in the page and returned as
one structure (the icon counts of every chapter in one evaluation), and Python checks them.

A third check prints one chapter of obs's spec, as this adapter renders the core's Document of it
(test/spec_artifact.py), with --print-chapter, in both formats: the HTML form is the chapter as
the artifact stores it, and the text form is its blocks without markup. It needs the real spec:
the chapter's command fence captured the spec's own CLI help.

Run it alone with `uv run pytest test/test_parity_browser.py`; it renders each artifact once per
run, the spec without the network: the core's Document through the core's test/offline_obs_document.py.
Each test runs on its own worker in the complete suite: one per frame for the interaction
script and one per frame and width for the sweep.
"""
import json
import re
from pathlib import Path

import pytest

from artifacts import artifact_html
from obs_html.artifact_data import decode_artifact_data
from preview import SANDBOXES
from spec_artifact import spec_artifact
from obs_html.cli import main as obs_html

FILTER = "file.name == 'nothing'"

# The page helpers every evaluation below starts with: what each step observes, computed in the
# page and returned as one structure that Python compares.
HELPERS = """
const icons = () => {
    const regions = {};
    const region = (element) => {
        const bar = element.closest("[data-bar]");
        if (bar) return `bar ${bar.dataset.bar}`;
        // The notice center's own tests own its icons.
        if (element.closest("[data-header-notices]")) return null;
        if (element.closest("[data-bars-menu]")) return "bars menu";
        if (element.closest(".chapter-nav-zone")) return "chapter arrows";
        if (element.closest(".chapter-breadcrumbs")) return "breadcrumbs";
        if (!element.closest("[data-chapter-body]")) return "toolbar";
        if (element.closest("table")) return "tables";
        if (element.closest("[class*=mark]")) return "mark rails";
        if (element.closest("[class*=card]")) return "cards";
        return "prose";
    };
    const painted = (element) => {
        const image = element.querySelector("img");
        if (!image) return element.textContent.trim() !== "";
        const masked = !element.classList.contains("resource-icon--monochrome") ||
            getComputedStyle(element).maskImage.includes("url(");
        return image.complete && image.naturalWidth > 0 && masked;
    };
    for (const icon of document.querySelectorAll(".resource-icon")) {
        const name = region(icon);
        if (!name) continue;
        const counts = regions[name] ||= {icons: 0, painted: 0};
        counts.icons += 1;
        if (painted(icon)) counts.painted += 1;
    }
    return Object.fromEntries(Object.entries(regions).sort());
};
// The active chapter's slug; exactly one chapter is active.
const chapter = () => {
    const active = document.querySelectorAll("[data-active-chapter]");
    if (active.length !== 1) {
        throw new Error(`test/test_parity_browser.py: ${active.length} elements carry data-active-chapter, not one`);
    }
    return active[0].getAttribute("data-chapter");
};
// After an input the artifact has settled once the chapter's deferred content is in, every
// image is decoded and one frame has been drawn: a message posted from the frame's callback is a
// task, delivered after that frame's rendering step, so the artifact's requestAnimationFrame and
// ResizeObserver work is done, as control-coverage.js waits. No wall-clock wait.
const settle = async () => {
    await globalThis.obsArtifact.whenChapterReady();
    await Promise.all([...document.querySelectorAll("img")].map((image) => image.decode().catch(() => {})));
    await new Promise((resolve) => requestAnimationFrame(() => {
        const channel = new MessageChannel();
        channel.port1.onmessage = () => resolve();
        channel.port2.postMessage(null);
    }));
};
"""

ICONS = "() => {" + HELPERS + "return icons(); }"
# Settles, then returns the active chapter.
SETTLE = "async () => {" + HELPERS + "await settle(); return chapter(); }"
CHAPTER = "() => {" + HELPERS + "return chapter(); }"
# Every top-level chapter opened from the contents in turn, by a click event on its link: once
# the chapter is active (within 5 s, as Playwright's expect waits) and settled, its icon counts.
CHAPTER_ICONS = "async () => {" + HELPERS + """
    const slugs = [...document.querySelectorAll("[data-toc-tree] a")]
        .map((link) => link.getAttribute("href").slice(1)).filter((slug) => !slug.includes("/"));
    const observed = [];
    for (const slug of slugs) {
        const link = document.querySelector(`[data-toc-tree] a[href="#${CSS.escape(slug)}"]`);
        if (!link) throw new Error(`test/test_parity_browser.py: the contents lost the link to ${slug}`);
        link.dispatchEvent(new MouseEvent("click", {bubbles: true, cancelable: true, composed: true}));
        const deadline = performance.now() + 5000;
        while (document.querySelector("[data-active-chapter]")?.getAttribute("data-chapter") !== slug) {
            if (performance.now() > deadline) {
                throw new Error(`test/test_parity_browser.py: chapter ${slug} did not become active ` +
                    `within 5 s of a click on its contents link; active: ${chapter()}`);
            }
            await new Promise((resolve) => requestAnimationFrame(resolve));
        }
        await settle();
        observed.push([slug, icons()]);
    }
    return observed;
}"""

# A figure reference in the feature fixture and its figure's block anchor (obs input-model, Figure
# captions and references): the reference is in the equations chapter, the figure in the figures chapter.
FIGURE_REFERENCE = ("equations", "#figures/block-plot-figure", "figures--block-plot-figure")
# Opens a chapter the contents do not list by a click event on a link to it, which the
# artifact's own link handling routes as a reader's link; the link is removed again. Settles.
OPEN_CHAPTER = "async (slug) => {" + HELPERS + """
    const link = document.body.appendChild(Object.assign(document.createElement("a"), {href: `#${slug}`}));
    link.dispatchEvent(new MouseEvent("click", {bubbles: true, cancelable: true, composed: true}));
    link.remove();
    await settle();
    return chapter();
}"""
# Whether the element with this id starts within the visible part of the chapter's scroll area.
IN_VIEW = """(id) => {
    const element = document.getElementById(id);
    if (!element) return "missing";
    const box = element.getBoundingClientRect();
    const area = element.closest("[data-chapter-scroll]")?.getBoundingClientRect() ?? {top: 0, bottom: innerHeight};
    return box.height > 0 && box.top >= Math.max(0, area.top) - 1 && box.top < Math.min(innerHeight, area.bottom);
}"""


@pytest.fixture(scope="session")
def spec_html(tmp_path_factory) -> str:
    """obs's spec rendered by this adapter, the run's one shared build (test/spec_artifact.py)."""
    return spec_artifact(tmp_path_factory).read_text(encoding="utf-8")


def interaction_state(frame_kind: str) -> str:
    return f"reading-walk-{frame_kind}"


# The contents links the walk follows: the feature fixture's second, fourth and sixth (its own
# walk held to the page's contents on the fake, interact).
TOC_LINKS = ("#figures", "#figures/plot", "#figures/timeline")
NEXT = '[data-step="1"] .chapter-nav-icon'
PREVIOUS = '[data-step="-1"] .chapter-nav-icon'
SETTLE_STEP = {"wait": SETTLE}


def interaction_plan(name: str = "") -> tuple[list[dict], list[tuple[int, str, str]]]:
    """The interaction script as a browser-door state's steps (test/browser/expectations.yaml,
    ``reading-walk-<frame>``), and what the walk reads after them: (index, kind, label) for each
    pointer click (kind "pointer", its point step's index; its settled chapter is the next step's),
    each settled chapter after a key ("settled") and each page reading interact takes at that step."""
    steps: list[dict] = [{"open": "page"}]
    marks: list[tuple[int, str, str]] = [(0, "start", "")]

    def pointer(selector: str, label: str = "", line: str | None = None) -> None:
        # The click's own step ends once the page settled (wait), so what it measures is the chapter it
        # opened with its deferred figures in, not the scroll on its way there.
        steps.append({"point": selector, **({"line": line} if line else {}), "wait": SETTLE})
        marks.append((len(steps) - 1, "pointer", label))
        steps.append(SETTLE_STEP)

    def key(name: str, label: str = "", focus: str | None = None) -> None:
        steps.append({"press": focus, "key": name, "keyboard": True, "wait": SETTLE})
        steps.append(SETTLE_STEP)
        marks.append((len(steps) - 1, "settled", label))

    def read(label: str) -> None:
        marks.append((len(steps) - 1, "read", label))

    for count in range(1, 5):
        pointer(NEXT, f"next {count} by pointer")
    for count in range(1, 3):
        pointer(PREVIOUS, f"previous {count} by pointer")
    for count, name in enumerate(["ArrowRight", "ArrowRight", "ArrowLeft"], 1):
        key(name, f"key {count} {name}", "[data-chapter-scroll]" if count == 1 else None)
    for count in range(1, 4):
        for _ in range(count):
            pointer(NEXT)
        read("origin")
        key("Enter", "Home by keyboard from", ".chapter-home-link")
    for count in range(1, 4):
        for _ in range(count):
            pointer(NEXT)
        read("origin")
        pointer(".chapter-home-link", "Home by pointer")
    key("Enter", "Home by keyboard after the pointer checks", ".chapter-home-link")
    pointer("[data-menu-button]", "menu button by pointer")
    read("menu shown")
    pointer('[data-dock-bar="toc"]', "contents dock by pointer")
    read("contents shown")
    for href in TOC_LINKS:
        pointer(f'[data-toc-tree] a[href="{href}"]', f"contents link {href} by pointer")
    key("Enter", "Home by keyboard from the contents", ".chapter-home-link")
    read("icons with the contents open")
    steps += [{"bar": "filter"}, {"fill": "[data-filter-input]", "value": FILTER}, SETTLE_STEP,
              {"wait": "() => !/^All /.test(document.querySelector('[data-filter-status]').innerText)"}]
    read("filter applied")
    steps += [{"call": "obsFilter.setExpression", "args": [""]}, SETTLE_STEP]
    read("filter cleared")
    steps += [{"call": "obsArtifact.setViewSelection", "args": ["parity", ["a"], ["a", "b"]]}, SETTLE_STEP]
    read("view selected")
    steps += [{"call": "obsArtifact.setViewSelection", "args": ["parity", [], ["a", "b"]]}, SETTLE_STEP]
    source, href, anchor = FIGURE_REFERENCE
    steps.append({"run": OPEN_CHAPTER, "arg": source})
    pointer(f'[data-chapter-body] a[href="{href}"]', "figure reference by pointer", "first")
    read("figure reference")
    return steps, marks


def interaction_steps(name: str) -> list[dict]:
    """The steps of the interaction state ``name`` (test/browser/expectations.yaml)."""
    return interaction_plan(name)[0]


def interact(fake_page, door_artifact, name: str) -> tuple[list[tuple[str, object]], list[str], list[str]]:
    """The interaction script on the recorded state ``name``, on the fake: ordered (step,
    observation) pairs, design-note violations and page errors.

    The first step, "chapters", is the chapter Home links to, then the contents' top-level
    chapters in order; the navigation steps are checked against it (expected_steps)."""
    from browser import door

    errors: list[str] = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    fake_page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    plan, marks = interaction_plan(name)
    by_step: dict[int, list[tuple[str, str]]] = {}
    for index, kind, label in marks:
        by_step.setdefault(index, []).append((kind, label))
    observed: list[tuple[str, object]] = []
    violations: list[str] = []
    state = {"origin": None, "first": None, "answers": {}}
    chapter = lambda: fake_page.evaluate(CHAPTER)
    visible = lambda selector: fake_page.locator(selector).first.is_visible()
    changed = lambda: fake_page.locator('[data-notice="changed-html"]').count() > 0

    def taken(index: int) -> None:
        if index and plan[index] == SETTLE_STEP:
            pointed = state.pop("spot", None)
            if pointed is not None:
                label, spot = pointed
                then = state["answers"][index]
                result = f"covered by {spot['covered']}, then {then}" if spot["covered"] else then
                if label == "Home by pointer":
                    if result != state["first"]:
                        violations.append(f"Home by pointer from {state['origin']}: {result}, not {state['first']}")
                elif label:
                    observed.append((label, result))

        for kind, label in by_step.get(index, []):
            if kind == "start":
                # The walk: Home, then the listed chapters; screens have no Home, and Home opens the
                # first chapter (artifact-ui.md, Screens).
                observed.append(("chapters", fake_page.evaluate("""() => {
                    const home = document.querySelector(".chapter-home-link").getAttribute("href").slice(1);
                    const listed = [...document.querySelectorAll("[data-toc-tree] a")].map((link) => link.getAttribute("href").slice(1));
                    const chapters = listed.filter((slug) => !slug.includes("/") && slug !== home);
                    return document.documentElement.classList.contains("screens-mode") ? chapters : [home, ...chapters];
                }""")))
                state["first"] = observed[-1][1][0]
                links = fake_page.evaluate("() => [...document.querySelectorAll('[data-toc-tree] a')].map((link) => link.getAttribute('href'))")
                assert tuple(links[index] for index in (1, 3, 5)) == TOC_LINKS, (
                    f"test/test_parity_browser.py: the contents' second, fourth and sixth links are now {links[1:6:2]}; "
                    "set TOC_LINKS to them and record the reading-walk states anew")
                observed.append(("start", chapter()))
                observed.append(("icons on start", fake_page.evaluate(ICONS)))
            elif kind == "pointer":
                state["spot"] = (label, state["answers"][index])
            elif kind == "settled":
                then = state["answers"][index]
                if label == "Home by keyboard from":
                    observed.append((f"Home by keyboard from {state['origin']}", then))
                else:
                    observed.append((label, then))
            elif kind == "read":
                if label == "origin":
                    state["origin"] = chapter()
                elif label == "menu shown":
                    menu = observed.pop()[1]
                    observed.append(("menu button by pointer", (menu, visible("[data-bars-menu]"))))
                elif label == "contents shown":
                    observed.append(("contents shown", visible('[data-bar="toc"]')))
                elif label == "icons with the contents open":
                    observed.append((label, fake_page.evaluate(ICONS)))
                elif label == "filter applied":
                    observed.append((label, (fake_page.locator("[data-filter-status]").inner_text(), [
                        button.is_disabled() for button in fake_page.locator("[data-step]").all()])))
                    if changed():
                        violations.append("applying a filter showed the changed-HTML notice")
                elif label == "filter cleared":
                    observed.append((label, (fake_page.locator("[data-filter-status]").inner_text(), chapter())))
                    if changed():
                        violations.append("clearing a filter showed the changed-HTML notice")
                elif label == "view selected":
                    if changed():
                        violations.append("a view selection showed the changed-HTML notice; reader state is never a "
                                          "change (artifact-ui.md, What counts as a change)")
                elif label == "figure reference":
                    source, href, anchor = FIGURE_REFERENCE
                    reference = observed.pop()[1]
                    shown = fake_page.evaluate(IN_VIEW, anchor)
                    observed.append(("figure reference by pointer", (reference, shown)))
                    if shown is not True:
                        violations.append(f"the figure reference {href} in {source}: {reference}, and its anchor "
                                          f"{anchor} is {'missing' if shown == 'missing' else 'not in view'}")
    recording = door.load_recording(name)
    door.open_state(fake_page, name, door_artifact(name), recording,
                    after_step=lambda index: taken(index), answers=state["answers"])
    observed += [(f"icons in {slug}", icons) for slug, icons in fake_page.evaluate(CHAPTER_ICONS)]
    return observed, violations, errors


# The regions outside the chapter body: the same icons in every chapter.
CHROME = ("toolbar", "chapter arrows", "breadcrumbs", "bars menu")


def expected_steps(steps: list[tuple[str, object]]) -> dict[str, object]:
    """What each navigation step must observe, from the chapters in order (the first step): the
    arrows and keys walk them one by one, Home opens the first, a contents link opens the
    chapter it names, a filter matching nothing disables both arrows and clearing it keeps the
    chapter. Steps it does not name are checked in check_steps."""
    order = dict(steps)["chapters"]
    home = order[0]
    walk = {f"next {count} by pointer": order[count] for count in range(1, 5)}
    walk |= {"previous 1 by pointer": order[3], "previous 2 by pointer": order[2],
             "key 1 ArrowRight": order[3], "key 2 ArrowRight": order[4], "key 3 ArrowLeft": order[3]}
    expected: dict[str, object] = {"start": home, **walk}
    for step, _ in steps:
        if step.startswith("Home by keyboard"):
            expected[step] = home
        elif step.startswith("contents link #"):
            expected[step] = step.removeprefix("contents link #").split("/")[0].removesuffix(" by pointer")
    expected |= {"menu button by pointer": [home, True], "contents dock by pointer": home,
                 "contents shown": True, "filter applied": ["0 chapters.", [True, True]],
                 "filter cleared": ["All chapters.", home],
                 "figure reference by pointer": [FIGURE_REFERENCE[1].split("/")[0].lstrip("#"), True]}
    return expected


def check_steps(steps: list[tuple[str, object]]) -> list[str]:
    """Each step against expected_steps; every icon painted, and the chrome's icons the same in
    every chapter as on start."""
    expected = expected_steps(steps)
    observed = {step: json.loads(json.dumps(value)) for step, value in steps}
    problems = [f"{step}: observed {observed.get(step)!r}, expected {value!r}"
                for step, value in expected.items() if observed.get(step) != value]
    icons = {step: value for step, value in observed.items() if step.startswith("icons ")}
    if len(icons) < 3:
        problems.append(f"icons: observed in {sorted(icons)} only, not on start and in every chapter")
    start = icons.get("icons on start", {})
    for step, regions in icons.items():
        problems += [f"{step}: {region} has {counts['icons'] - counts['painted']} of {counts['icons']} icons unpainted"
                     for region, counts in regions.items() if counts["painted"] != counts["icons"]]
        problems += [f"{step}: {region} shows {regions.get(region)}, on start {start.get(region)}"
                     for region in CHROME if regions.get(region) != start.get(region)]
    problems += [f"icons on start: no icon in {region}" for region in CHROME if not start.get(region, {}).get("icons")]
    return problems


@pytest.mark.dom
@pytest.mark.parametrize("frame_kind", [
    pytest.param(frame_kind, marks=pytest.mark.xdist_group(f"parity-{frame_kind}")) for frame_kind in SANDBOXES])
def test_the_artifact_reads_as_its_contents_and_design_notes_say_in_preview_frames(
        fake_page, door_artifact, frame_kind: str) -> None:
    steps, violations, errors = interact(fake_page, door_artifact, interaction_state(frame_kind))
    problems = check_steps(steps)
    problems += [f"design notes: {violation}" for violation in violations]
    problems += [f"page error: {error}" for error in errors]
    assert not problems, f"test/test_parity_browser.py, {frame_kind} frame:\n" + "\n".join(problems)


def test_the_step_check_names_a_step_that_went_elsewhere() -> None:
    """The check is not vacuous: an arrow that skips a chapter and an unpainted icon are named."""
    regions = {region: {"icons": 1, "painted": 1} for region in CHROME}
    steps = [("chapters", ["home", "a", "b", "c", "d"]), ("start", "home"), ("icons on start", regions),
             ("next 1 by pointer", "b"), ("icons in a", {**regions, "prose": {"icons": 2, "painted": 1}}),
             ("icons in b", regions)]
    problems = check_steps(steps)
    assert "next 1 by pointer: observed 'b', expected 'a'" in problems
    assert "icons in a: prose has 1 of 2 icons unpainted" in problems
    assert not any(problem.startswith("start:") for problem in problems)


COVERAGE = Path(__file__).parent / "browser" / "control-coverage.js"
# Each width is swept in its own opened artifact, so the widths run on parallel workers.
WIDTHS = (360, 700, 1100, 1600)
# Show as pages on and off; off, the feature fixture shows screens, the layout it opens in
# (artifact-ui.md, Screens), and an artifact that opens paged shows continuous reading.
VIEWS = ("pages", "continuous")


# The contents bar, which the sweep opens with its contents collapsed and expanded.
CONTENTS = "toc"


def layout_name(layout: list[str] | None) -> str:
    if not layout:
        return "no bar open"
    contents = f", its contents {layout[2]}" if len(layout) > 2 else ""
    return f"the {layout[0]} bar docked {layout[1]}{contents}"


def sweep_layouts(bars: list[str]) -> tuple[list, list]:
    """The bar layouts the sweep checks on every chapter, and those it checks on the first only.

    On every chapter: no bar, the Filter bar in each dock direction (bars of one side shape the
    reader alike) and the Comments bar, whose review mode reshapes the reader. On the first
    chapter, every other bar on its default side, the contents bar twice: with its contents
    collapsed and expanded.
    """
    docked = "filter" if "filter" in bars else bars[0]
    layouts = [None, *([docked, side] for side in ("right", "left", "top", "bottom")),
               *([bar, "right"] for bar in bars if bar == "comments")]
    first = [layout for bar in bars if [bar, "right"] not in layouts
             for layout in ([[bar, "right", state] for state in ("collapsed", "expanded")]
                            if bar == CONTENTS else [[bar, "right"]])]
    return layouts, first


# The feature fixture's sweep is a probe: the one Chromium runs control-coverage.js's own walk, and the
# recording keeps what it answers, the faults of each check (feature_steps). The fixtures that hold the
# script itself run on the fake browser from recorded states (test/browser/expectations.yaml, the block
# "test_parity_browser.py"): each view, chapter and bar layout they check is a step of its own, and the
# check is one step (control-coverage.js with {check: true}) within which the recording answers
# Chromium's boxes, client rects, scroll offsets and hit tests in the order the check asked them
# (``within: hits``). Their steps are coverage_steps(name).
COVERAGE_SCRIPT = COVERAGE.relative_to(Path(__file__).parents[1]).as_posix()
# The page's top-level chapters, as control-coverage.js finds them, and its bars.
DISCOVERED = """() => [[...document.querySelectorAll("[data-toc-tree] a")].map((link) => link.getAttribute("href").slice(1))
    .filter((slug) => !slug.includes("/")),
    [...new Set([...document.querySelectorAll("[data-dock-bar]")].map((button) => button.dataset.dockBar))]]"""

# A control under another element: a cover over Home, laid where Home's box is.
COVER_HOME = """() => {
    const box = document.querySelector(".chapter-home-link").getBoundingClientRect();
    const cover = document.createElement("div");
    cover.className = "cover";
    cover.setAttribute("aria-label", "Cover");
    Object.assign(cover.style, {position: "fixed", left: `${box.left}px`, top: `${box.top}px`,
        width: `${box.width}px`, height: `${box.height}px`, zIndex: "2147483647"});
    document.body.append(cover);
}"""
# The self-link fixture's link made to wrap with its lines on either side of the reader, on every open.
WRAP_SELF_LINK = """() => {
    const open = obsArtifact.activateChapter;
    obsArtifact.activateChapter = async (...request) => {
        const opened = await open(...request);
        const link = document.querySelector('[data-chapter-body] a.internal-link[href="#long"]');
        if (link) {
            link.innerHTML = "Lo<br>ng";
            link.insertAdjacentHTML("beforebegin", '<span style="display:inline-block;width:1200px"></span>');
            link.closest("p").insertAdjacentHTML("beforebegin",
                '<p><span style="display:inline-block;width:700px"></span><a href="#short">Short</a></p>');
        }
        return opened;
    };
}"""
# Button E far down the chapter, under a cover once scrolled to the middle, and button B below it in
# an absolutely positioned box, on every open.
FAR_BUTTONS = """() => {
    const open = obsArtifact.activateChapter;
    obsArtifact.activateChapter = async (...request) => {
        const opened = await open(...request);
        document.querySelector("[data-chapter-body]").insertAdjacentHTML("beforeend",
            '<div style="height:2000px"></div>' +
            '<button style="display:block;width:120px" aria-label="E">E</button>' +
            `<div style="height:${innerHeight * 0.3}px"></div>` +
            '<div style="position:relative;height:24px"><div style="position:absolute;top:0;left:0">' +
            '<button style="display:block;width:120px" aria-label="B">B</button></div></div>' +
            '<div style="height:2000px"></div>');
        const box = document.querySelector('[aria-label="E"]').getBoundingClientRect();
        if (!document.querySelector(".cover")) {
            const cover = document.createElement("div");
            cover.className = "cover";
            cover.setAttribute("aria-label", "Cover");
            Object.assign(cover.style, {position: "fixed", left: `${box.left - 4}px`,
                top: `${innerHeight / 2 - 60}px`, width: `${box.width + 8}px`, height: "120px",
                zIndex: "2147483647"});
            document.body.append(cover);
        }
        return opened;
    };
}"""
CONTENTS_STATES = [["toc", "right", "expanded"], ["toc", "right", "collapsed"]]


def one_chapter_document() -> dict:
    from documents import chapter, document, heading, paragraph

    return document("Sweep", chapter("one", "One", heading(1, "One"), paragraph("Text.")))


def nested_document() -> str:
    """The contents-state test's artifact: a chapter with a nested one, and a third."""
    from documents import chapter, document, heading, paragraph

    return artifact_html(document("Sweep", chapter(
        "one", "One", heading(1, "One"), paragraph("Text."),
        children=(chapter("two", "Two", heading(1, "Two"), paragraph("Text.")),)),
        chapter("three", "Three", heading(1, "Three"), paragraph("Text."))))


def one_chapter() -> str:
    return artifact_html(one_chapter_document())


def self_link() -> str:
    return artifact_html(json.loads((Path(__file__).parent / "fixtures" / "documents" / "self-link.json")
                                    .read_text(encoding="utf-8")))


# The feature fixture's top-level chapters and bars, as its contents and dock list them; the sweep
# holds the page to them, so a fixture change that adds one names the states to record anew.
FEATURE_CHAPTERS = ["overview", "figures", "equations", "tables", "prose", "references"]
FEATURE_BARS = ["toc", "filter", "search", "comments", "settings"]
# The feature fixture's sweep, one recorded state per (frame kind, width, view, chapter).
FEATURE_SWEEP = [(frame_kind, width, view, chapter) for frame_kind in SANDBOXES for width in WIDTHS
                 for view in VIEWS for chapter in FEATURE_CHAPTERS]


def coverage_state(frame_kind: str, width: int, view: str, chapter: str) -> str:
    return f"coverage-features-{frame_kind}-{width}-{view}-{chapter}"


def coverage_plan(name: str) -> dict:
    """What the state ``name`` sweeps: its views, layouts on every chapter and on the first only,
    chapters, and the page function that prepares the page first, where any. A feature fixture's
    state sweeps one chapter in one view, with the first chapter's own layouts where it is the
    first (sweep_layouts)."""
    for frame_kind, width, view, chapter in FEATURE_SWEEP:
        if name == coverage_state(frame_kind, width, view, chapter):
            layouts, first = sweep_layouts(FEATURE_BARS)
            return {"views": [view], "layouts": layouts, "chapters": [chapter],
                    "first": first if chapter == FEATURE_CHAPTERS[0] else []}
    return {
        "coverage-contents-state": {"views": list(VIEWS), "layouts": [None], "first": CONTENTS_STATES,
                                    "chapters": ["one", "two", "three"]},
        "coverage-covered-control": {"views": ["pages"], "layouts": [None], "first": [], "chapters": ["one"],
                                     "prepare": COVER_HOME},
        "coverage-self-link": {"views": ["continuous"], "layouts": [["comments", "right"]], "first": [],
                               "chapters": ["long", "short"], "prepare": WRAP_SELF_LINK},
        "coverage-scrolled-control": {"views": ["continuous"], "layouts": [None], "first": [], "chapters": ["one"],
                                      "prepare": FAR_BUTTONS},
    }[name]


def coverage_sweep(name: str) -> tuple[list[dict], dict[int, tuple]]:
    """The state's steps, as control-coverage.js takes them in one page function, and the index of
    each check step with the (view, layout, chapter) it checks."""
    plan = coverage_plan(name)
    steps: list[dict] = [{"open": "page"}]
    if plan.get("prepare"):
        steps.append({"run": plan["prepare"]})
    checks: dict[int, tuple] = {}
    opened = None
    for view in plan["views"]:
        for index, chapter in enumerate(plan["chapters"]):
            for number, layout in enumerate(plan["layouts"] if index else [*plan["layouts"], *plan["first"]]):
                arrange = {"layout": layout}
                if opened:
                    arrange["close"] = opened
                if not index and not number:
                    arrange["paged"] = view == "pages"
                if not number:
                    arrange["chapter"] = chapter
                steps.append({"run": COVERAGE_SCRIPT, "arg": {"arrange": arrange}})
                checks[len(steps)] = (view, layout, chapter)
                steps.append({"run": COVERAGE_SCRIPT, "arg": {"check": True}})
                opened = layout[0] if layout else None
    return steps, checks


def coverage_steps(name: str) -> list[dict]:
    """The steps of the coverage state ``name`` (test/browser/expectations.yaml)."""
    return coverage_sweep(name)[0]


def feature_steps(name: str) -> list[dict]:
    """The steps of the feature fixture's state ``name``: the sweep's own walk of its view and chapter,
    a probe whose answer the recording keeps, and the chapters and bars the page lists."""
    plan = coverage_plan(name)
    return [{"open": "page"},
            {"probe": "sweep", "script": COVERAGE_SCRIPT, "arg": {
                "views": plan["views"], "layouts": plan["layouts"], "chapters": plan["chapters"],
                "firstChapterLayouts": plan["first"]}},
            {"probe": "discovered", "script": "test/test_parity_browser.py::DISCOVERED"}]


def covered(fake_page, door_artifact, name: str) -> tuple[list[dict], list[str], list[list[str]]]:
    """The sweep of the recorded state ``name`` on the fake: each check's {view, layout, chapter,
    controls, faults}, the page errors, and the chapters and bars the page lists."""
    from browser import door

    errors: list[str] = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    fake_page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    answers = door.open_state(fake_page, name, door_artifact(name), door.load_recording(name))
    _, checks = coverage_sweep(name)
    results = [{"view": view, "layout": layout, "chapter": chapter, **answers[index]}
               for index, (view, layout, chapter) in checks.items()]
    return results, errors, fake_page.evaluate(DISCOVERED)


@pytest.mark.parametrize(("frame_kind", "width", "view", "chapter"), [
    pytest.param(*case, id="-".join(map(str, case))) for case in FEATURE_SWEEP])
def test_no_control_is_covered_in_preview_frames(frame_kind: str, width: int, view: str, chapter: str) -> None:
    """No visible control lies under another element's pointer area (test/browser/control-coverage.js),
    as the one Chromium answered the sweep."""
    from browser import door

    state = coverage_state(frame_kind, width, view, chapter)
    probed, errors = door.probed(state), door.page_errors(state)
    results, (chapters, bars) = probed["sweep"], probed["discovered"]
    assert (chapters, bars) == (FEATURE_CHAPTERS, FEATURE_BARS), (
        "test/test_parity_browser.py: the feature fixture's chapters or bars changed; set FEATURE_CHAPTERS and "
        "FEATURE_BARS to them and record the coverage states anew with `uv run python test/browser/record.py`")
    ours: dict[tuple[str, str], dict[str, list[str]]] = {}
    for result in results:
        for fault in result["faults"]:
            where = f"at {width}px in the {result['view']} view with {layout_name(result['layout'])}"
            ours.setdefault((fault["control"], where), {}).setdefault(fault["covering"], []).append(result["chapter"])
    for error in errors:
        ours.setdefault(("page error", error), {})
    problems = [
        f"page error: {where}" if control == "page error" else f"{control} is covered {where} by "
        + "; ".join(f"{covering} (in {', '.join(chapters)})" for covering, chapters in coverings.items())
        for (control, where), coverings in ours.items()
    ]
    assert not problems, (
        f"test/test_parity_browser.py: controls covered by another element's pointer area, {frame_kind} "
        "frame. Remedy: give the control clearance from what covers it (obs artifact-ui.md, chapter "
        "controls):\n" + "\n".join(problems))


def test_the_sweep_covers_every_frame_width_view_and_chapter() -> None:
    """Every frame, width, view and chapter is a recorded state of its own, and its sweep checked every
    layout the plan names, in the plan's order; none is left out."""
    from browser import door

    assert FEATURE_SWEEP == [(frame_kind, width, view, chapter) for frame_kind in SANDBOXES for width in WIDTHS
                             for view in VIEWS for chapter in FEATURE_CHAPTERS]
    for case in FEATURE_SWEEP:
        plan = coverage_plan(coverage_state(*case))
        checked = door.probed(coverage_state(*case))["sweep"]
        assert [(each["view"], each["layout"], each["chapter"]) for each in checked] == [
            (case[2], layout, case[3]) for layout in [*plan["layouts"], *plan["first"]]]
        assert all(each["controls"] for each in checked), f"{case}: a check found no control"


def test_the_sweep_checks_the_contents_bar_collapsed_and_expanded() -> None:
    """In both views and at every width, the sweep opens the contents bar on the first chapter
    twice, once with its contents collapsed and once expanded; every other bar once."""
    bars = ["toc", "filter", "comments", "search", "settings"]
    layouts, first = sweep_layouts(bars)
    assert [layout for layout in first if layout[0] == "toc"] == [
        ["toc", "right", "collapsed"], ["toc", "right", "expanded"]]
    assert all(len(layout) == 2 for layout in [*layouts[1:], *first] if layout[0] != "toc")
    assert {layout[0] for layout in [*layouts[1:], *first]} == set(bars)


def test_the_coverage_states_take_the_sweeps_order() -> None:
    """Each coverage state checks what control-coverage.js's own walk checks, in its order: every
    view, then every chapter, the first with its extra layouts, each layout once."""
    for name in ("coverage-contents-state", "coverage-self-link"):
        plan = coverage_plan(name)
        expected = [(view, layout, chapter) for view in plan["views"]
                    for index, chapter in enumerate(plan["chapters"])
                    for layout in (plan["layouts"] if index else [*plan["layouts"], *plan["first"]])]
        assert list(coverage_sweep(name)[1].values()) == expected


@pytest.mark.dom
def test_the_sweep_sets_the_contents_state_it_checks(fake_page, door_artifact) -> None:
    """The contents' state is the one the layout names, whatever an earlier check left: opening
    a nested chapter expands its parent in the contents, and the next view's collapsed check
    still sees it collapsed."""
    results, errors, (chapters, _) = covered(fake_page, door_artifact, "coverage-contents-state")
    assert chapters == coverage_plan("coverage-contents-state")["chapters"]
    counts = {(result["view"], result["layout"][2]): result["controls"]
              for result in results if result["layout"]}
    for view in VIEWS:
        assert counts[(view, "collapsed")] < counts[(view, "expanded")], counts
    assert counts[("pages", "collapsed")] == counts[("continuous", "collapsed")], counts
    assert counts[("pages", "expanded")] == counts[("continuous", "expanded")], counts
    assert [fault for result in results for fault in result["faults"]] == []
    assert errors == []


@pytest.mark.dom
def test_the_sweep_names_a_covered_control_and_what_covers_it(fake_page, door_artifact) -> None:
    """The sweep is not vacuous: a control under another element is a fault naming both."""
    results, errors, _ = covered(fake_page, door_artifact, "coverage-covered-control")
    faults = {(fault["control"], fault["covering"]) for result in results for fault in result["faults"]}
    assert ('a.chapter-home-link "Home"', 'div.cover "Cover"') in faults, faults
    assert errors == []


@pytest.mark.dom
def test_the_sweep_reaches_a_self_link_whose_lines_lie_on_either_side_of_the_reader(fake_page, door_artifact) -> None:
    """The fault #251 met in obs's spec, at 360 px with the Comments bar docked right: review mode
    makes the body wider than the reader, and the note's link to itself wraps with its first line
    right of the reader's view and its second left of it. Scrolled to as a whole, it shows neither;
    the sweep then scrolls to one line, as a reader does. The self-link fixture's link is made to
    wrap so, on every open: a spacer and a line break, and a link before it that scrolls the reader
    between the two lines."""
    results, errors, (chapters, _) = covered(fake_page, door_artifact, "coverage-self-link")
    assert chapters == [result["chapter"] for result in results] == ["long", "short"]
    assert [fault for result in results for fault in result["faults"]] == []
    assert errors == []


@pytest.mark.dom
def test_the_sweep_reaches_a_control_an_earlier_scroll_brought_into_view(fake_page, door_artifact) -> None:
    """After a scroll the sweep looks again only at controls the scroll can have brought into view;
    one it brought there is still reached where it then stands. Button E, far down the chapter,
    is scrolled to the middle, under a cover; that scroll brings button B, below it in an
    absolutely positioned box (as the review gutter's buttons are), into view uncovered, so B is
    reached there. Scrolled to the middle itself, B would be under the cover too."""
    results, errors, _ = covered(fake_page, door_artifact, "coverage-scrolled-control")
    faults = [(fault["control"], fault["covering"]) for result in results for fault in result["faults"]]
    assert faults == [('button "E"', 'div.cover "Cover"')], faults
    assert errors == []


# The spec chapter --print-chapter prints, and what its source note shows: its heading and the
# live help its command fence captured.
PRINTED_CHAPTER = "design-input-cli"
PRINTED_TEXT = ("CLI", "usage: obs-document")


@pytest.mark.parametrize("chapter_format", ["html", "text"])
def test_a_printed_spec_chapter_is_the_stored_chapter(spec_html: str, tmp_path: Path, chapter_format,
                                                      capsys) -> None:
    """obs-html --print-chapter prints a spec chapter as the artifact stores it: the HTML form is the
    stored HTML, the text form one line per block without markup, and both show the note's heading
    and its command fence's output."""
    artifact = tmp_path / "spec.html"
    artifact.write_text(spec_html, encoding="utf-8")
    assert obs_html(["--print-chapter", str(artifact), PRINTED_CHAPTER, "--chapter-format", chapter_format]) == 0
    printed = capsys.readouterr().out
    stored = next(note["html"] for note in decode_artifact_data(spec_html)["notes"] if note["slug"] == PRINTED_CHAPTER)
    if chapter_format == "html":
        assert printed == stored
        assert re.search(r'<pre class="command-output"[^>]*><code>', printed)
    else:
        assert not re.search(r"</?(p|h\d|pre|code|a)[ >]", printed), printed[:400]
        assert printed.count("\n") > 10
    lines = [line.strip() for line in re.sub(r"<[^>]+>", "\n", printed).splitlines()]
    assert all(any(line.startswith(text) for line in lines) for text in PRINTED_TEXT), printed[:400]
