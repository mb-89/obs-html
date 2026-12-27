"""The browser door's states, recordings and conformance (test/browser/browser-door.md, Recording and replay).

Reader: whoever records the browser door's states, opens a state in the fake browser, or reads why
the conformance check (test/test_browser_door.py) failed.

test/browser/expectations.yaml holds the expectations and the states. A state's artifact is built
with the library fakes and the build instant fixed (``build_artifact``); its ``digest`` is the
recording's ``artifactDigest``. ``record_state`` records a state: the fake browser first lists, by
step, each key and call the page asked (``listed``), then the one Chromium opens the state, runs
each step and, after it, every expectation's probe over those keys (``measure``). A recording is no
source: a test run makes it (test/browser/record.py) as test/browser/recordings/<state>.json, a folder
Git ignores. ``open_state`` opens a state in the fake with its recording, so the fake answers every supplied call from the latest step reached, and ``conformance`` compares
the fake's computed answers with the recording's, naming the state, the step, the key and both
answers where they differ.
"""
from __future__ import annotations

import base64
import contextlib
import functools
import hashlib
import importlib
import inspect
import json
import os
import re
import traceback
from importlib import metadata
from pathlib import Path

import yaml

BROWSER = Path(__file__).parent
ROOT = BROWSER.parents[1]
EXPECTATIONS = BROWSER / "expectations.yaml"
# The recordings a test run makes; Git ignores the folder (.gitignore).
RECORDINGS = BROWSER / "recordings"
DOOR_KEY = BROWSER / "door-key.js"
OWNER = "test/browser/door.py"
NOTE = "test/browser/browser-door.md"
# What records the states anew.
REMEDY = "uv run python test/browser/record.py"
# The build instant of every state's artifact (SOURCE_DATE_EPOCH), so that its digest changes
# exactly when the page does.
BUILD_EPOCH = "1700000000"
# The obs-html version every state's artifact names in its generation stamp, so that a version bump
# alone leaves every digest as it was (browser-door.md, When hot tests run).
STAMP_VERSION = "0.1.0"
# The lockfile whose Playwright pin gives the hot tests' Chromium revision.
LOCK = ROOT / "uv.lock"
# The local themes the feature fixture carries (spec/configuration.md, Local themes), as
# test/conftest.py's feature_artifact builds it.
LOCAL_THEMES = ROOT / "test" / "fixtures" / "local-themes"
# A one-pixel image, the fixture Document's logo.
PIXEL = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
# The artifact's ready mark, in a top-level page and in a frame.
READY = "() => document.documentElement.dataset.artifactStatus === 'ready'"
# Two animation frames: what a page shows once the work a step started has been painted.
SETTLED = "() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))"
# The stylesheets' media rules, as the page states them: the media expectation asks each of them too.
MEDIA_RULES = """() => {
    const found = new Set();
    const walk = (rules) => {
        for (const rule of rules || []) {
            const text = rule.media?.mediaText || rule.conditionText || "";
            if (rule.constructor?.name === "CSSMediaRule" || rule.type === 4) { if (text) found.add(text); }
            if (rule.cssRules) walk(rule.cssRules);
        }
    };
    for (const sheet of document.styleSheets) {
        try { walk(sheet.cssRules); } catch (error) {}
    }
    return [...found];
}"""
# Every image of the page: the image-size expectation is asked of each, since a test reads an
# image's decoded size where the runtime does not (browser-door.md, The browser door's expectations).
IMAGES = "(door) => [...document.querySelectorAll('img')].map((image) => door.key(image))"
# A state's own reads (expectations.yaml, ``reads``) as cascade reads of the elements their selectors
# find now: ``<key>|<property>``, the form the runtime's own reads take.
READS = """(door) => door.asked.flatMap((read) => {
    const separator = read.lastIndexOf("|");
    const element = document.querySelector(read.slice(0, separator));
    return element ? [`${door.key(element)}|${read.slice(separator + 1)}`] : [];
})"""

# A state's own boxes (expectations.yaml, ``boxes``): the keys of every element each selector finds
# now, so the recording answers the boxes and sizes (client and scroll) its tests read on the fake.
BOXES = """(door) => door.asked.flatMap((selector) => [...document.querySelectorAll(selector)].map(door.key))"""
# The key of the element a scroll step with ``hit: true`` scrolls into view (``[selector, nth]``).
HIT = """(door) => { const element = document.querySelectorAll(door.asked[0])[door.asked[1]];
    return element ? door.key(element) : null; }"""
# A state's own ranges (expectations.yaml, ``ranges``): the text keys (``<element key>|text:<n>``, the
# element's nth text child) of every text node inside each element each selector finds now, and the
# keys of the elements inside it, so the recording answers what a Range over its text reports.
RANGES = """(door) => door.asked.flatMap((selector) => [...document.querySelectorAll(selector)].flatMap((element) => {
    const keys = [door.key(element)];
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        if (node.nodeType === 1) { keys.push(door.key(node)); continue; }
        const texts = [...node.parentNode.childNodes].filter((child) => child.nodeType === 3);
        keys.push(`${door.key(node.parentNode)}|text:${texts.indexOf(node) + 1}`);
    }
    return keys;
}))"""


@functools.cache
def _loaded() -> dict:
    loaded = yaml.load(EXPECTATIONS.read_text(encoding="utf-8"), Loader=LOADER)
    # A state's steps may be ``<module>.py::<function>``: a function of a test module that returns
    # them for the state's name, where they follow from a test's own matrix.
    for name, state in loaded["states"].items():
        if isinstance(state.get("steps"), str):
            module, function = state["steps"].split("::")
            state["steps"] = getattr(importlib.import_module(Path(module).stem), function)(name)
    return loaded


def states() -> dict[str, dict]:
    return _loaded()["states"]


def expectations() -> list[dict]:
    return _loaded()["expectations"]


def given(expectation: dict, state: dict, step: int | None = None) -> bool:
    """Whether the state's context, and after ``step`` (any step where None) the step, meet the
    expectation's given precondition; ``step: last`` is the state's last step."""
    precondition = dict(expectation.get("given") or {})
    last = precondition.pop("step", None)
    if last is not None and step is not None and step != len(state["steps"]) - 1:
        return False
    return all(state["context"].get(name) == value for name, value in precondition.items())


def asked_in(state: dict, kind: str | None = None, step: int | None = None) -> list[dict]:
    """The expectations the state asks (after ``step``, where given), of one kind where ``kind`` is
    given, in the file's order; none the state names in ``unasked`` (a state whose many steps read
    their answers in order within each step, whose computed reads other states hold the fake to)."""
    unasked = set(state.get("unasked") or [])
    return [each for each in expectations() if given(each, state, step) and kind in (None, each["kind"])
            and each["name"] not in unasked]


# ---- Artifacts

@contextlib.contextmanager
def _environment(**values: str):
    earlier = {name: os.environ.get(name) for name in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for name, value in earlier.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def build_feature_file(document: Path, target: Path) -> None:
    """Build a Document file as the browser tier opens it: with its notes' way from the page, so the
    source file row is a link (spec/cli.md, Source file links), and with the fixture's local themes,
    so it carries the popups feature's style-sync part."""
    from obs_html import cli

    with _environment(OBS_HTML_LOCAL_FOLDER=str(LOCAL_THEMES)):
        built = cli.main([str(document), str(target), "--vault-link", "../vault"])
    assert built == 0, f"{OWNER}: obs-html could not render {document.relative_to(ROOT).as_posix()}"


def build_artifact(name: str, folder: Path) -> Path:
    """The state's artifact, built into ``folder`` with the library fakes this process embeds
    (test/library_fakes.py) and SOURCE_DATE_EPOCH fixed at BUILD_EPOCH: a Document file, or
    ``<module>::<function>``, a function of a test module that returns the Document to render or
    the artifact's HTML, which it builds in the current folder. It is built from ``folder``,
    outside this checkout: a build records the commit and version of the repository it runs in as
    its target (spec/artifact-ui.md, Generation provenance), which would change the digest with
    every commit of this one."""
    source = states()[name]["artifact"]
    folder = folder.resolve()
    target = folder / "artifact.html"
    with _environment(SOURCE_DATE_EPOCH=BUILD_EPOCH), contextlib.chdir(folder), _stamp_version():
        if "::" in source:
            from obs_html import build_time
            from obs_html.config import load_config
            from obs_html.render import render

            module, function = source.split("::")
            built = getattr(importlib.import_module(Path(module).stem), function)()
            if isinstance(built, str):
                target.write_text(built, encoding="utf-8", newline="\n")
            else:
                target.write_text(render(built, load_config(), built=build_time.instant(os.environ), target_root=folder),
                                  encoding="utf-8", newline="\n")
        else:
            build_feature_file(ROOT / source, target)
    return target


@contextlib.contextmanager
def _stamp_version():
    """The generation stamp names STAMP_VERSION as obs-html's version while a state's artifact builds."""
    from unittest import mock

    from obs_html import render

    real = render.version
    with mock.patch.object(render, "version", lambda name: STAMP_VERSION if name == "obs-html" else real(name)):
        yield


_DIAGRAM = re.compile(r'(<svg id="diagram-[0-9a-f]+")(.*)', re.S)
_SVG_IMAGE = re.compile(r"data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)")


def without_font_measures(svg: str) -> str:
    """A Mermaid drawing with each number after its id as 0: the core measures its labels in the
    build machine's fonts, so its lengths differ between Windows and Linux (obs#952). Its id is its
    source's, so another diagram stays another drawing; any other SVG is returned as it is."""
    drawing = _DIAGRAM.match(svg)
    if drawing is None:
        return svg
    # ``data-points`` holds an edge's points again, as base64 of their JSON.
    drawn = re.sub(r' data-points="[^"]*"', "", drawing[2])
    return drawing[1] + re.sub(r"-?\d+(?:\.\d+)?(?:e-?\d+)?", "0", drawn)


def _image_without_font_measures(match: re.Match) -> str:
    svg = base64.b64decode(match[1]).decode("utf-8")
    drawn = without_font_measures(svg)
    return match[0] if drawn == svg else drawn


def digest(path: Path) -> str:
    """The digest of the artifact at ``path`` (_digest), once for each file: many states open one artifact."""
    stat = path.stat()
    return _digest(path, stat.st_mtime_ns, stat.st_size)


@functools.lru_cache(maxsize=None)
def _digest(path: Path, _changed: int, _size: int) -> str:
    """The SHA-256 of the artifact with its data island decoded and its source archive listed by
    member name and member SHA-256: the digest names what the page holds, not the bytes this host's
    zlib compressed the island and the ZIP to (zlib-ng and zlib differ), nor the lengths its fonts
    gave a Mermaid drawing (without_font_measures)."""
    import zipfile
    from io import BytesIO

    from obs_html import source_archive
    from obs_html.artifact_data import ARTIFACT_PATTERN, decode_artifact_data, serialize_artifact_data

    text = path.read_bytes().decode("utf-8")
    if island := ARTIFACT_PATTERN.search(text):
        text = (text[:island.start()] + '<script id="artifact-data">'
                + serialize_artifact_data(decode_artifact_data(text)) + text[island.end(2):])
    if (archive := source_archive.embedded(text, path)) is not None:
        with zipfile.ZipFile(BytesIO(archive)) as zipped:
            members = [[info.filename, hashlib.sha256(zipped.read(info)).hexdigest()]
                       for info in zipped.infolist()]
        text = source_archive._ISLAND.sub(lambda match: match[0].replace(match[1], json.dumps(members)), text, count=1)
    text = _SVG_IMAGE.sub(_image_without_font_measures, text)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---- Recordings

# The fixture Document's printed PDF, the supplied answer of the print expectation that
# test_pdf.py records and the PDF inspection tools read (test_pdf_inspect.py).
PRINTED_PDF = RECORDINGS / "fixture-print.pdf"


def print_fixture(folder: Path) -> Path:
    """Print the fixture Document by this repository's own PDF path into ``folder``, with its image
    beside it and the build instant fixed at BUILD_EPOCH, so that two prints are equal."""
    import base64

    from obs_html import cli

    (folder / "images").mkdir(parents=True, exist_ok=True)
    (folder / "images" / "logo.png").write_bytes(base64.b64decode(PIXEL))
    pdf = folder / "artifact.pdf"
    with _environment(SOURCE_DATE_EPOCH=BUILD_EPOCH):
        assert cli.main([str(ROOT / "test" / "fixtures" / "documents" / "document.json"), str(pdf)]) == 0, (
            f"{OWNER}: obs-html could not print the fixture Document")
    return pdf


def recording_path(name: str) -> Path:
    """The file that holds the state's recording."""
    return RECORDINGS / f"{name}.json"


# libyaml's parser where PyYAML has it: expectations.yaml runs to thousands of lines.
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def load_recording(name: str) -> dict | None:
    path = recording_path(name)
    if not path.is_file():
        return None
    return {**json.loads(path.read_bytes()), "steps": states()[name]["steps"]}


def write_recording(recording: dict) -> Path:
    """Write the recording, with the digest of its steps in their place, in one move: a reader finds
    the one before it or this one, never a part."""
    path = recording_path(recording["state"])
    path.parent.mkdir(exist_ok=True)
    written = path.with_suffix(f".{os.getpid()}")
    written.write_text(json.dumps({name: value for name, value in recording.items() if name != "steps"}), encoding="utf-8")
    written.replace(path)
    return path


# The drag step's page function: the mouse's pointerdown at the element's centre, three moves to
# ``by`` pixels from it and the pointerup there, each a PointerEvent of the mouse (pointer 1).
DRAG = """([selector, nth, [dx, dy]]) => {
    const element = document.querySelectorAll(selector)[nth];
    const box = element.getBoundingClientRect();
    const [x, y] = [box.left + box.width / 2, box.top + box.height / 2];
    const fire = (type, at) => element.dispatchEvent(new PointerEvent(type, {pointerId: 1, pointerType: 'mouse',
        isPrimary: true, bubbles: true, cancelable: true, clientX: x + dx * at, clientY: y + dy * at}));
    fire('pointerdown', 0);
    for (const at of [1 / 3, 2 / 3, 1]) fire('pointermove', at);
    fire('pointerup', 1);
}"""


# Where a ``point`` step clicks: the element scrolled into view, the centre of its box or first line
# box, and what lies over that point (its owning control's label), "" where the element is on top.
POINT = """([selector, first]) => {
    const element = document.querySelector(selector);
    element.scrollIntoView({block: "nearest"});
    const box = first ? element.getClientRects()[0] : element.getBoundingClientRect();
    const x = box.x + box.width / 2, y = box.y + box.height / 2;
    const top = document.elementFromPoint(x, y);
    const owner = top && !element.contains(top)
        ? (top.closest("[data-step], [data-bar], button, a, summary") || top) : null;
    return {x, y, covered: owner ? (owner.getAttribute("aria-label") || owner.className || owner.tagName) : ""};
}"""


# ---- Steps, in either engine: a Playwright Page or Frame, or a FakePage

def wait(target, until: str):
    """Wait until ``until`` holds: a page function (an arrow or a function) until it returns a truthy
    value, else a selector until it finds an element."""
    if "=>" in until or until.lstrip().startswith(("function", "async")):
        return target.wait_for_function(until)
    else:
        target.wait_for_selector(until, state="attached")


def run_step(target, step: dict):
    """Take a state's step (_take_step); a step that also names ``wait`` then waits for it (``wait``),
    so that what the step started has drawn before the step ends. It then awaits the product's
    content readiness and lets the page paint."""
    answer = _take_step(target, step)
    if "wait" in step and set(step) != {"wait"}:
        wait(target, step["wait"])
    if target.evaluate("() => globalThis.obsArtifact?.whenChapterReady()") is False:
        raise ValueError(f"{OWNER}: the chapter could not finish loading; no probes were taken")
    target.evaluate(SETTLED)
    return answer


def _take_step(target, step: dict):
    """Take a state's step in the page: open the page (it waits for the artifact's ready mark), open
    a chapter by its address, open a reader bar (``bar``, ``side``), lay the print book out as the
    PDF path prints it (``print: book``), set inline styles on an
    element (``style``, ``set``), choose a select's value (``select``, ``value``), drag an element
    (``drag``, ``nth``, ``by``), press a key (``press``: a selector or null for the focused element,
    ``nth``, ``key``), double-click one (``dblclick``, ``nth``), set properties on every element a
    selector finds (``assign``, ``set``), click or tap an element (``click`` or ``tap``: its ``nth``
    match, or the first that holds ``text``, and ``until``, a page function the click's work ends in),
    scroll an element into view or its content (``scroll``, with ``nth``, ``into`` or ``to``, and
    ``hit``), resize the open page's viewport (``viewport``), scroll one into the middle of its
    scroller (``reveal``), call and await a page global by its dotted name (``call``, ``args``, where
    ``{element: selector}`` is that element), run a page function with its argument and await it
    (``run``, ``arg``; a path from the checkout's root names a script file's page function, which runs
    as Playwright runs one on the root element), give the page a media type (``media``: print or
    screen), wait (``wait``: a selector, until it finds an element, or a page function, until it holds)
    or click by pointer where an element is shown (``point``, ``line``). Pressing a key on the real
    keyboard (``press`` with ``keyboard: true``) focuses the element first. A ``wait``, ``run`` or
    ``point`` step answers its value on the fake browser, which the test that takes the step reads."""
    if step.get("open") == "page":
        target.wait_for_function(READY)
    elif step.get("reload"):
        # Load the artifact again, as a reader reopens it: a state of one page and width takes its
        # tests' fresh starts as steps. The page keeps its storage, as a reload does.
        if hasattr(target, "reload"):
            target.reload()
        else:  # A viewer frame: its document reloads within the wrapper page.
            with contextlib.suppress(Exception):
                target.evaluate("() => location.reload()")
        target.wait_for_function(READY)
    elif step.get("open") == "chapter":
        target.evaluate(f"() => {{ location.hash = {json.dumps('#' + step['id'])}; }}")
        target.wait_for_function(
            f"() => document.querySelector('[data-active-chapter]')?.dataset.chapter === {json.dumps(step['id'])}")
    elif step.get("print") == "book":
        # Lay the print book out as the PDF path does before it prints (src/obs_html/pdf.py, _print).
        target.evaluate("() => { window.print = () => {}; globalThis.obsPages?.exportPDF(); }")
        if hasattr(target, "emulate_media"):
            target.emulate_media(media="print")
        target.wait_for_function("() => document.querySelector('.print-book .paper-sheet') !== null")
    elif "bar" in step:
        # Open a reader bar, as a reader opens the comments bar to review.
        target.evaluate("([bar, side]) => side == null ? obsArtifact.openBar(bar) : obsArtifact.openBar(bar, side)",
                        [step["bar"], step.get("side")])
    elif "style" in step:
        # Set inline styles on the element the selector finds, as a test narrows a reader's column.
        target.evaluate("([selector, styles]) => Object.assign(document.querySelector(selector).style, styles)",
                        [step["style"], step["set"]])
    elif "click" in step or "tap" in step:
        # Click or tap the element the selector finds (its ``nth`` match, the first where none is
        # given, or the first that holds ``text``), as a reader follows a link or presses a menu's
        # button, and wait until the page function ``until`` holds, where given.
        action = "click" if "click" in step else "tap"
        found = target.locator(step[action])
        found = found.filter(has_text=step["text"]).first if "text" in step else found.nth(step.get("nth", 0))
        getattr(found, action)()
        if step.get("until"):
            target.wait_for_function(step["until"])
    elif "scroll" in step:
        # Scroll the nth element the selector finds (``nth``, the first where not given) into view
        # (``into``: start, center or end), or scroll its own content to ``to`` ([left, top], which
        # the browser clamps to its scroll range). With ``hit: true`` the recording holds, after the
        # step, that element's box and what lies at its centre (the hit expectation).
        if "to" in step:
            target.evaluate("([selector, nth, [left, top]]) => document.querySelectorAll(selector)[nth].scrollTo(left, top)",
                            [step["scroll"], step.get("nth", 0), step["to"]])
        else:
            target.evaluate("([selector, nth, block]) => document.querySelectorAll(selector)[nth].scrollIntoView({block})",
                            [step["scroll"], step.get("nth", 0), step.get("into", "start")])
    elif "drag" in step:
        # Drag the nth element the selector finds by ``by`` pixels from its centre in three moves, as a
        # reader drags a divider: Chromium's mouse, whose pointer the element can capture, or in the
        # fake the same pointer events dispatched at the element (its hit test answers each step's
        # boxes after the step, not before it).
        if type(target).__name__ == "FakePage":
            target.evaluate(DRAG, [step["drag"], step.get("nth", 0), step["by"]])
        else:
            box = target.locator(step["drag"]).nth(step.get("nth", 0)).bounding_box()
            x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            target.mouse.move(x, y)
            target.mouse.down()
            target.mouse.move(x + step["by"][0], y + step["by"][1], steps=3)
            target.mouse.up()
    elif "press" in step and step.get("keyboard"):
        # Focus the element the selector finds (the focused one with null) and press the key on the
        # real keyboard, as a reader presses Enter on a link: its default action follows.
        if step["press"] is not None:
            target.locator(step["press"]).nth(step.get("nth", 0)).focus()
        (target.page.keyboard if hasattr(target, "frame_element") else target.keyboard).press(step["key"])
    elif "press" in step:
        # Press a key on the nth element the selector finds, as a reader does with it focused; with no
        # selector (null), on the focused element, as a reader presses Escape to close a menu.
        target.evaluate("""([selector, nth, key]) => (selector === null
                ? document.activeElement || document.body : document.querySelectorAll(selector)[nth])
            .dispatchEvent(new KeyboardEvent('keydown', {key, bubbles: true, cancelable: true}))""",
                        [step["press"], step.get("nth", 0), step["key"]])
    elif "dblclick" in step:
        # Double-click the nth element the selector finds.
        target.evaluate("""([selector, nth]) => document.querySelectorAll(selector)[nth]
            .dispatchEvent(new MouseEvent('dblclick', {bubbles: true, cancelable: true}))""",
                        [step["dblclick"], step.get("nth", 0)])
    elif "select" in step:
        # Choose a value in the select the selector finds, as a reader does: its change event follows.
        target.evaluate("""([selector, value]) => {
            const select = document.querySelector(selector);
            select.value = value;
            select.dispatchEvent(new Event('change'));
        }""", [step["select"], step["value"]])
    elif "assign" in step:
        # Set properties on every element the selector finds, as a test opens every details element.
        target.evaluate("""([selector, values]) => document.querySelectorAll(selector)
            .forEach((element) => Object.assign(element, values))""", [step["assign"], step["set"]])
    elif "reveal" in step:
        # Scroll the element the selector finds into the middle of its scroller.
        target.evaluate("(selector) => document.querySelector(selector).scrollIntoView({block: 'center'})", step["reveal"])
    elif "call" in step:
        # Call a page global by its dotted name and await it; an argument {element: selector} is that element.
        target.evaluate("""async ([name, args]) => {
            const path = name.split('.'), owner = path.slice(0, -1).reduce((object, key) => object[key], globalThis);
            const values = args.map((value) => value && typeof value === 'object' && Object.keys(value).length === 1
                && typeof value.element === 'string' ? document.querySelector(value.element) : value);
            await owner[path.at(-1)](...values);
        }""", [step["call"], step.get("args", [])])
    elif "probe" in step:
        # Run the probe's page function (``script``: ``<module>.py::<NAME>``, a module constant of the
        # test that asserts on it, or a script file) with its ``arg``: in Chromium its answer is
        # recorded (take_step); a test reads it with ``probed``, opening no page. A Python function there is
        # called with the page and ``arg``: it takes the real mouse and keyboard, which no page function has.
        script = probe_script(step)
        return script(target, step.get("arg")) if callable(script) else target.evaluate(script, step.get("arg"))
    elif "run" in step:
        # Run a page function with its ``arg`` and await it, as a test swipes with touch events; a script
        # file's runs on the root element with ``arg``, as Playwright runs one on an element.
        source = step["run"]
        if source.endswith(".js") and (ROOT / source).is_file():
            source = f"(arg) => ({(ROOT / source).read_text(encoding='utf-8').strip()})(document.documentElement, arg)"
        return target.evaluate(source, step.get("arg"))
    elif "viewport" in step:
        # Resize the open page's viewport, as a reader resizes the window: the page is not reloaded.
        width, height = step["viewport"]
        (target.resize if hasattr(target, "resize") else target.set_viewport_size)({"width": width, "height": height})
    elif "media" in step:
        # Give the page a media type, print or screen, as a test prints with its own steps.
        target.emulate_media(media=step["media"])
    elif set(step) == {"wait"}:
        # Wait until the selector finds an element or the page function holds, as a test waits for a
        # figure the page draws after the step before it ended, or for the page's own work.
        return wait(target, step["wait"])
    elif "point" in step:
        # Click by pointer where the element the selector finds is shown, at the centre of its box (or,
        # with ``line: first``, of its first line box), as a reader points: the real mouse at that
        # point of the page, in a frame offset by the frame's place. Answers the point and what covers
        # it there ({x, y, covered}: "" where nothing does).
        spot = target.evaluate(POINT, [step["point"], step.get("line") == "first"])
        if type(target).__name__ == "FakePage":
            target.mouse.click(spot["x"], spot["y"])
        else:
            frame = target.frame_element().bounding_box() if hasattr(target, "frame_element") else {"x": 0, "y": 0}
            mouse = target.page.mouse if hasattr(target, "frame_element") else target.mouse
            mouse.click(frame["x"] + spot["x"], frame["y"] + spot["y"])
        return spot
    elif "fill" in step:
        # Type a value into the field the selector finds, as a reader fills it.
        target.locator(step["fill"]).first.fill(step["value"])
    else:
        raise ValueError(f"{OWNER}: the step {step!r} is none the door takes (open: page, open: chapter with an id, "
                         "bar: a reader bar with its side, print: book, style: a selector with set: its inline styles, "
                         "select: a select's selector with its value, drag/press/dblclick: a selector with nth (and "
                         "by or key), assign: a selector with set: the properties of every element it finds, click "
                         "or tap with nth, text and until, scroll with nth, into or to, reveal, call with args, run "
                         "with arg, media, wait, point or fill); "
                         f"see {EXPECTATIONS.relative_to(ROOT).as_posix()}")


def probe_script(step: dict):
    """The page function of a ``probe`` step: a module constant (``test/<module>.py::<NAME>``) or a
    script file's page function, run on the root element as ``run`` runs one; or the module's Python
    function of that name."""
    source = step["script"]
    if "::" in source:
        module, constant = source.split("::")
        source = getattr(importlib.import_module(Path(module).stem), constant)
    elif source.endswith(".js") and (ROOT / source).is_file():
        source = f"(arg) => ({(ROOT / source).read_text(encoding='utf-8').strip()})(document.documentElement, arg)"
    return source


def probe_digest(name: str) -> str:
    """The digest of the state's probe scripts, "" where it has none: a recording holds it, so a
    changed probe makes its recording stale as a changed artifact does."""
    scripts = [Path(inspect.getsourcefile(script)).read_text(encoding="utf-8") if callable(script) else script
               for script in map(probe_script, (step for step in states()[name]["steps"] if "probe" in step))]
    return "sha256:" + hashlib.sha256("\n".join(scripts).encode("utf-8")).hexdigest() if scripts else ""


# What takes a recording: the door with its keys and page functions, the recorder, the fake that lists what the page
# asks, and the viewer frame's page.
RECORDER = [BROWSER / "door.py", DOOR_KEY, BROWSER / "record.py", BROWSER / "fake-browser.cjs", BROWSER / "fake_page.py",
            ROOT / "test" / "preview.py"]


@functools.cache
def recorder_digest() -> str:
    """The digest of what takes a recording (RECORDER, the expectations with their probes, and what test/conftest.py
    gives the recorder: the phone, the hidden scrollbars and the browser), which each recording holds: a changed
    recorder makes every recording stale."""
    import conftest

    found = hashlib.sha256(json.dumps([expectations(), conftest.PHONE_CONTEXT, conftest.PINNED_BROWSERS]).encode("utf-8"))
    for function in (conftest.hide_scrollbars, conftest._full_chromium, conftest.full_chromium, conftest.pinned_browser,
                     conftest.pinned_revision):
        found.update(inspect.getsource(function).encode("utf-8"))
    for path in RECORDER:
        found.update(path.read_text(encoding="utf-8").encode("utf-8"))
    return "sha256:" + found.hexdigest()


def steps_digest(name: str) -> str:
    """The digest of the state's steps, which its recording holds: changed steps make it stale."""
    return "sha256:" + hashlib.sha256(json.dumps(states()[name]["steps"]).encode("utf-8")).hexdigest()


# What a recording holds in place of a probe's answer where the probe broke.
FAILED = "the probe failed"


def probed(name: str) -> dict:
    """The recorded answers of the state's ``probe`` steps, by probe name: what Chromium answered,
    which a test asserts on without opening a page (browser-door.md, Probes)."""
    recording = load_recording(name)
    assert recording is not None, f"{OWNER}: the state {name} has no recording; run `{REMEDY} {name}`"
    steps = states()[name]["steps"]
    found = {answer_step: answer for answer_step, answer in ((each["step"], each) for each in recording["answers"])}
    answers = {step["probe"]: found[index].get("probe") for index, step in enumerate(steps) if "probe" in step}
    broken = [f"{probe}:\n{answer[FAILED]}" for probe, answer in answers.items() if isinstance(answer, dict) and FAILED in answer]
    assert not broken, f"{OWNER}: probes of the state {name} broke in Chromium. " + "\n".join(broken)
    return answers


def page_errors(name: str) -> list[str]:
    """The errors Chromium's page raised over the probe-only state, as its recording holds them."""
    return (load_recording(name) or {}).get("pageErrors", [])


def replayed(name: str) -> bool:
    """Whether a test opens the state on the fake (``replay``, true where not given): a state whose
    tests read only its probes records no answers for the fake."""
    return states()[name].get("replay", True)


def page_function(function: str) -> str:
    """A page function of ``door`` as a page function of its argument ``asked``, with door-key.js
    loaded beside it: ``door.asked``, ``door.key(element)`` and ``door.element(key)``."""
    return (f"async (asked) => {{\n{DOOR_KEY.read_text(encoding='utf-8')}\n"
            "const door = {asked, key: doorKey, element: (key) => doorElement(key, document)};\n"
            f"const probe = ({function.strip()});\nreturn await probe(door);\n}}")


def probe_function(expectation: dict) -> str:
    """The page function that asks the expectation's probe."""
    return page_function(expectation["probe"])


@functools.lru_cache(maxsize=None)
def probes_function(names: tuple[str, ...]) -> str:
    """The page function that asks the probes of the named expectations in this order: each answer by its name."""
    probes = {each["name"]: each["probe"].strip() for each in expectations()}
    listed = ",\n".join(f"[{json.dumps(name)}, ({probes[name]})]" for name in names)
    return page_function("async (door) => {\nconst answers = {};\n"
                         f"for (const [name, ask] of [{listed}]) answers[name] = (await ask(door)) ?? null;\nreturn answers;\n}}")


# Within a step (after the opened page): each box getBoundingClientRect answered, by key in the order
# the page asked, each client and scroll size an element answered (``<key>|<name>``, in order), and the
# scrollers each scrollIntoView moved, which the fake answers in that order.
WITHIN_INSTALL = """(door) => {
    const round = (value) => Math.round(value * 100) / 100;
    // With hits, every box is kept unrounded too, as the rects are.
    const exact = door.asked === "hits";
    // With hits, each answer is kept with its scroll epoch, the key of the element the page last
    // scrolled into view in the step ("" before any): [epoch, answer].
    const at = (value) => exact ? [within.epoch, value] : value;
    const within = globalThis.__doorWithin = {boxes: {}, rects: {}, hits: {}, scroll: {}, visible: {}, sizes: {}, revealed: {},
        box: Element.prototype.getBoundingClientRect, lines: Element.prototype.getClientRects,
        hit: document.elementFromPoint, reveal: Element.prototype.scrollIntoView, shown: Element.prototype.checkVisibility,
        top: Object.getOwnPropertyDescriptor(Element.prototype, "scrollTop"),
        left: Object.getOwnPropertyDescriptor(Element.prototype, "scrollLeft"), epoch: ""};
    within.getters = {};
    if (!exact) for (const name of ["clientWidth", "clientHeight", "scrollWidth", "scrollHeight"]) {
        const getter = within.getters[name] = Object.getOwnPropertyDescriptor(Element.prototype, name);
        Object.defineProperty(Element.prototype, name, {configurable: true, get() {
            const value = getter.get.call(this);
            (within.sizes[`${door.key(this)}|${name}`] ||= []).push(round(value));
            return value;
        }});
    }
    Element.prototype.getBoundingClientRect = function () {
        const box = within.box.call(this);
        (within.boxes[door.key(this)] ||= []).push(at([box.x, box.y, box.width, box.height].map(exact ? Number : round)));
        return box;
    };
    Element.prototype.getClientRects = function () {
        const rects = within.lines.call(this);
        // Unrounded, so that a point the page computes from them is the point Chromium hit-tested.
        (within.rects[door.key(this)] ||= []).push(at([...rects].map((box) => [box.x, box.y, box.width, box.height])));
        return rects;
    };
    Element.prototype.checkVisibility = function (...options) {
        const shown = within.shown.apply(this, options);
        (within.visible[door.key(this)] ||= []).push(at(shown));
        return shown;
    };
    document.elementFromPoint = function (...point) {
        const found = within.hit.apply(document, point);
        (within.hits[point.map(round).join(",")] ||= []).push(at(found ? door.key(found) : null));
        return found;
    };
    for (const side of ["top", "left"]) {
        Object.defineProperty(Element.prototype, side === "top" ? "scrollTop" : "scrollLeft", {configurable: true,
            get() {
                const value = within[side].get.call(this);
                (within.scroll[`${door.key(this)}|${side}`] ||= []).push(at(value));
                return value;
            },
            set(value) { within[side].set.call(this, value); }});
    }
    // With hits, each client, offset and scroll size the page read, as the paginator measures a sheet.
    within.measures = [];
    if (exact) {
        for (const prototype of [Element.prototype, HTMLElement.prototype]) {
            for (const name of ["clientWidth", "clientHeight", "scrollWidth", "scrollHeight", "offsetWidth", "offsetHeight"]) {
                const own = Object.getOwnPropertyDescriptor(prototype, name);
                if (!own) continue;
                within.measures.push([prototype, name, own]);
                Object.defineProperty(prototype, name, {configurable: true, get() {
                    const value = own.get.call(this);
                    if (!within.quiet) (within.sizes[`${door.key(this)}|${name}`] ||= []).push(at(value));
                    return value;
                }});
            }
        }
    }
    Element.prototype.scrollIntoView = function (...args) {
        within.quiet = true;
        const scrollers = [];
        for (let element = this.parentElement; element; element = element.parentElement) {
            const style = getComputedStyle(element);
            if ((element.scrollHeight > element.clientHeight || element.scrollWidth > element.clientWidth)
                && /auto|scroll|hidden/.test(style.overflowY + style.overflowX)) scrollers.push(element);
        }
        within.revealed[door.key(this)] = scrollers;
        within.quiet = false;
        const revealed = within.reveal.apply(this, args);
        within.epoch = door.key(this);
        return revealed;
    };
}"""
WITHIN_COLLECT = """(door) => {
    const within = globalThis.__doorWithin;
    if (!within) return {};
    Element.prototype.getBoundingClientRect = within.box;
    Element.prototype.getClientRects = within.lines;
    Element.prototype.checkVisibility = within.shown;
    Element.prototype.scrollIntoView = within.reveal;
    document.elementFromPoint = within.hit;
    Object.defineProperty(Element.prototype, "scrollTop", within.top);
    Object.defineProperty(Element.prototype, "scrollLeft", within.left);
    for (const [name, getter] of Object.entries(within.getters)) Object.defineProperty(Element.prototype, name, getter);
    for (const [prototype, name, own] of within.measures) Object.defineProperty(prototype, name, own);
    delete globalThis.__doorWithin;
    const scrolled = Object.fromEntries(Object.entries(within.revealed).map(([key, scrollers]) => [key,
        Object.fromEntries(scrollers.map((element) => [door.key(element), [element.scrollTop, element.scrollLeft]]))]));
    return {boxes: within.boxes, rects: within.rects, hits: within.hits, scroll: within.scroll, visible: within.visible,
            sizes: within.sizes, scrolled};
}"""


def _flatten(value):
    if isinstance(value, (list, tuple)):
        for each in value:
            yield from _flatten(each)
    else:
        yield value


def take_step(target, state: dict, index: int, step: dict, asked: dict) -> dict:
    """Take the state's step ``index`` in Chromium and answer what the recording holds for it: every
    expectation's answer after it, and, within it where the state names ``within: true``, ``box-sequence`` (each box the page asked of a key,
    in order, where one differs from the key's box after the step), ``size-sequence`` (each client or
    scroll size, ``<key>|<name>``, in order, where one differs from the size after the step) and ``scrolled`` (the scroll
    positions each scrollIntoView left its scrollers at)."""
    logged = bool(index and state.get("within"))
    if logged:
        target.evaluate(page_function(WITHIN_INSTALL), state.get("within"))
    try:
        value = run_step(target, step)
    except Exception:
        # A check that breaks fails the tests that read it (``probed``), not the recording of all states.
        if "probe" not in step:
            raise
        value = {FAILED: traceback.format_exc()}
    within = target.evaluate(page_function(WITHIN_COLLECT), {}) if logged else {}
    answer = {"step": index, "asked": asked,
              **(measure(target, state, index, asked) if state.get("replay", True) else {})}
    if "probe" in step:
        answer["probe"] = value
    after = {key: each.get("border") for key, each in (answer.get("box") or {}).items()}
    lines = {key: each.get("rects") for key, each in (answer.get("box") or {}).items()}
    hits = state.get("within") == "hits"

    def moved(key: str, entries: list, known: dict) -> bool:
        """Whether the key's answers within the step are other than its answer after it: with hits,
        each entry is [epoch, answer], unrounded, and an answer within rounding of it is the same."""
        if key not in known:
            return hits
        if not hits:
            return any(entry != known[key] for entry in entries)
        flat = lambda value: list(_flatten(value))
        return any(len(flat(entry[1])) != len(flat(known[key])) or any(
            abs(one - other) > 0.006 for one, other in zip(flat(entry[1]), flat(known[key]))) for entry in entries)

    sequence = {key: boxes for key, boxes in sorted((within.get("boxes") or {}).items()) if moved(key, boxes, after)}
    if sequence:
        answer["box-sequence"] = sequence
    sizes = answer.get("sizes") or {}
    size_sequence = {}
    for read, values in sorted((within.get("sizes") or {}).items() if state.get("within") != "hits" else []):
        key, name = read.rsplit("|", 1)
        if key not in sizes or any(value != sizes[key].get(name) for value in values):
            size_sequence[read] = values
    if size_sequence:
        answer["size-sequence"] = size_sequence
    if within.get("scrolled"):
        answer["scrolled"] = dict(sorted(within["scrolled"].items()))
    # The hit tests, client rects, checkVisibility answers and scroll offsets within the step, in the order the page asked,
    # where the state names ``within: hits``: what a check that scrolls and hit-tests in one page
    # function (test/browser/control-coverage.js) reads.
    if state.get("within") == "hits":
        answer["sequence-epochs"] = True
        kept = lambda found: {key: _settled(each) for key, each in sorted(found.items())}
        if within.get("hits"):
            answer["hit-sequence"] = kept(within["hits"])
        rects = {key: each for key, each in (within.get("rects") or {}).items() if moved(key, each, lines)}
        if rects:
            answer["rects-sequence"] = kept(rects)
        if answer.get("box-sequence"):
            answer["box-sequence"] = kept(answer["box-sequence"])
        for kind, name in (("sizes-sequence", "sizes"), ("visible-sequence", "visible"), ("scroll-sequence", "scroll")):
            if within.get(name):
                answer[kind] = kept(within[name])
    return answer


def _settled(entries: list) -> list:
    """A key's [epoch, answer] entries without those the fake answers alike from the rest: it answers
    a key the next entry of the page's epoch, else the last of an epoch the page has been at, so a
    run of one epoch's entries ends at its last change, and a run that repeats the answer before it
    goes."""
    runs: list[list] = []
    for entry in entries:
        if runs and runs[-1][0][0] == entry[0]:
            runs[-1].append(entry)
        else:
            runs.append([entry])
    kept: list = []
    for run in runs:
        while len(run) > 1 and run[-1][1] == run[-2][1]:
            run.pop()
        if len(run) == 1 and kept and kept[-1][1] == run[0][1]:
            continue
        kept += run
    return kept


def measure(target, state: dict, step: int, asked: dict, kind: str | None = None) -> dict:
    """The answer of every expectation the state asks after ``step`` (of ``kind``, where given), in
    the page as it is now: one call of the page, which runs the probes one after the other."""
    asking = asked_in(state, kind, step)
    return target.evaluate(probes_function(tuple(each["name"] for each in asking)), asked) if asking else {}


def fake_context(fake_page, state: dict) -> None:
    """The state's context as the fake browser takes it: its viewport, colour scheme, motion and media."""
    width, height = state["context"]["viewport"]
    fake_page.set_viewport_size({"width": width, "height": height})
    context = state["context"]
    fake_page.emulate_media(media=context.get("media", "screen"), color_scheme=context.get("scheme", "light"),
                            reduced_motion=context.get("motion", "no-preference"))


def open_state(fake_page, name: str, artifact: Path, recording: dict | None, through: int | None = None,
               after_step=None, url: str | None = None, answers: dict | None = None) -> list:
    """Open the state in the fake page with ``recording`` (None: the door's defaults) and take its
    steps up to ``through`` (every step where None). Each step is reached as it begins, so the page
    answers it from that step's recording; ``after_step(index)`` runs once each step has ended. ``url``,
    where given, is the address the page opens in place of the artifact's file. Returns each step's
    answer (run_step), by index: a ``wait``, ``script`` or ``point`` step's value, which ``answers``,
    where given, also holds by index as each step ends, before ``after_step`` runs."""
    state = states()[name]
    taken = []
    fake_page.replay(recording)
    fake_context(fake_page, state)
    steps = state["steps"] if through is None else state["steps"][:through + 1]
    for index, step in enumerate(steps):
        fake_page.reach(index)
        if index == 0:
            fake_page.goto(url or artifact.as_uri())
        # A probe is Chromium's answer: the fake takes no step for it.
        taken.append(None if "probe" in step else run_step(fake_page, step))
        fake_page.end_step()
        if answers is not None:
            answers[index] = taken[-1]
        if after_step is not None:
            after_step(index)
    return taken


def frame_answers(name: str) -> dict:
    """The recording of the viewer-frame state ``name`` with only what belongs to the frame, not to
    its artifact: its context and, at each step, the frame's refusals, ``document.fonts`` and the
    window's inner size. A page that opens another artifact in the viewer frame replays these, and
    the door's defaults for its own elements, whose keys the recording's artifact does not share."""
    recording = load_recording(name)
    if recording is None or recording["context"]["frame"] != "viewer":
        raise ValueError(f"{OWNER}: {name} is no recorded viewer-frame state; record it with `{REMEDY}`")
    frame = []
    for answer in recording["answers"]:
        kept = {"step": answer["step"], "asked": {}}
        for kind in ("viewer-frame", "fonts"):
            if kind in answer:
                kept[kind] = answer[kind]
        if "window" in (answer.get("sizes") or {}):
            kept["sizes"] = {"window": answer["sizes"]["window"]}
        frame.append(kept)
    return {**recording, "answers": frame}


def open_recorded(fake_page, name: str, artifact: Path, through: int | None = None, url: str | None = None) -> dict:
    """Open the state in the fake page as a logic test does, with its recording, and take its
    steps up to ``through``; ``url``, where given, is the address the page opens in place of the
    artifact's file (a served copy, a variant of the same page). Returns the recording."""
    recording = load_recording(name)
    assert recording is not None, (f"{OWNER}: the state {name} has no recording "
                                   f"{recording_path(name).relative_to(ROOT).as_posix()}. Remedy: run `{REMEDY}`")
    open_state(fake_page, name, artifact, recording, through, url=url)
    return recording


def listed(fake_page, name: str, artifact: Path, recording: dict | None) -> tuple[dict[int, dict[str, list[str]]], bool]:
    """What the page asks at each step of the state in the fake browser, by expectation and key,
    on the answers of ``recording`` (None: the door's defaults); with each step's stylesheet media rules and the state's
    own reads (``reads``: ``<selector>|<property>``, the computed values its hot tests check, such
    as an appearance's painted colours), each as the cascade read of the first element the
    selector finds at that step; and the boxes of every element each of its ``boxes`` selectors finds,
    with their sizes: the geometry its tests read on the fake; for every element each of its ``hits``
    selectors finds, and the element a scroll step with ``hit: true`` scrolls into view, its box and
    the element on top at its centre; and the client rects of every text node inside each element of
    its ``ranges`` selectors, with its elements' boxes, which a Range over the text reports. Also
    whether the fake took every step on the last answers it had."""
    union: dict[int, dict[str, set[str]]] = {}
    reads = states()[name].get("reads") or []
    boxes = states()[name].get("boxes") or []
    hits = states()[name].get("hits") or []
    ranges = states()[name].get("ranges") or []

    def collect(index: int) -> None:
        step = states()[name]["steps"][index]
        if step.get("hit"):
            key = fake_page.evaluate(page_function(HIT), [step["scroll"], step.get("nth", 0)])
            if key:
                for kind in ("box", "hit"):
                    union.setdefault(index, {}).setdefault(kind, set()).add(key)
        if ranges:
            keys = fake_page.evaluate(page_function(RANGES), ranges)
            union.setdefault(index, {}).setdefault("text-rects", set()).update(key for key in keys if "|text:" in key)
            union[index].setdefault("box", set()).update(key for key in keys if "|text:" not in key)
        if boxes:
            keys = fake_page.evaluate(page_function(BOXES), boxes)
            for kind in ("box", "sizes"):
                union.setdefault(index, {}).setdefault(kind, set()).update(keys)
        if hits:
            # What lies on top at each element's centre: the hit test its tests ask on the fake.
            keys = fake_page.evaluate(page_function(BOXES), hits)
            for kind in ("box", "hit"):
                union.setdefault(index, {}).setdefault(kind, set()).update(keys)
        union.setdefault(index, {}).setdefault("media", set()).update(fake_page.evaluate(MEDIA_RULES))
        images = fake_page.evaluate(page_function(IMAGES), {})
        if images:
            union[index].setdefault("image-size", set()).update(images)
        union[index].setdefault("cascade", set()).update(fake_page.evaluate(page_function(READS), reads))

    fake_page.asked()
    try:
        open_state(fake_page, name, artifact, recording, after_step=collect)
        opened = True
    except Exception:  # A page the door's defaults cannot open: what it asked so far still counts.
        opened = False
    for index, kinds in fake_page.asked().items():
        for kind, keys in kinds.items():
            union.setdefault(index, {}).setdefault(kind, set()).update(keys)
    return ({index: {kind: sorted(keys) for kind, keys in sorted(kinds.items())} for index, kinds in sorted(union.items())},
            opened)


def chromium_version(page) -> str:
    return f"{page.context.browser.version} (Playwright {metadata.version('playwright')})"


# How often the recorder lists a state again on the recording it just took (record_state).
ROUNDS = 5


def record_state(name: str, artifact: Path, fake_page, open_chromium) -> dict:
    """Record the state: the fake lists what the page asks on the door's defaults, then
    ``open_chromium()`` opens it in the one Chromium and answers (page, target), the page and the page
    or frame the artifact runs in; after each step every expectation's probe runs there. Chromium's
    answers can send the runtime down other branches, so the fake lists the state again on the
    recording just taken, and Chromium records it again where the page then asked more, until it asks
    no more, up to ROUNDS times. Where a recording from before has the same steps, Chromium starts with
    the keys it asked, which are nearly all, and opens most states once; no answer of it is kept. Returns the recording; ``write_recording`` writes it."""
    if not replayed(name):  # No test replays it: it records its probes alone.
        return _record_once(name, artifact, open_chromium, {})
    recording, asked, wanted = None, {}, set()
    unasked = set(states()[name].get("unasked") or [])
    guide = load_recording(name)
    if guide and guide["stepsDigest"] == steps_digest(name) and guide.get("recorderDigest") == recorder_digest():
        asked = {answer["step"]: answer["asked"] for answer in guide["answers"]}
        recording = _record_once(name, artifact, open_chromium, asked)
    for _ in range(ROUNDS):
        more, opened = listed(fake_page, name, artifact, recording)
        more = {index: {kind: keys for kind, keys in kinds.items() if kind not in unasked} for index, kinds in more.items()}
        wanted |= {(index, kind, key) for index, kinds in more.items() for kind, keys in kinds.items() for key in keys}
        before, asked = asked, {
            index: {kind: sorted({*asked.get(index, {}).get(kind, ()), *more.get(index, {}).get(kind, ())})
                    for kind in sorted(asked.get(index, {}).keys() | more.get(index, {}).keys())}
            for index in sorted(asked.keys() | more.keys())}
        if recording is not None and opened and asked == before:
            break
        recording = _record_once(name, artifact, open_chromium, asked)
    assert opened, (f"{OWNER}: the fake browser could not take every step of the state {name} on its "
                    f"recording after {ROUNDS} rounds; open it with door.open_state to see where it stops")
    return without_leftovers(recording, wanted)


def without_leftovers(recording: dict, wanted: set[tuple[int, str, str]]) -> dict:
    """The recording without the keys that only the recording from before asked and that Chromium has no answer
    for: they name elements an older page had, and the fake may still find one where Chromium has none."""
    for answer in recording["answers"]:
        for kind, keys in answer["asked"].items():
            held = answer.get(kind)
            if not isinstance(held, dict):
                continue
            left = {key for key in keys if held.get(key) is None and (answer["step"], kind, key) not in wanted}
            answer["asked"][kind] = [key for key in keys if key not in left]
            answer[kind] = {key: each for key, each in held.items() if key not in left}
    return recording


SHARED_SHEETS = """() => {
    const sheets = [...document.querySelectorAll(".print-book .paper-sheet")]
        .map((sheet) => [...sheet.querySelectorAll("[data-shared-chapter]")].map(({dataset}) => dataset.sharedChapter));
    (globalThis.obsArtifact?.exportChapters() ?? []).forEach(({slug}) => sheets.push(globalThis.obsPages?.sharing(slug) ?? []));
    return [...new Map(sheets.filter((names) => names.length).map((names) => [names.join(" "), names])).values()];
}"""


def shared_sheets(target) -> list[list[str]]:
    """The chapters each shared sheet of the paged view or the print book holds now (spec/artifact-ui.md,
    Short chapters share a page). The reader tries them on a measuring sheet it removes within the step,
    so the recording names them (``sharedSheets``) and the fake lets the same chapters share."""
    return target.evaluate(SHARED_SHEETS)


def _record_once(name: str, artifact: Path, open_chromium, asked: dict[int, dict[str, list[str]]]) -> dict:
    """The recording of the state with Chromium's answers for the keys ``asked`` lists by step."""
    state = states()[name]
    page, target = open_chromium()
    answers = []
    shared: list[list[str]] = []
    for index, step in enumerate(state["steps"]):
        answers.append(take_step(target, state, index, step, asked.get(index, {})))
        shared += [names for names in shared_sheets(target) if names not in shared]
    recording = {
        "state": name,
        "artifact": state["artifact"],
        "context": state["context"],
        "steps": state["steps"],
        "stepsDigest": steps_digest(name),
        "recorderDigest": recorder_digest(),
        "artifactDigest": digest(artifact),
        **({"probeDigest": probe_digest(name)} if probe_digest(name) else {}),
        "chromium": chromium_version(page),
        **({"sharedSheets": shared} if shared and replayed(name) else {}),
        "answers": answers,
    }
    if not replayed(name):
        recording["pageErrors"] = list(getattr(page, "door_errors", []))
    return recording


# ---- Conformance

def _differences(name: str, step: int, expectation: str, fake, chromium) -> list[str]:
    where = f"state {name}, step {step}, {expectation}"
    if isinstance(fake, dict) and isinstance(chromium, dict):
        found = []
        for key in sorted(set(fake) | set(chromium)):
            if fake.get(key) != chromium.get(key):
                found.append(f"{where}, key {key}: the fake answers {json.dumps(fake.get(key))}, "
                             f"Chromium answered {json.dumps(chromium.get(key))}")
        return found
    if fake != chromium:
        return [f"{where}: the fake answers {json.dumps(fake)}, Chromium answered {json.dumps(chromium)}"]
    return []


def compare(name: str, recording: dict, computed: dict[int, dict]) -> list[str]:
    """Each computed answer of the fake (``computed``, by step and expectation) that differs from the
    recording's, naming the state, the step, the key and both answers."""
    found = []
    for answer in recording["answers"]:
        fake = computed.get(answer["step"], {})
        for expectation in asked_in(states()[name], "computed", answer["step"]):
            found += _differences(name, answer["step"], expectation["name"], fake.get(expectation["name"]),
                                  answer.get(expectation["name"]))
    return found


def conformance(fake_page, name: str, artifact: Path, recording: dict) -> list[str]:
    """Open the state in the fake with its recording and, after each step, ask every computed
    expectation with the keys the recording lists; each answer that differs from Chromium's."""
    state = states()[name]
    computed: dict[int, dict] = {}

    def ask(index: int) -> None:
        computed[index] = measure(fake_page, state, index, recording["answers"][index]["asked"], "computed")

    open_state(fake_page, name, artifact, recording, after_step=ask)
    return compare(name, recording, computed)


@functools.cache
def pinned_playwright(lock: Path = LOCK) -> str:
    """The Playwright version uv.lock pins: it fixes the Chromium revision the hot tests run."""
    import tomllib

    packages = tomllib.loads(lock.read_text(encoding="utf-8"))["package"]
    return next(package["version"] for package in packages if package["name"] == "playwright")


def stale(name: str, artifact: Path, recording: dict | None, playwright: str | None = None) -> str:
    """Why the state's recording no longer fits its artifact or the hot tests' Chromium, or "" where
    it does. The Chromium is the one the Playwright that uv.lock pins installs (``playwright``)."""
    if recording is None:
        return f"the state {name} has no recording {recording_path(name).relative_to(ROOT).as_posix()}"
    if recording["artifactDigest"] != digest(artifact):
        return (f"the recording of {name} was taken of an artifact with the digest {recording['artifactDigest']}; "
                f"its artifact now builds to {digest(artifact)}")
    if recording.get("recorderDigest") != recorder_digest():
        return (f"the recording of {name} was taken by a recorder of the digest {recording.get('recorderDigest')}; "
                f"the recorder now digests to {recorder_digest()}")
    if recording["stepsDigest"] != steps_digest(name):
        return (f"the recording of {name} was taken with steps of the digest {recording['stepsDigest']}; "
                f"its steps now digest to {steps_digest(name)}")
    if recording.get("probeDigest", "") != probe_digest(name):
        return (f"the recording of {name} was taken with probes of the digest {recording.get('probeDigest') or 'none'}; "
                f"its probes now digest to {probe_digest(name) or 'none'}")
    playwright = playwright or pinned_playwright()
    if not recording["chromium"].endswith(f"(Playwright {playwright})"):
        return (f"the recording of {name} was taken in Chromium {recording['chromium']}; uv.lock now pins "
                f"Playwright {playwright}")
    return ""
