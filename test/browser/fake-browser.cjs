// The fake browser: happy-dom in Node behind the browser door (test/browser/browser-door.md, The
// fake browser). One process per test worker serves the pages of test/conftest.py's `fake_page`
// fixture, whose facade (test/browser/fake_page.py) sends it one JSON request per line on stdin and
// reads one JSON answer per line on stdout:
//
//   {"id": 1, "op": "open", "page": 1, "url": "file:///...", "viewport": [1280, 720], ...}
//   {"id": 1, "ok": true, "value": ..., "events": [...]}   or   {"id": 1, "ok": false, "error": {...}}
//
// What a page does between two requests runs on the page's own clock: its timers, animation frames
// and idle callbacks are tasks of a virtual clock, and a wait (`until`) advances that clock to the
// next task only once the page has nothing else to do. No request waits on wall time, and a wait
// that the page can never satisfy ends as soon as nothing is left to run, or once the clock passes
// the request's timeout.
//
// The page gets the stand-ins the design lists (Option, the Popover API, print, the compression
// streams, structuredClone, crypto and a canvas text measure). A page opened with a state's
// recording (the `replay` request, test/browser/door.py) answers every supplied call for an
// element's key (door-key.js) from the latest step the test has reached (`reach`): boxes, client
// rects, sizes, the observers' entries, text widths, decoded image sizes, `document.fonts` and, in
// the viewer frame, the refusals Chromium gave. A call without a recorded answer gets the door's
// default for layout: an element whose computed display is `none`, or that is not in the document,
// has an empty box; every other element is 384 by 24 pixels at the viewport's origin. Each default
// the page was given is listed, by call and element key, in the `defaults` request's answer, which
// the test's report shows; the `asked` request lists, by step, each key and call the page asked,
// which the recorder measures in Chromium. Network requests to anything but a loopback server are refused, as
// test/network_guard.py refuses them, and each refusal is an event the facade fails the test with.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const readline = require("node:readline");
const util = require("node:util");
const vm = require("node:vm");
const {fileURLToPath} = require("node:url");
const {resolveObjectURL} = require("node:buffer");
const {doorKey: computeKey, doorElement} = require("./door-key.js");

const NAME = "test/browser/fake-browser.cjs";
const NOTE = "test/browser/browser-door.md";
const HAPPY_DOM = path.join(__dirname, "node_modules", "happy-dom");
// An element's key, worked out again only once its document has changed: a hit test asks every
// element's. `changes` counts a document's changes (happy-dom reports each to the node it changed).
const changes = new WeakMap();
const keys = new WeakMap();
function doorKey(element) {
    const at = changes.get(element.ownerDocument) || 0;
    const known = keys.get(element);
    if (known && known.at === at) return known.key;
    const key = computeKey(element);
    keys.set(element, {at, key});
    return key;
}
// The door's default box (browser-door.md, Recording and replay).
const BOX = {width: 384, height: 24};
// The door's default paper: a print book's sheet and its content area are a Letter page at 96 px
// per inch less its margins, so a block of the default box, a figure's caption among them, fits it
// (browser-door.md, The fake browser: printing).
const PAPER_SELECTOR = ".paper-sheet, .paper-content";
const PAPER = {width: 720, height: 912};
// A chapter tried on a measuring sheet with the chapters before it. It has a height only where the
// recording names a sheet that starts with them (`sharedSheets`), so the paged reader joins the
// chapters Chromium joined, and none on the door's defaults.
const TRIED_CHAPTER_SELECTOR = ".measuring-pages .shared-chapter";
// A chapter alone on a measuring sheet has no height here, so the reader has to try it (pages.js, sheetSharing).
const MEASURED_SELECTOR = ".measuring-pages .paper-content > :not(.shared-chapter)";
// One frame of the page's clock, and the time that passes between two requests: one frame.
const FRAME_MS = 16;
// The canvas stand-in's text width: every character 7 pixels wide.
const CHARACTER_WIDTH = 7;
// How many tasks the page may run at one instant of its clock before a wait gives up on it: a
// timer loop of zero delays never lets the clock move.
const TASKS_PER_INSTANT = 10000;
// A page a test bounds (`bound`) runs each task of its clock through this script in its context, so the
// bound interrupts a task that locks the main thread, as a browser's hang monitor does: the page is
// then locked, and every later wait on it ends unanswered (browser-door.md, The fake browser). The
// bound starts a thread for each task, 100 times the cost of a short one, so other pages take none:
// where one locks, fake_page.py ends the host (REQUEST_BOUND).
const TASK = Symbol.for("fake-browser.task");
const BOUNDED_TASK = new vm.Script("globalThis[Symbol.for('fake-browser.task')]()");
// How many turns of Node's event loop a settling page may wait for work it awaits outside happy-dom
// (a stream, a digest, a local server's answer) before it counts as idle: a stream nobody ends
// would otherwise hold every wait.
const BUSY_TURNS = 100000;

class FakeError extends Error {
    constructor(kind, message) {
        super(message);
        this.kind = kind;
    }
}

// happy-dom gives each node 11 to 16 maps, a text node's among them, and nearly all stay empty: half of
// what a page allocates. In the modules that make them, a map is made once it holds something.
class LazyMap {
    get size() { return this.map ? this.map.size : 0; }
    get(key) { return this.map?.get(key); }
    has(key) { return this.map ? this.map.has(key) : false; }
    set(key, value) { (this.map ??= new Map()).set(key, value); return this; }
    delete(key) { return this.map ? this.map.delete(key) : false; }
    clear() { this.map = undefined; }
    keys() { return (this.map ?? EMPTY_MAP).keys(); }
    values() { return (this.map ?? EMPTY_MAP).values(); }
    entries() { return (this.map ?? EMPTY_MAP).entries(); }
    [Symbol.iterator]() { return this.entries(); }
    forEach(visit, self) { this.map?.forEach((value, key) => visit.call(self, value, key, this)); }
}
const EMPTY_MAP = new Map();
const LAZY_MAPS = /\/happy-dom\/lib\/(?:nodes\/node\/Node|nodes\/element\/(?:Element|NamedNodeMap)|event\/EventTarget)\.js$/;
globalThis[Symbol.for("fake-browser.map")] = LazyMap;
// Node.js 22.15 or newer has the hook; an older one runs the same tests with happy-dom's own maps.
require("node:module").registerHooks?.({load(url, context, next) {
    const loaded = next(url, context);
    if (!LAZY_MAPS.test(url) || !loaded.source) return loaded;
    return {...loaded, source: String(loaded.source).replaceAll("new Map()", 'new globalThis[Symbol.for("fake-browser.map")]()')};
}});

let happyDom;
let PropertySymbol;
try {
    happyDom = require(HAPPY_DOM);
    PropertySymbol = require(path.join(HAPPY_DOM, "lib", "PropertySymbol.js"));
} catch (error) {
    const message = `${NAME}: happy-dom could not be loaded from ${HAPPY_DOM}: ${error.message}. Remedy: npm --prefix test/browser ci.`;
    if (require.main !== module) throw new FakeError("setup", message);
    process.stdout.write(JSON.stringify({id: 0, ok: false, error: {kind: "setup", message}}) + "\n");
    process.exit(1);
}

// An SVG <style> or <script> (happy-dom 21 compares its end tag with the element's tag name in upper
// case, but an SVG element keeps its name as written, so the rest of the markup was read as its text
// and lost): its end tag closes it whatever its case, as an HTML one's does.
const HTMLParser = require(path.join(HAPPY_DOM, "lib", "html-parser", "HTMLParser.js")).default;
const parseRawText = HTMLParser.prototype.parseRawTextElementContent;
HTMLParser.prototype.parseRawTextElementContent = function (tagName, text) {
    const element = this.currentNode;
    const own = element?.[PropertySymbol.tagName];
    if (typeof own !== "string" || own === own.toUpperCase() || own.toUpperCase() !== String(tagName).toUpperCase()) {
        return parseRawText.call(this, tagName, text);
    }
    element[PropertySymbol.tagName] = own.toUpperCase();
    try {
        return parseRawText.call(this, tagName, text);
    } finally {
        element[PropertySymbol.tagName] = own;
    }
};

// A classic script's top-level `this` is its window, as in Chromium (happy-dom 21 runs it as a
// function called with no `this`, so a UMD bundle, which sets its global on `this`, set none). And a
// script happy-dom's compiler cannot parse while it rewrites its dynamic imports (math.js, whose
// strings and regular expressions mislead its tokenizer) runs as written, as Chromium runs it; only
// a dynamic import of such a script would then fail.
const JavaScriptCompiler = require(path.join(HAPPY_DOM, "lib", "javascript", "JavaScriptCompiler.js")).default;
const compileScript = JavaScriptCompiler.prototype.compile;
JavaScriptCompiler.prototype.compile = function (sourceURL, code) {
    const window = this.window;
    const dispatch = window[PropertySymbol.dispatchError];
    let unparsed = false;
    window[PropertySymbol.dispatchError] = function (error) {
        if (String(error?.message).startsWith("Failed to parse JavaScript")) unparsed = true;
        else return dispatch.call(this, error);
    };
    let compiled;
    try {
        compiled = compileScript.call(this, sourceURL, code);
    } finally {
        window[PropertySymbol.dispatchError] = dispatch;
    }
    if (unparsed) {
        try {
            compiled = {execute: window[PropertySymbol.evaluateScript](
                `(function anonymous($happy_dom) {try {${code}\n} catch (error) { $happy_dom.dispatchError(error); }})`,
                {filename: sourceURL})};
        } catch (error) {
            error.message = `Failed to parse JavaScript in '${sourceURL}': ${error.message}`;
            dispatch.call(window, error);
            return {execute: () => {}};
        }
    }
    const execute = compiled.execute;
    // The window as its scripts see it: the global of the window's context.
    const global = window[PropertySymbol.evaluateScript]("globalThis", {filename: sourceURL});
    return {...compiled, execute: (...args) => execute.apply(global, args)};
};

// The Popover API stand-in (happy-dom 21 has none): which popovers are open, and `:popover-open`
// in every selector match, the stylesheets' and the page's alike.
const openPopovers = new WeakSet();
const SelectorItem = require(path.join(HAPPY_DOM, "lib", "query-selector", "SelectorItem.js")).default;
const matchPseudoItem = SelectorItem.prototype.matchPseudoItem;
SelectorItem.prototype.matchClass = function (element) {
    const names = this.classNames && classesOf(element);
    return names && this.classNames.every((name) => names.has(name)) ? {priorityWeight: 10 * this.classNames.length} : null;
};
const NodeClass = require(path.join(HAPPY_DOM, "lib", "nodes", "node", "Node.js")).default;
const clearNodeCache = NodeClass.prototype[PropertySymbol.clearCache];
function changed(node) {
    const document = node[PropertySymbol.ownerDocument] || node;
    changes.set(document, (changes.get(document) || 0) + 1);
}
NodeClass.prototype[PropertySymbol.clearCache] = function () {
    changed(this);
    return clearNodeCache.call(this);
};
SelectorItem.prototype.matchPseudoItem = function (scope, element, parentChildren, pseudo, ignoreErrors) {
    if (pseudo.name === "popover-open") return openPopovers.has(element) ? {priorityWeight: 10} : null;
    return matchPseudoItem.call(this, scope, element, parentChildren, pseudo, ignoreErrors);
};

// A click on a link with a `download` attribute that no listener prevented downloads the file its
// blob: or data: URL holds, as Chromium does, instead of navigating; the facade's expect_download
// hands it over. happy-dom would open the link's URL instead. Its element classes are shared by
// every window, so the link is patched once, and the page is the one of the link's window. happy-dom
// calls a target's dispatchEvent once per phase; as its own link does, the download follows the
// dispatch's end (phase none) or its bubbling through the link.
const windowPages = new WeakMap();
const HTMLAnchorElement = require(path.join(HAPPY_DOM, "lib", "nodes", "html-anchor-element", "HTMLAnchorElement.js")).default;
const dispatchAnchor = HTMLAnchorElement.prototype.dispatchEvent;
const dispatchElement = Object.getPrototypeOf(HTMLAnchorElement.prototype).dispatchEvent;
// A click on a link that opens a new page (target _blank) opens it as Chromium's popup, which the
// facade's expect_popup hands over as a page of its own; the link's page stays where it is.
HTMLAnchorElement.prototype.dispatchEvent = function (event) {
    const window = this[PropertySymbol.window];
    const page = windowPages.get(window);
    const download = this.hasAttribute("download");
    const popup = !download && this.hasAttribute("href") && String(this.getAttribute("target")).toLowerCase() === "_blank";
    if (!page || event.type !== "click" || !(download || popup)) return dispatchAnchor.call(this, event);
    const result = dispatchElement.call(this, event);
    const phase = event.eventPhase;
    if (!event.defaultPrevented && event instanceof window.MouseEvent && (phase === 0 || phase === 3)) {
        if (download) page.download(this.getAttribute("href") || "", this.getAttribute("download"));
        else page.popups.push(this.href);
    }
    return result;
};

// light-dark() in the cascade (happy-dom 21 drops a colour it cannot parse): the first colour where
// the page's used colour scheme is light, the second where it is dark. The scheme is the root
// element's computed color-scheme where it names one, else the device's preference; print is light.
const declarationUtilities = path.join(HAPPY_DOM, "lib", "css", "declaration", "property-manager", "utilities");
const CSSValueFormatter = require(path.join(declarationUtilities, "CSSValueFormatter.js")).default;
const CSSStringUtility = require(path.join(declarationUtilities, "CSSStringUtility.js")).default;
const getColor = CSSValueFormatter.getColor;
let usedScheme = () => "light";
CSSValueFormatter.getColor = function (value) {
    const match = /^light-dark\((.*)\)$/is.exec(String(value).trim());
    if (!match) return getColor.call(this, value);
    const parts = CSSStringUtility.splitByComma(match[1]);
    if (parts.length !== 2) return null;
    return CSSValueFormatter.getColor((usedScheme() === "dark" ? parts[1] : parts[0]).trim());
};

// CSS math in a length (happy-dom 21 keeps a calc() as written and drops min(), max() and clamp()):
// kept as written, as a calc() is, so the computed value below resolves it.
const getCalc = CSSValueFormatter.getCalc;
CSSValueFormatter.getCalc = function (value) {
    return /^(?:min|max|clamp)\(.+\)$/is.test(String(value).trim()) ? String(value).trim() : getCalc.call(this, value);
};

// The page whose viewport a vw or vh length is a share of (use).
let viewportOf = () => [1280, 720];
// The root font size a rem is, as every page's stylesheets leave it.
const ROOT_FONT_SIZE = 16;

// The pixels of a calc(), min(), max() or clamp() of lengths in px, rem, vw and vh and plain numbers,
// as Chromium computes it; null where it holds anything else (an em or a percentage, whose base the
// fake does not know).
function cssMath(text, units = {}) {
    const tokens = String(text).match(/-?(?:\d+\.?\d*|\.\d+)(?:px|rem|vw|vh|cqw|cqh|cqi|cqb|cqmin|cqmax|em)?|[a-z]+\(|[-+*/(),]/gi);
    if (!tokens || tokens.join("").replace(/\s/g, "") !== String(text).replace(/\s/g, "")) return null;
    let at = 0;
    const [width, height] = viewportOf();
    const unit = {px: 1, rem: ROOT_FONT_SIZE, vw: width / 100, vh: height / 100, ...units};
    const value = () => {
        const token = tokens[at++];
        if (token === undefined) throw new Error("end");
        const call = /^(calc|min|max|clamp)\($/i.exec(token);
        if (call || token === "(") {
            const args = [sum()];
            while (tokens[at] === ",") {
                at += 1;
                args.push(sum());
            }
            if (tokens[at++] !== ")") throw new Error(")");
            const name = call ? call[1].toLowerCase() : "calc";
            if (name === "min") return Math.min(...args);
            if (name === "max") return Math.max(...args);
            if (name === "clamp") {
                if (args.length !== 3) throw new Error("clamp");
                return Math.max(args[0], Math.min(args[1], args[2]));
            }
            if (args.length !== 1) throw new Error("calc");
            return args[0];
        }
        const number = /^(-?(?:\d+\.?\d*|\.\d+))(px|rem|vw|vh|cqw|cqh|cqi|cqb|cqmin|cqmax|em)?$/i.exec(token);
        if (!number) throw new Error(token);
        const scale = number[2] ? unit[number[2].toLowerCase()] : 1;
        if (scale === undefined) throw new Error(token);
        return parseFloat(number[1]) * scale;
    };
    const product = () => {
        let result = value();
        while (tokens[at] === "*" || tokens[at] === "/") {
            const operator = tokens[at++];
            const right = value();
            result = operator === "*" ? result * right : result / right;
        }
        return result;
    };
    const sum = () => {
        let result = product();
        while (tokens[at] === "+" || tokens[at] === "-") {
            const operator = tokens[at++];
            const right = product();
            result = operator === "+" ? result + right : result - right;
        }
        return result;
    };
    try {
        const result = value();
        return at === tokens.length && Number.isFinite(result) ? result : null;
    } catch {
        return null;
    }
}

// A computed value as Chromium computes it, where happy-dom 21 keeps it as written: a whole
// light-dark() pair (resolved only in the properties it parses as colours, so `stroke` and `fill`
// kept it) is the colour of the page's used scheme, and CSS math of lengths (cssMath) is its length.
// A custom property keeps what it was given, in both engines.
// Absolute lengths in CSS pixels (CSS Values 4), which Chromium's computed values are written in.
const ABSOLUTE = {pt: 4 / 3, pc: 16, in: 96, cm: 96 / 2.54, mm: 96 / 25.4, q: 96 / 101.6};
function resolvedValue(value) {
    if (typeof value !== "string") return value;
    if (/\.\d{5}/.test(value)) value = value.replace(/-?\d*\.\d{5,}(?=px)/g, (length) => String(Math.round(length * 10000) / 10000));
    const absolute = /^\s*(-?[\d.]+)(pt|pc|in|cm|mm|q)\s*$/i.exec(value);
    if (absolute) return lengthText(Number(absolute[1]) * ABSOLUTE[absolute[2].toLowerCase()]);
    if (/^\s*light-dark\(/i.test(value)) return CSSValueFormatter.getColor(value) ?? value;
    if (!/^\s*(?:calc|min|max|clamp)\(/i.test(value)) return value;
    const pixels = cssMath(value.trim());
    return pixels === null ? value : `${Math.round(pixels * 1000) / 1000}px`;
}

// Absolute lengths at CSS's exact ratios (1in = 96px = 72pt), where happy-dom 21 rounds them
// (9pt computed 11.9529px; Chromium's is 12px).
const CSSMeasurementConverter = require(path.join(HAPPY_DOM, "lib", "css", "declaration", "utilities",
    "CSSMeasurementConverter.js")).default;
const toPixels = CSSMeasurementConverter.toPixels;
CSSMeasurementConverter.toPixels = function (options) {
    const found = /^(-?[\d.]+)(pt|pc|in|cm|mm|q)$/i.exec(String(options.value).trim());
    // Kept whole, since a line height is a multiple of it; resolvedValue rounds what the page reads.
    if (found) return Number(found[1]) * ABSOLUTE[found[2].toLowerCase()];
    return toPixels.call(this, options);
};

// color-scheme is inherited (CSS Color Adjustment), where happy-dom 21 does not inherit it.
const INHERITED = require(path.join(HAPPY_DOM, "lib", "css", "declaration", "computed-style", "config",
    "CSSComputedStyleInheritedProperties.js")).default;
INHERITED["color-scheme"] = true;

// `inherit` in an inherited property (happy-dom 21 skips the declaration, so an earlier one of the
// element's rules won: `.paper-content p { font-size: inherit }` lost to `.chapter-body p`): the
// element's earlier declarations of that property go, so it keeps its parent's value, unless one
// of them is important and the `inherit` is not.
const CSSTextParser = require(path.join(HAPPY_DOM, "lib", "css", "declaration", "utilities", "CSSTextParser.js")).default;
const parseCSSText = CSSTextParser.parse;
// A font size in container query units (CSS Containment 3), which happy-dom 21 drops, and a `font`
// shorthand whose size is CSS math, which it reads whole as the family: the size is kept as written in
// FAKE_FONT_SIZE, a custom property, so it inherits as font-size does; every other font size of an
// element sets it to `initial`, so a child's own size wins. fontSizeOf resolves it against the
// nearest size container's box (containerUnits).
const FAKE_FONT_SIZE = "--obs-fake-font-size";
INHERITED[FAKE_FONT_SIZE] = true;
function fontSizeRules(rule) {
    const value = String(rule.value).trim();
    const important = rule.important;
    if (rule.name === "font-size") {
        return /cq(?:w|h|i|b|min|max)\b/i.test(value)
            ? [{name: FAKE_FONT_SIZE, value, important}]
            : [rule, {name: FAKE_FONT_SIZE, value: "initial", important}];
    }
    if (rule.name !== "font") return [rule];
    if (!/^(?:calc|min|max|clamp)\(/i.test(value)) return [rule, {name: FAKE_FONT_SIZE, value: "initial", important}];
    let depth = 0, end = 0;
    for (; end < value.length; end += 1) {
        if (value[end] === "(") depth += 1;
        else if (value[end] === ")" && --depth === 0) break;
    }
    const size = value.slice(0, end + 1);
    const rest = /^\s*(?:\/\s*(\S+))?\s+(.+)$/.exec(value.slice(end + 1));
    if (!rest) return [rule];
    return [{name: "font-style", value: "normal", important}, {name: "font-weight", value: "normal", important},
        {name: "line-height", value: rest[1] || "normal", important}, {name: "font-family", value: rest[2], important},
        ...(/cq(?:w|h|i|b|min|max)\b/i.test(size) ? [] : [{name: "font-size", value: size, important}]),
        {name: FAKE_FONT_SIZE, value: /cq(?:w|h|i|b|min|max)\b/i.test(size) ? size : "initial", important}];
}
CSSTextParser.parse = function (text) {
    let parsed = parseCSSText.call(this, text);
    if (parsed?.rules?.some((rule) => rule.name === "font" || rule.name === "font-size")) {
        const fontRules = parsed.rules.flatMap(fontSizeRules);
        parsed = {...parsed, rules: fontRules};
    }
    if (!parsed?.rules?.some((rule) => String(rule.value).trim() === "inherit")) return parsed;
    const rules = [];
    for (const rule of parsed.rules) {
        if (String(rule.value).trim() === "inherit" && INHERITED[rule.name]) {
            const kept = rules.filter((earlier) => earlier.name !== rule.name || (earlier.important && !rule.important));
            rules.length = 0;
            rules.push(...kept);
        }
        rules.push(rule);
    }
    return {...parsed, rules};
};

// A table section's rows (happy-dom 21 has none on thead, tbody and tfoot, which pipe-tables.js
// walks): its own tr children, in order, as Chromium's live collection holds them.
const HTMLTableSectionElement = require(path.join(HAPPY_DOM, "lib", "nodes", "html-table-section-element",
    "HTMLTableSectionElement.js")).default;
if (!("rows" in HTMLTableSectionElement.prototype)) {
    Object.defineProperty(HTMLTableSectionElement.prototype, "rows", {configurable: true, get() {
        return [...this.children].filter((child) => child.localName === "tr");
    }});
}

function schemeOf(page) {
    let resolving = false;
    return () => {
        const window = page.window;
        const device = page.browser?.settings.device;
        if (!window || !device) return "light";
        if (device.mediaType === "print") return "light";
        const preferred = device.prefersColorScheme === "dark" ? "dark" : "light";
        if (resolving) return preferred;
        resolving = true;
        try {
            const declared = String(ownStyle(window, window.document.documentElement).colorScheme || "").split(/\s+/);
            if (declared.includes(preferred)) return preferred;
            return declared.includes("dark") ? "dark" : declared.includes("light") ? "light" : preferred;
        } finally {
            resolving = false;
        }
    };
}

// Logical margins, paddings and borders (happy-dom 21 keeps `margin-block` and its longhands as
// written and computes no length for them, and drops `border-inline`): in the horizontal,
// left-to-right writing mode of every page, block start and end are top and bottom, and inline start
// and end left and right. A declaration of one is set as its physical sides, a border's whole value
// on each side, and the computed logical property reads its physical side.
const CSSPropertyManager = require(path.join(HAPPY_DOM, "lib", "css", "declaration", "property-manager",
    "CSSPropertyManager.js")).default;
const LOGICAL_SIDES = {block: ["top", "bottom"], inline: ["left", "right"]};
const LOGICAL = /^(margin|padding|border)-(block|inline)(?:-(start|end))?$/;
const setProperty = CSSPropertyManager.prototype.set;
// A padding or margin shorthand whose sides hold CSS math (happy-dom 21 splits it at every space, so
// `max(1.5rem, 84px)` broke it and the declaration was dropped): each side is set on its own.
const BOX_SHORTHAND = /^(margin|padding)$/;
const SIDES = ["top", "right", "bottom", "left"];
CSSPropertyManager.prototype.set = function (name, value, important) {
    const shorthand = BOX_SHORTHAND.exec(String(name));
    if (shorthand && value !== null && /\(/.test(String(value)) && !/var\(/i.test(String(value))) {
        const values = topLevel(String(value).trim(), " ").filter(Boolean);
        if (values.length >= 1 && values.length <= 4) {
            const [top, right = top, bottom = top, left = right] = values;
            return [top, right, bottom, left].flatMap((each, index) =>
                setProperty.call(this, `${shorthand[1]}-${SIDES[index]}`, each, important) || []);
        }
    }
    // The overflow shorthand sets its longhands, as in Chromium (happy-dom 21 keeps only `overflow`,
    // so a computed overflow-x or -y missed it): `overflow: hidden auto` is x hidden, y auto.
    if (String(name) === "overflow" && value !== null) {
        const [x, y = x] = String(value).trim().split(/\s+/);
        return [setProperty.call(this, name, value, important), setProperty.call(this, "overflow-x", x, important),
            setProperty.call(this, "overflow-y", y, important)].flatMap((each) => each || []);
    }
    const logical = LOGICAL.exec(String(name));
    if (!logical || value === null) return setProperty.call(this, name, value, important);
    const [, box, axis, edge] = logical;
    const [start, end] = LOGICAL_SIDES[axis];
    const values = topLevel(String(value).trim(), " ").filter(Boolean);
    const sides = edge ? [[edge === "start" ? start : end, String(value).trim()]]
        : box === "border" ? [[start, String(value).trim()], [end, String(value).trim()]]
        : [[start, values[0]], [end, values[1] ?? values[0]]];
    return sides.flatMap(([side, each]) => setProperty.call(this, `${box}-${side}`, each, important) || []);
};
// The physical computed property a logical one reads, by its camel-case name.
const PHYSICAL = Object.fromEntries(["margin", "padding", "border"].flatMap((box) => Object.entries({
    BlockStart: "Top", BlockEnd: "Bottom", InlineStart: "Left", InlineEnd: "Right"})
    .flatMap(([logical, side]) => (box === "border" ? ["Width", "Style", "Color"] : [""])
        .map((part) => [`${box}${logical}${part}`, `${box}${side}${part}`]))));
// A logical shorthand's computed value, as Chromium writes it: its two physical sides, or one where
// they are equal (`padding-inline`, which the screens layout's text margins set).
const LOGICAL_PAIRS = Object.fromEntries(["margin", "padding"].flatMap((box) => [
    [`${box}Block`, [`${box}Top`, `${box}Bottom`]], [`${box}Inline`, [`${box}Left`, `${box}Right`]]]));
const logicalPair = (style, name) => {
    const [first, second] = LOGICAL_PAIRS[name].map((side) => resolvedValue(style[side] || "0px"));
    return first === second ? first : `${first} ${second}`;
};

// Chromium's user-agent rules happy-dom 21 lacks: `[hidden]` and a closed `[popover]` are display
// none, at the user-agent level, so an author's display still wins. happy-dom's element defaults
// apply an entry's keys where the element's property of that name is truthy.
const CLOSED_POPOVER = "obsFakeClosedPopover";
const elementDefaults = require(path.join(HAPPY_DOM, "lib", "css", "declaration", "computed-style", "config",
    "CSSComputedStyleElementDefault.js")).default;
for (const [tag, rule] of Object.entries(elementDefaults)) {
    if (tag === "default") continue;
    elementDefaults[tag] = {...(typeof rule === "string" ? {default: rule} : rule), hidden: "display: none;",
        [CLOSED_POPOVER]: "display: none;"};
}
// A header cell is bold, as Chromium's user-agent sheet makes it.
elementDefaults.TH.default = `${elementDefaults.TH.default} font-weight: bold;`;

// The computed `font` as Chromium writes it (happy-dom 21 joins the longhands as written, so a rem
// size and a unitless line height stayed so, and a weight was dropped): style, small caps and weight
// where they are not normal, the size and the line height in pixels, then the family. The runtime
// measures text in that font (table.js), so the recorded widths are found by it.
const FONT_WEIGHTS = {normal: "400", bold: "700"};
function pixels(value, base) {
    const match = /^(-?[\d.]+)(px|rem|em|%|pt|pc|in|cm|mm|q)?$/i.exec(String(value).trim());
    if (!match) return null;
    const number = parseFloat(match[1]);
    if (match[2] && ABSOLUTE[match[2].toLowerCase()]) return number * ABSOLUTE[match[2].toLowerCase()];
    return match[2] === "px" || !match[2] && number === 0 ? number : match[2] === "%" ? number * base() / 100
        : match[2] ? number * base(match[2]) : null;
}
function lengthText(number) {
    return `${Math.round(number * 10000) / 10000}px`;
}
// The container query units at an element (CSS Containment 3): a hundredth of the content box of its
// nearest ancestor that is an inline-size or size container, from its recorded box, its block size
// from the nearest size container; where there is none, of the small viewport, as Chromium falls back.
function containerUnits(window, element) {
    let inline = null, block = null;
    const length = (value) => pixels(value, () => ROOT_FONT_SIZE) ?? 0;
    for (let node = element.parentElement; node && (inline === null || block === null); node = node.parentElement) {
        const style = ownStyle(window, node);
        const type = String(style.containerType || String(style.getPropertyValue("container") || "").split("/").pop()).trim();
        if (type !== "inline-size" && type !== "size") continue;
        const box = node.getBoundingClientRect();
        if (inline === null) {
            inline = box.width - length(style.paddingLeft) - length(style.paddingRight)
                - length(style.borderLeftWidth) - length(style.borderRightWidth);
        }
        if (type === "size" && block === null) {
            block = box.height - length(style.paddingTop) - length(style.paddingBottom)
                - length(style.borderTopWidth) - length(style.borderBottomWidth);
        }
    }
    const [width, height] = viewportOf();
    inline ??= width;
    block ??= height;
    return {cqw: inline / 100, cqi: inline / 100, cqh: block / 100, cqb: block / 100,
        cqmin: Math.min(inline, block) / 100, cqmax: Math.max(inline, block) / 100};
}
// The font size of an element whose size is CSS math or in container query units, which happy-dom 21
// keeps as written (through a custom property) or drops (FAKE_FONT_SIZE keeps it): its pixels at the
// element's containers; null for any other size.
function fakeFontSize(window, node) {
    const style = ownStyle(window, node);
    let kept = String(style.getPropertyValue(FAKE_FONT_SIZE) || "").trim();
    if (!kept || kept === "initial") {
        kept = String(style.fontSize || "").trim();
        if (!/^(?:calc|min|max|clamp)\(/i.test(kept)) return null;
    }
    return cssMath(kept, {...containerUnits(window, node), em: fontSizeOf(window, node.parentElement)});
}
function fontSizeOf(window, node) {
    if (!node || node.nodeType !== 1) return 16;
    const kept = fakeFontSize(window, node);
    if (kept !== null) return kept;
    const own = ownStyle(window, node).fontSize;
    // A font size the element does not set is its parent's, as font-size inherits.
    if (!own) return fontSizeOf(window, node.parentElement);
    return pixels(own, (unit) => unit === "rem" ? fontSizeOf(window, window.document.documentElement === node ? null
        : window.document.documentElement) : fontSizeOf(window, node.parentElement)) ?? 16;
}
// The computed `line-height` as Chromium resolves it: `normal` as it is, a number or a length in
// pixels (happy-dom 21 keeps a unitless line height and a rem as written).
function computedLineHeight(window, element, style) {
    const height = String(style.lineHeight || "normal").trim();
    if (height === "normal") return height;
    const size = fontSizeOf(window, element);
    return /^[\d.]+$/.test(height) ? lengthText(parseFloat(height) * size)
        : lengthText(pixels(height, (unit) => unit === "rem" ? fontSizeOf(window, window.document.documentElement) : size) ?? size);
}
function computedFont(window, element, style) {
    const size = fontSizeOf(window, element);
    const height = computedLineHeight(window, element, style);
    const line = height === "normal" ? "" : height;
    const weight = FONT_WEIGHTS[style.fontWeight] || style.fontWeight || "400";
    return [style.fontStyle && style.fontStyle !== "normal" ? style.fontStyle : "",
        style.fontVariant === "small-caps" ? "small-caps" : "", weight === "400" ? "" : weight,
        line ? `${lengthText(size)} / ${line}` : lengthText(size), style.fontFamily].filter(Boolean).join(" ");
}

// Chromium's table display values and preformatted text, which happy-dom 21 drops or lacks: its
// display parser accepts `table` and `table-row` but no other table value, so a cell's own
// `table-cell`, its user-agent rule as an author's, computed empty; and its `pre` keeps no white
// space. The parser takes them, and the user-agent rules give the table parts and `pre` Chromium's.
const CSSPropertySetParser = require(path.join(HAPPY_DOM, "lib", "css", "declaration", "property-manager", "parsers",
    "CSSPropertySetParser.js")).default;
const TABLE_DISPLAY = ["inline-table", "table-row-group", "table-header-group", "table-footer-group", "table-column",
    "table-column-group", "table-cell", "table-caption"];
const getDisplay = CSSPropertySetParser.getDisplay;
CSSPropertySetParser.getDisplay = function (value, important) {
    const lower = String(value).trim().toLowerCase();
    if (TABLE_DISPLAY.includes(lower)) return {display: {value: lower, important}};
    return getDisplay.call(this, value, important);
};
for (const [tag, rule] of Object.entries({THEAD: "display: table-header-group;", TFOOT: "display: table-footer-group;",
    COLGROUP: "display: table-column-group;", COL: "display: table-column;",
    PRE: "display: block; white-space: pre;", TEXTAREA: "white-space: pre-wrap;"})) {
    const current = elementDefaults[tag];
    elementDefaults[tag] = typeof current === "object" && current ? {...current, default: `${current.default || ""} ${rule}`} : rule;
}

// The cascade's cache: happy-dom keeps an element's computed style only through a WeakRef, so the
// garbage collector dropped it between two reads and the whole cascade ran again, most of a page's
// time where the runtime measures. The fake holds each cached style until happy-dom itself
// invalidates the entry (a DOM change sets its result to null), so a cache hit is as valid as
// happy-dom's own.
const CSSComputedStyle = require(path.join(HAPPY_DOM, "lib", "css", "declaration", "computed-style",
    "CSSComputedStyle.js")).default;
class HeldStyle {
    constructor(value) { this.value = value; }
    deref() { return this.value; }
}
const computeStyle = CSSComputedStyle.prototype.getComputedStyle;
CSSComputedStyle.prototype.getComputedStyle = function () {
    const element = this.element;
    if (!element[PropertySymbol.isConnected]) return computeStyle.call(this);
    // Each property read asks for the whole style again: one still held needs no walk up the page.
    const kept = element[PropertySymbol.cache]?.computedStyle?.result;
    if (kept instanceof HeldStyle) return kept.value;
    for (let node = element; node; node = node.parentNode) {
        if (node.shadowRoot || node.nodeType === 11) return computeStyle.call(this);
    }
    return cascade(this, element).manager;
};

// Most elements of a page share their style: every cell of a table column has one parent style and one
// set of declarations. A style is computed once for each pair of the two, in happy-dom's own steps
// (CSSComputedStyle.getComputedStyle), and kept with the parent's, which a change of the parent
// replaces. An element's own entry is dropped where happy-dom drops it: it stands on the same lists.
const computedStyleModules = path.join(HAPPY_DOM, "lib", "css", "declaration");
const MEASURED = require(path.join(computedStyleModules, "computed-style", "config",
    "CSSComputedStyleMeasurementProperties.js")).default;
const CSSVariableFormatter = require(path.join(computedStyleModules, "property-manager", "utilities",
    "CSSVariableFormatter.js")).default;
const styleSheets = new WeakMap();
const DocumentClass = require(path.join(HAPPY_DOM, "lib", "nodes", "document", "Document.js")).default;
const clearStyles = DocumentClass.prototype[PropertySymbol.clearComputedStyleCache];
// happy-dom calls this where a style sheet joins, leaves or changes.
DocumentClass.prototype[PropertySymbol.clearComputedStyleCache] = function () {
    styleSheets.delete(this);
    return clearStyles.call(this);
};
function declarations(computed, element) {
    const own = {element, cssTexts: []};
    const document = element[PropertySymbol.ownerDocument];
    if (!styleSheets.has(document)) styleSheets.set(document, computed.getStyleSheets(document));
    let scopeElements;
    for (const sheet of styleSheets.get(document)) {
        computed.parseCSSRules({elements: [own], cssRules: sheet.cssRules, get scopeElements() {
            if (!scopeElements) {
                scopeElements = [own];
                for (let node = element.parentNode; node?.nodeType === 1; node = node.parentNode) {
                    scopeElements.unshift({element: node, cssTexts: []});
                }
            }
            return scopeElements;
        }});
    }
    own.cssTexts.sort((left, right) => left.priorityWeight - right.priorityWeight);
    const defaults = elementDefaults[element[PropertySymbol.tagName]];
    let text = "";
    if (typeof defaults === "string") text += defaults;
    else if (defaults) for (const key of Object.keys(defaults)) if (key === "default" || element[key]) text += defaults[key];
    for (const {cssText} of own.cssTexts) text += cssText;
    return text + (element.getAttribute("style") || "");
}
function computedFrom(computed, parent, text, root) {
    const manager = new CSSPropertyManager();
    // What an element inherits, prepared once for all children of one style.
    if (parent) {
        if (!parent.inherited) {
            parent.inherited = new CSSPropertyManager();
            for (const name of Object.keys(parent.manager.properties)) {
                const {value, important} = parent.manager.properties[name];
                if (INHERITED[name]) parent.inherited.set(name, value, important);
            }
        }
        for (const [name, entry] of Object.entries(parent.inherited.properties)) manager.properties[name] = {...entry};
        Object.assign(manager.definedPropertyNames, parent.inherited.definedPropertyNames);
    }
    const parsed = CSSTextParser.parse(text);
    const variables = {...parent?.variables, ...parsed.variables};
    // An em is the parent's font size in font-size and the element's own elsewhere.
    const parentFontSize = parent?.fontSize ?? 16;
    let fontSize = parentFontSize, rootFontSize = parent?.rootFontSize ?? 16;
    for (const {name, value: written, important} of parsed.rules) {
        const value = CSSVariableFormatter.resolveVariables(written.trim(), variables);
        if (!value || value === "inherit" || (manager.get(name)?.important && !important)) continue;
        const affected = manager.set(name, value, important);
        if (affected.includes("font-size")) {
            const size = parseFloat(computed.parseMeasurementsInValue({value: manager.properties["font-size"].value,
                rootFontSize, parentFontSize, parentSize: parentFontSize}));
            if (!Number.isNaN(size)) fontSize = size;
            if (root) rootFontSize = fontSize;
        }
        for (const key of affected) {
            const property = MEASURED[key] && manager.properties[key];
            if (property) {
                property.value = computed.parseMeasurementsInValue({value: property.value, rootFontSize,
                    parentFontSize: key === "font-size" ? parentFontSize : fontSize,
                    parentSize: key === "font-size" ? parentFontSize : null});
            }
        }
    }
    return {manager, fontSize, rootFontSize, variables: {...parent?.variables, ...manager.getVariables()}, children: new Map()};
}
function cascade(computed, element) {
    const held = element[PropertySymbol.cache].computedStyle?.result;
    if (held instanceof HeldStyle && held.style) return held.style;
    const parent = element.parentNode?.nodeType === 1 ? cascade(computed, element.parentNode) : null;
    const text = declarations(computed, element);
    let style = parent?.children.get(text);
    if (!style) {
        style = computedFrom(computed, parent, text, element[PropertySymbol.tagName] === "HTML");
        parent?.children.set(text, style);
    }
    const entry = {result: Object.assign(new HeldStyle(style.manager), {style})};
    element[PropertySymbol.cache].computedStyle = entry;
    element[PropertySymbol.ownerDocument][PropertySymbol.affectsComputedStyleCache].push(entry);
    for (let node = element.parentNode; node?.nodeType === 1; node = node.parentNode) node[PropertySymbol.affectsCache].push(entry);
    return style;
}

// The cascade's speed: happy-dom matches every style rule against every element it computes. A rule
// is skipped where the element lacks an id, class, attribute or tag that each of its selectors needs, or
// no ancestor has what a selector needs of one; every other rule is matched as before. Only the
// cascade's calls are filtered (they ignore errors); a page's own matches() is not.
const QuerySelector = require(path.join(HAPPY_DOM, "lib", "query-selector", "QuerySelector.js")).default;
const happyMatches = QuerySelector.matches;
// happy-dom keeps an element's last answer though a sibling, a child or another radio button changed.
function fullMatch(element, selector, options) {
    element[PropertySymbol.cache].matches.delete(selector);
    return happyMatches.call(QuerySelector, element, selector, options);
}
const requirements = new Map();

function topLevel(text, separators) {
    const parts = [];
    let depth = 0;
    let quote = "";
    let start = 0;
    for (let index = 0; index < text.length; index += 1) {
        const character = text[index];
        if (quote) {
            if (character === "\\") index += 1;
            else if (character === quote) quote = "";
        } else if (character === "\"" || character === "'") quote = character;
        else if (character === "(" || character === "[") depth += 1;
        else if (character === ")" || character === "]") depth -= 1;
        else if (depth === 0 && separators.includes(character)) {
            parts.push(text.slice(start, index));
            start = index + 1;
        }
    }
    parts.push(text.slice(start));
    return parts;
}

// A class attribute's names, read once for each value: selectors ask them of every element.
const classNames = new Map();
function classesOf(element) {
    const value = element.getAttribute("class");
    if (!value) return null;
    if (!classNames.has(value)) classNames.set(value, new Set(value.trim().split(/\s+/)));
    return classNames.get(value);
}

// A selector's compounds, each with whether it stands for an ancestor of the subject: it does where a
// descendant or child combinator follows it, not where a sibling's does.
function compoundsOf(selector) {
    const compounds = [];
    let rest = selector.trim();
    while (rest) {
        const [compound] = topLevel(rest, " >+~\n\t");
        const after = rest.slice(compound.length);
        const [combinator] = /^[\s>+~]*/.exec(after);
        compounds.push({text: compound, ancestor: !/[+~]/.test(combinator)});
        rest = after.slice(combinator.length);
        if (!compound && !combinator) break;
    }
    return compounds;
}
// What an element must have to match a compound, outside the arguments of its pseudo-classes: an id,
// a class, an attribute or a tag; null where nothing is sure.
function needOf(compound) {
    let outside = compound.split("::")[0];
    for (let before = ""; before !== outside;) {
        before = outside;
        outside = outside.replace(/\([^()]*\)/g, "");
    }
    const attribute = /\[\s*([a-zA-Z][\w-]*)/.exec(outside);
    const names = outside.replace(/\[[^\]]*\]/g, "");
    const id = /#([\w-]+)/.exec(names);
    const name = /\.([\w-]+)/.exec(names);
    const tag = /^([a-zA-Z][\w-]*)/.exec(names);
    return id ? {id: id[1]} : name ? {className: name[1]} : attribute ? {attribute: attribute[1].toLowerCase()}
        : tag ? {tag: tag[1].toLowerCase()} : /:root(?![\w-])/.test(names) ? {tag: "html"} : null;
}
function meets(element, need) {
    return need.id !== undefined ? element.id === need.id
        : need.className !== undefined ? Boolean(classesOf(element)?.has(need.className))
            : need.attribute !== undefined ? element.hasAttribute(need.attribute)
                : element.localName.toLowerCase() === need.tag;
}
// For each comma-separated selector, what its subject and its ancestors must have, or null where a
// selector is not read here (an escape or a namespace).
function required(selector) {
    if (requirements.has(selector)) return requirements.get(selector);
    const needs = /[\\|]/.test(selector) ? null : topLevel(selector, ",").map((part) => {
        const compounds = compoundsOf(part);
        const subject = compounds.pop();
        return {subject: subject ? needOf(subject.text) : null,
            ancestors: compounds.filter(({ancestor}) => ancestor).map(({text}) => needOf(text)).filter(Boolean)};
    });
    requirements.set(selector, needs);
    return needs;
}

function possible(element, needs) {
    return needs.some(({subject, ancestors}) => (!subject || meets(element, subject)) && ancestors.every((need) => {
        for (let node = element.parentNode; node?.nodeType === 1; node = node.parentNode) if (meets(node, need)) return true;
        return false;
    }));
}

// A rule's selector list weighs as the most specific of its selectors the element matches, as in
// Chromium; happy-dom 21 weighs it by the first that matches, so a later rule of `:root,
// :root[data-theme]` lost to an earlier `:root[data-theme="system"]`.
QuerySelector.matches = function (element, selector, options) {
    if (options?.ignoreErrors && typeof selector === "string") {
        const needs = required(selector);
        if (needs && !possible(element, needs)) return null;
        const list = selectorLists.get(selector) ?? selectorLists.set(selector, topLevel(selector, ",")).get(selector);
        if (list.length > 1) {
            let best = null;
            for (const each of list) {
                const match = fullMatch(element, each, options);
                if (match && (!best || match.priorityWeight > best.priorityWeight)) best = match;
            }
            return best;
        }
    }
    // A page asks only whether the element matches, not the weight.
    const tests = typeof selector === "string" && !options?.ignoreErrors ? plain(selector) : null;
    if (tests) return passes(element, tests) ? {priorityWeight: 0} : null;
    return fullMatch(element, selector, options);
};
const selectorLists = new Map();

// happy-dom tries each style rule of a sheet on each element of the cascade. The fake finds a run of
// style rules by the id, class, attribute or tag their subjects need (`required`) and tries only those an element
// can match, in the sheet's order, so an element takes the same declarations in the same order.
const CSSRuleTypeEnum = require(path.join(HAPPY_DOM, "lib", "css", "CSSRuleTypeEnum.js")).default;
const parseRules = CSSComputedStyle.prototype.parseCSSRules;
const rulePlans = new WeakMap();
function rulePlan(cssRules) {
    const known = rulePlans.get(cssRules);
    // A page can insert and delete rules in place, so a plan holds only for the rules it was made of.
    if (known && known.rules.length === cssRules.length && known.rules.every((rule, index) => rule === cssRules[index])) {
        return known.parts;
    }
    const parts = [];
    let run = null;
    const file = (index, key, at) => index.get(key)?.push(at) ?? index.set(key, [at]);
    [...cssRules].forEach((rule) => {
        if (rule.type !== CSSRuleTypeEnum.styleRule) {
            // Of the other rules only these hold style rules the cascade reads.
            if ([CSSRuleTypeEnum.mediaRule, CSSRuleTypeEnum.supportsRule, CSSRuleTypeEnum.containerRule].includes(rule.type)) {
                run = null;
                parts.push({other: [rule]});
            }
            return;
        }
        if (!rule.selectorText) return;
        if (!run) parts.push(run = {rules: [], ids: new Map(), classes: new Map(), attributes: new Map(), tags: new Map(), any: []});
        const at = run.rules.push(rule) - 1;
        const needs = required(rule.selectorText);
        if (!needs || needs.some(({subject}) => !subject)) run.any.push(at);
        else for (const {subject: need} of needs) {
            if (need.attribute !== undefined) file(run.attributes, need.attribute, at);
            else if (need.id !== undefined) file(run.ids, need.id, at);
            else if (need.className !== undefined) file(run.classes, need.className, at);
            else file(run.tags, need.tag, at);
        }
    });
    rulePlans.set(cssRules, {rules: [...cssRules], parts});
    return parts;
}
// Whether a media rule applies, decided once for the viewport and the device settings it was asked at.
// A length in em or rem in a media query is of the initial font size (Media Queries 4, Units).
const MediaQueryList = require(path.join(HAPPY_DOM, "lib", "match-media", "MediaQueryList.js")).default;
const mediaAnswers = new WeakMap();
function mediaMatches(window, media) {
    const device = windowPages.get(window)?.browser?.settings.device;
    const at = `${window.innerWidth}x${window.innerHeight} ${device ? Object.values(device).join(" ") : ""}`;
    let known = mediaAnswers.get(window);
    if (known?.at !== at) mediaAnswers.set(window, known = {at, answers: new Map()});
    if (!known.answers.has(media)) {
        known.answers.set(media, new MediaQueryList({window, media, rootFontSize: ROOT_FONT_SIZE}).matches);
    }
    return known.answers.get(media);
}
CSSComputedStyle.prototype.parseCSSRules = function (options) {
    if (!options.hostElement && !options.elements.length) return;
    for (const part of rulePlan(options.cssRules)) {
        if (part.other) {
            const [rule] = part.other;
            if (rule.type !== CSSRuleTypeEnum.mediaRule) parseRules.call(this, {...options, cssRules: part.other});
            else if (mediaMatches(this.element[PropertySymbol.window], rule.conditionText)) {
                this.parseCSSRules({elements: options.elements, cssRules: rule.cssRules, hostElement: options.hostElement,
                    scopeElement: options.scopeElement});
            }
            continue;
        }
        for (const element of options.elements) {
            const node = element.element;
            const found = part.any.slice();
            const add = (list) => { if (list) for (let index = 0; index < list.length; index += 1) found.push(list[index]); };
            add(part.ids.get(node.id));
            classesOf(node)?.forEach((name) => add(part.classes.get(name)));
            if (part.attributes.size) for (const name of node.getAttributeNames()) add(part.attributes.get(name.toLowerCase()));
            add(part.tags.get(node.localName.toLowerCase()));
            found.sort((left, right) => left - right);
            for (let index = 0; index < found.length; index += 1) {
                const at = found[index];
                if (at === found[index - 1]) continue;
                const rule = part.rules[at];
                const match = QuerySelector.matches(node, rule.selectorText, {ignoreErrors: true, scope: options.scopeElement?.element});
                if (match) element.cssTexts.push({cssText: rule[PropertySymbol.cssText], priorityWeight: match.priorityWeight});
            }
        }
    }
};
// An inherited style is copied with a structured clone, which is slow for its flat entries.
CSSPropertyManager.prototype.clone = function () {
    const copy = new CSSPropertyManager();
    for (const [name, entry] of Object.entries(this.properties)) copy.properties[name] = {...entry};
    copy.definedPropertyNames = {...this.definedPropertyNames};
    return copy;
};

// A selector whose every compound is alone and holds only a tag, ids, classes and attributes, as a list
// of tests an element passes one of; null for any other. A page asks mostly these.
const plainSelectors = new Map();
const PLAIN = /^(?:\*|[a-zA-Z][\w-]*)?(?:#(?!\d)[\w-]+|\.(?!\d)[\w-]+|\[[a-zA-Z][\w-]*(?:="[^"\\\]]*")?\])*$/;
function plain(selector) {
    if (plainSelectors.has(selector)) return plainSelectors.get(selector);
    const parts = topLevel(selector, ",").map((part) => part.trim());
    const tests = !parts.every((part) => part && PLAIN.test(part)) ? null : parts.map((part) => ({
        tag: /^[a-zA-Z][\w-]*/.exec(part)?.[0].toLowerCase(),
        ids: [...part.replace(/\[[^\]]*\]/g, "").matchAll(/#([\w-]+)/g)].map((found) => found[1]),
        classes: [...part.replace(/\[[^\]]*\]/g, "").matchAll(/\.([\w-]+)/g)].map((found) => found[1]),
        attributes: [...part.matchAll(/\[([\w-]+)(?:="([^"]*)")?\]/g)].map((found) => [found[1], found[2]]),
    }));
    plainSelectors.set(selector, tests);
    return tests;
}
function passes(element, tests) {
    return tests.some(({tag, ids, classes, attributes}) => (!tag || element.localName.toLowerCase() === tag)
        && ids.every((id) => element.id === id)
        && (!classes.length || classes.every((name) => classesOf(element)?.has(name)))
        && attributes.every(([name, value]) => value === undefined ? element.hasAttribute(name) : element.getAttribute(name) === value));
}

// happy-dom's querySelectorAll builds a position text for each element it passes and adds the query to
// each one's cache list. The fake walks the elements in document order, tries only those the selector
// can match (`required`) and keeps each answer until the document changes (`changes`).
const NodeList = require(path.join(HAPPY_DOM, "lib", "nodes", "node", "NodeList.js")).default;
const queries = new WeakMap();
const readSelectors = new Set();
const happyQueries = {all: QuerySelector.querySelectorAll, first: QuerySelector.querySelector};
function query(node, selector, first) {
    const kind = first ? "first" : "all";
    const needs = typeof selector === "string" && selector.trim() ? required(selector) : null;
    if (!needs || node.host) return happyQueries[kind].call(QuerySelector, node, selector);
    const document = node[PropertySymbol.ownerDocument] || node;
    const at = changes.get(document) || 0;
    let known = queries.get(node);
    if (known?.at !== at) queries.set(node, known = {at, all: new Map(), first: new Map()});
    if (known[kind].has(selector)) return known[kind].get(selector);
    // happy-dom refuses a selector it cannot read, also where nothing would be tried.
    if (!readSelectors.has(selector)) {
        happyQueries.all.call(QuerySelector, document.createElement("div"), selector);
        readSelectors.add(selector);
    }
    const tests = plain(selector);
    const options = {scope: node === document ? document.documentElement : node};
    const found = [];
    const walk = (parent) => {
        const children = parent[PropertySymbol.elementArray];
        for (let index = 0; index < children.length; index += 1) {
            const element = children[index];
            if (tests ? passes(element, tests) : possible(element, needs) && fullMatch(element, selector, options)) {
                found.push(element);
                if (first) return true;
            }
            if (walk(element)) return true;
        }
        return false;
    };
    walk(node);
    const answer = first ? found[0] || null : new NodeList(PropertySymbol.illegalConstructor, found);
    known[kind].set(selector, answer);
    return answer;
}
QuerySelector.querySelectorAll = (node, selector) => query(node, selector, false);
QuerySelector.querySelector = (node, selector) => query(node, selector, true);

// An attribute is looked up by name millions of times a run; most names are in lower case already.
const NamedNodeMap = require(path.join(HAPPY_DOM, "lib", "nodes", "element", "NamedNodeMap.js")).default;
const getNamedItem = NamedNodeMap.prototype.getNamedItem;
const lowerNames = new Set();
NamedNodeMap.prototype.getNamedItem = function (name) {
    if (!lowerNames.has(name)) {
        if (typeof name !== "string" || name !== name.toLowerCase()) return getNamedItem.call(this, name);
        lowerNames.add(name);
    }
    return this[PropertySymbol.itemsByName].get(name)?.[0] || null;
};

// A structured clone in the page's own realm, so a clone's objects are the page's objects. It is
// evaluated in the page; it closes over nothing of this file.
function structuredCloneStandIn(value) {
    const seen = new Map();
    const fail = (what) => {
        throw new DOMException(`${what} could not be cloned.`, "DataCloneError");
    };
    const clone = (current) => {
        if (current === null || typeof current !== "object") {
            if (typeof current === "function" || typeof current === "symbol") fail(String(current));
            return current;
        }
        if (seen.has(current)) return seen.get(current);
        const tag = Object.prototype.toString.call(current);
        let result;
        if (Array.isArray(current)) {
            result = [];
            seen.set(current, result);
            current.forEach((item, index) => { result[index] = clone(item); });
            return result;
        }
        if (tag === "[object Date]") result = new Date(current.getTime());
        else if (tag === "[object RegExp]") result = new RegExp(current.source, current.flags);
        else if (tag === "[object ArrayBuffer]") result = current.slice(0);
        else if (ArrayBuffer.isView(current)) result = new globalThis[current.constructor.name](current);
        else if (tag === "[object Map]") {
            result = new Map();
            seen.set(current, result);
            current.forEach((item, key) => result.set(clone(key), clone(item)));
            return result;
        } else if (tag === "[object Set]") {
            result = new Set();
            seen.set(current, result);
            current.forEach((item) => result.add(clone(item)));
            return result;
        } else if (typeof current.nodeType === "number" || typeof current.then === "function") fail(tag);
        else {
            result = {};
            seen.set(current, result);
            for (const key of Object.keys(current)) result[key] = clone(current[key]);
            return result;
        }
        seen.set(current, result);
        return result;
    };
    return clone(value);
}

function isLoopback(hostname) {
    const host = hostname.replace(/^\[|\]$/g, "");
    return host === "localhost" || host === "::1" || host === "0.0.0.0" || host === "::" ||
        /^127\.\d+\.\d+\.\d+$/.test(host);
}

// Whether a URL leaves the machine: http, https, ws and wss to a host that is not loopback.
function remote(url) {
    let parsed;
    try {
        parsed = new URL(url);
    } catch {
        return null;
    }
    if (!["http:", "https:", "ws:", "wss:"].includes(parsed.protocol)) return null;
    if (isLoopback(parsed.hostname)) return null;
    return {host: parsed.hostname, port: parsed.port || {"http:": 80, "ws:": 80}[parsed.protocol] || 443};
}

// The size an image's own bytes declare, for a data: or file: source the fake can read: a PNG's,
// a GIF's or a JPEG's header, or an SVG's width and height; null for any other.
function decodedSize(source) {
    let bytes;
    try {
        if (source.startsWith("data:")) {
            const comma = source.indexOf(",");
            const meta = source.slice(5, comma);
            const data = source.slice(comma + 1);
            bytes = meta.endsWith(";base64") ? Buffer.from(data, "base64") : Buffer.from(decodeURIComponent(data));
        } else if (source.startsWith("file:")) {
            bytes = fs.readFileSync(fileURLToPath(source));
        } else {
            return null;
        }
    } catch {
        return null;
    }
    if (bytes.length >= 24 && bytes.readUInt32BE(0) === 0x89504e47) return [bytes.readUInt32BE(16), bytes.readUInt32BE(20)];
    if (bytes.length >= 10 && bytes.toString("latin1", 0, 3) === "GIF") return [bytes.readUInt16LE(6), bytes.readUInt16LE(8)];
    if (bytes.length >= 4 && bytes[0] === 0xff && bytes[1] === 0xd8) {
        for (let at = 2; at + 9 < bytes.length;) {
            if (bytes[at] !== 0xff) return null;
            const marker = bytes[at + 1];
            if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
                return [bytes.readUInt16BE(at + 7), bytes.readUInt16BE(at + 5)];
            }
            at += 2 + bytes.readUInt16BE(at + 2);
        }
        return null;
    }
    const text = bytes.toString("utf8", 0, Math.min(bytes.length, 4096));
    const svg = /<svg\b[^>]*>/.exec(text);
    if (svg) {
        const length = (name) => Number.parseFloat((new RegExp(`\\b${name}="([\\d.]+)`).exec(svg[0]) || [])[1]);
        const [width, height] = [length("width"), length("height")];
        if (width && height) return [width, height];
        const box = /viewBox="[\d.-]+[ ,]+[\d.-]+[ ,]+([\d.]+)[ ,]+([\d.]+)"/.exec(svg[0]);
        if (box) return [Number(box[1]), Number(box[2])];
    }
    return null;
}

// Playwright's URL glob as a RegExp: `**` matches anything, `*` anything but a slash.
function globPattern(glob) {
    const source = glob.split("**").map((part) => part.split("*")
        .map((piece) => piece.replace(/[.+?^${}()|[\]\\]/g, "\\$&")).join("[^/]*")).join(".*");
    return new RegExp(`^${source}$`);
}

// The response headers a cross-origin CORS response shows the page without exposing them.
const CORS_SAFELISTED = new Set(["cache-control", "content-language", "content-length", "content-type", "expires",
    "last-modified", "pragma"]);

function lowerHeaders(headers) {
    return Object.fromEntries(Object.entries(headers || {}).map(([name, value]) => [name.toLowerCase(), String(value)]));
}

// A Content Security Policy header as the fake enforces it: its sandbox flags (null: no sandbox) and
// whether its connect-src (else default-src) allows a request's URL.
function parsePolicy(text) {
    const directives = {};
    for (const part of String(text).split(";")) {
        const [name, ...values] = part.trim().split(/\s+/);
        if (name && !(name.toLowerCase() in directives)) directives[name.toLowerCase()] = values;
    }
    const sources = directives["connect-src"] || directives["default-src"] || null;
    const allowed = (source, url, origin) => {
        const lower = source.toLowerCase();
        if (lower === "'self'") return origin !== "null" && url.origin === origin;
        if (lower === "*") return ["http:", "https:", "ws:", "wss:"].includes(url.protocol);
        if (/^[a-z][a-z0-9+.-]*:$/.test(lower)) return url.protocol === lower;
        if (lower.startsWith("'")) return false;
        const found = /^(?:([a-z][a-z0-9+.-]*):\/\/)?(\*\.)?([^/:]+)(?::(\d+|\*))?(\/.*)?$/.exec(lower);
        if (!found) return false;
        const [, scheme, wildcard, host, port, path] = found;
        if (scheme && `${scheme}:` !== url.protocol) return false;
        if (!scheme && !["http:", "https:"].includes(url.protocol)) return false;
        const hostname = url.hostname.toLowerCase();
        if (wildcard ? !hostname.endsWith(`.${host}`) : hostname !== host) return false;
        if (port && port !== "*" && url.port !== port) return false;
        return !path || (path.endsWith("/") ? url.pathname.startsWith(path) : url.pathname === path);
    };
    return {
        text: String(text),
        sandbox: "sandbox" in directives ? directives.sandbox.map((flag) => flag.toLowerCase()) : null,
        connects(address, window, origin) {
            if (!sources) return true;
            const url = new URL(address, String(window.location.href));
            return sources.some((source) => allowed(source, url, origin));
        },
    };
}

// A sandboxed document without allow-same-origin has an opaque origin, whose storage throws on
// every access, as Chromium's does.
function sandboxStorage(window) {
    for (const name of ["localStorage", "sessionStorage"]) {
        Object.defineProperty(window, name, {configurable: true, get() {
            throw new window.DOMException(`Failed to read the '${name}' property from 'Window': The document is ` +
                "sandboxed and lacks the 'allow-same-origin' flag.", "SecurityError");
        }});
    }
}

// The routed requests waiting for the test's answer, by serial; the host's channel asks the facade
// while a call runs and the facade's routeReply line answers (fake_page.py, FakeBrowser.call).
const ROUTE_ANSWERS = new Map();
let routeSerial = 0;

function askRoute(page, handler, request) {
    if (require.main !== module) {
        return Promise.reject(new FakeError("unsupported", `${NAME}: a route needs the facade's channel (${NOTE}).`));
    }
    routeSerial += 1;
    const serial = routeSerial;
    return new Promise((resolve) => {
        ROUTE_ANSWERS.set(serial, resolve);
        process.stdout.write(JSON.stringify({route: serial, page, handler, request}) + "\n");
    });
}

// The page's clock: timers, intervals, animation frames and idle callbacks as tasks at virtual times.
class Clock {
    constructor(page) {
        this.page = page;
        this.now = 0;
        this.tasks = [];
        this.serial = 0;
    }

    add(handler, delay, args, interval, at) {
        const id = ++this.serial;
        const wait = Math.max(0, Number(delay) || 0);
        this.tasks.push({id, at: at ?? this.now + wait, delay: wait, handler, args, interval: interval ? Math.max(1, wait) : 0,
            frame: args === null});
        return id;
    }

    frame(callback) {
        const at = (Math.floor(this.now / FRAME_MS) + 1) * FRAME_MS;
        return this.add(callback, 0, null, false, at);
    }

    clear(id) {
        const index = this.tasks.findIndex((task) => task.id === id);
        if (index >= 0) this.tasks.splice(index, 1);
    }

    next() {
        let first = null;
        for (const task of this.tasks) {
            if (!first || task.at < first.at || task.at === first.at && task.id < first.id) first = task;
        }
        return first;
    }

    // Runs the first task; the page's error handling sees what it throws.
    run(task) {
        this.tasks.splice(this.tasks.indexOf(task), 1);
        this.now = Math.max(this.now, task.at);
        if (task.interval) this.tasks.push({...task, at: this.now + task.interval});
        const window = this.page.window;
        if (this.page.locked) return;
        window[TASK] = () => {
            if (typeof task.handler === "string") window.eval(task.handler);
            else if (task.args === null) task.handler.call(window, this.now);
            else task.handler.apply(window, task.args);
        };
        try {
            if (this.page.taskBound) BOUNDED_TASK.runInContext(window, {timeout: this.page.taskBound});
            else window[TASK]();
        } catch (error) {
            if (error?.code === "ERR_SCRIPT_EXECUTION_TIMEOUT") this.page.locked = true;
            else this.page.uncaught(error);
        }
    }

    // Runs every task due by `until`, in order; the clock ends at `until`.
    async advance(until) {
        let ran = 0;
        for (let task = this.next(); task && task.at <= until; task = this.next()) {
            this.run(task);
            await turns(1);
            if (++ran > TASKS_PER_INSTANT * 10) break;
        }
        this.now = Math.max(this.now, until);
    }
}

function turns(count) {
    let chain = Promise.resolve();
    for (let index = 0; index < count; index += 1) chain = chain.then(() => new Promise((resolve) => setImmediate(resolve)));
    return chain;
}

function formatted(args) {
    return args.map((arg) => typeof arg === "string" ? arg : util.inspect(arg, {depth: 2})).join(" ");
}

const CONSOLE_TYPES = {log: "log", info: "info", warn: "warning", error: "error", debug: "debug", trace: "trace",
    dir: "dir", table: "table", assert: "assert", count: "count", group: "startGroup", groupCollapsed: "startGroup",
    groupEnd: "endGroup", time: "time", timeEnd: "timeEnd", timeLog: "log", clear: "clear", dirxml: "dirxml"};

class FakePage {
    constructor(id, options) {
        this.id = id;
        this.viewport = options.viewport || [1280, 720];
        // Whether the page runs its own scripts; the facade's set_java_script_enabled changes it.
        this.scripts = true;
        // Scripts run before the page's own at each open (Playwright's add_init_script), and the URL
        // patterns whose requests fail as an aborted route fails them (route with route.abort()).
        this.initScripts = [];
        this.aborted = [];
        // The routes a test gave (FakePage.route in fake_page.py): {pattern, handler}, the latest first
        // to match; the cookies of the page's context; and the Content Security Policy of the document
        // a route served (null: none).
        this.routes = [];
        this.cookies = [];
        this.policy = null;
        this.media = {mediaType: "screen", prefersColorScheme: "light", prefersReducedMotion: "no-preference",
            forcedColors: "none", ...(options.media || {})};
        this.events = [];
        this.defaults = new Map();
        this.browser = null;
        this.window = null;
        this.storage = {};
        this.hovered = null;
        this.dirty = new WeakSet();
        this.pending = 0;
        // The files the page downloaded, in order: {filename, url, bytes (a Buffer) or error}.
        this.downloads = [];
        // The URLs of the new pages the page's links opened, in order.
        this.popups = [];
        // The state's recording the page replays (null: the door's defaults), the step it has
        // reached, and what it asked at each step, by expectation and key.
        this.recording = null;
        this.taskBound = 0;
        this.reached = 0;
        this.asked = new Map();
        // Within a step: how many of a key's recorded box-sequence answers the page took, by key,
        // and the resize observers' elements with the answer they last reported.
        this.taken = new Map();
        // Within a step: the key of the element the page last scrolled into view ("" before any), the
        // epoch its answers are of, and every epoch it has been at.
        this.epoch = "";
        this.epochs = new Set([""]);
        this.observed = new Set();
    }

    // The next of the boxes Chromium answered `key` within the step reached, in the order the page
    // asked (`box-sequence`), or undefined once the page has taken them all.
    nextBox(key) {
        return this.next("box-sequence", key);
    }

    // The next answer Chromium gave within the step reached to a call of `kind` for `key`, in the
    // order the page asked: `box-sequence` (getBoundingClientRect), `rects-sequence`
    // (getClientRects), `hit-sequence` (elementFromPoint, under the key "document") and
    // `visible-sequence` (checkVisibility), `sizes-sequence` (a client, offset or scroll size, under
    // "<key>|<name>"), `scroll-sequence` (a read of scrollTop or scrollLeft, under "<key>|top" or "<key>|left");
    // undefined once the page has taken them all, or where none is recorded.
    // Where the step's answers carry their scroll epoch (`sequence-epochs`: [epoch, answer]), the
    // next answer of the page's current epoch, else the last one of an epoch it has been at: the page may
    // ask a key more or less often than Chromium did between two scrolls, and still gets Chromium's
    // answer for where the page then stood.
    next(kind, key) {
        const sequence = this.recordedAt(kind)?.[key];
        const answer = this.at?.answer;
        if (!sequence) return undefined;
        const counter = `${kind} ${key}`;
        if (answer["sequence-epochs"]) {
            const taken = this.taken.get(counter) || 0;
            let index = sequence.findIndex(([epoch], position) => position >= taken && epoch === this.epoch);
            if (index < 0) {
                index = -1;
                sequence.forEach(([epoch], position) => { if (this.epochs.has(epoch)) index = position; });
                if (index < 0) return undefined;
            } else {
                this.taken.set(counter, index + 1);
            }
            return sequence[index][1];
        }
        const taken = this.taken.get(counter) || 0;
        if (taken >= sequence.length) return undefined;
        this.taken.set(counter, taken + 1);
        return sequence[taken];
    }

    // The answers of `kind` recorded within the step reached, where any.
    // A step whose answers carry their scroll epoch (a `within: hits` state's) answers nothing once it
    // ended (`end_step`): the page then reads its answers after the step.
    recordedAt(kind) {
        if (this.at?.recording !== this.recording || this.at.reached !== this.reached) {
            this.at = {recording: this.recording, reached: this.reached,
                answer: (this.recording?.answers || []).find((each) => each.step === this.reached)};
        }
        if (this.stepEnded && this.at.answer?.["sequence-epochs"]) return undefined;
        return this.at.answer?.[kind];
    }

    // The next of the values Chromium answered for an element's client or scroll size (`<key>|<name>`)
    // within the step reached, in the order the page read them (`size-sequence`); once the page has
    // taken them all, the last of them until the step ends (the runtime may measure once more than
    // Chromium did before the step's own work changes the size), and undefined after it ends, when
    // the size after the step answers.
    nextSize(key, name) {
        if (this.stepEnded) return undefined;
        const answer = (this.recording?.answers || []).find((each) => each.step === this.reached);
        const read = `${key}|${name}`;
        const sequence = answer?.["size-sequence"]?.[read];
        if (!sequence) return undefined;
        const taken = this.taken.get(read) || 0;
        this.taken.set(read, taken + 1);
        return sequence[Math.min(taken, sequence.length - 1)];
    }

    // Where a scrollIntoView of `key` within the step reached left each scroller (`scrolled`).
    scrolled(key) {
        const answer = (this.recording?.answers || []).find((each) => each.step === this.reached);
        return answer?.scrolled?.[key];
    }

    // The page asked `kind` (an expectation's name) of `key`: listed for the recorder by step.
    ask(kind, key) {
        if (!this.asked.has(this.reached)) this.asked.set(this.reached, {});
        const step = this.asked.get(this.reached);
        (step[kind] = step[kind] || new Set()).add(key);
    }

    // The answer of the latest step reached that recorded `kind` for `key` (for the whole answer
    // where `key` is undefined), or undefined where no step did.
    recorded(kind, key) {
        const answers = this.recording?.answers || [];
        for (let index = answers.length - 1; index >= 0; index -= 1) {
            const answer = answers[index];
            if (answer.step > this.reached || !answer[kind]) continue;
            if (key === undefined) return answer[kind];
            if (Object.prototype.hasOwnProperty.call(answer[kind], key)) return answer[kind][key];
        }
        // A named table row or sheet (door-key.js) and what it holds are found by its name wherever
        // it stands: the paged reader lays a chapter out again in a measuring sheet it removes within the
        // step, so no recording holds the row there; the key's tail from its first named part is matched.
        const parts = typeof key === "string" ? key.split(" > ") : [];
        const named = parts.findIndex((part) => part.includes("@"));
        if (named < 0) return undefined;
        const tail = parts.slice(named).join(" > ");
        for (let index = answers.length - 1; index >= 0; index -= 1) {
            const answer = answers[index];
            if (answer.step > this.reached || !answer[kind]) continue;
            // Each answer's keys by each of their tails from a named part, worked out once.
            const tails = (this.tails ||= new WeakMap());
            let byTail = tails.get(answer[kind]);
            if (!byTail) {
                byTail = new Map();
                for (const each of Object.keys(answer[kind])) {
                    const eachParts = each.split(" > ");
                    eachParts.forEach((part, at) => {
                        if (!part.includes("@")) return;
                        const eachTail = eachParts.slice(at).join(" > ");
                        if (!byTail.has(eachTail)) byTail.set(eachTail, each);
                    });
                }
                tails.set(answer[kind], byTail);
            }
            const found = byTail.get(tail);
            if (found !== undefined) return answer[kind][found];
        }
        return undefined;
    }

    // Work the page awaits outside happy-dom: it is busy until the promise settles.
    track(promise) {
        this.pending += 1;
        const end = () => { this.pending -= 1; };
        promise.then(end, end);
        return promise;
    }

    event(event) {
        this.events.push(event);
    }

    // The page downloads the file `url` names, a blob: URL the page made or a data: URL, under the
    // link's `download` name, else the URL's last segment.
    download(url, name) {
        const entry = {url, filename: name || decodeURIComponent(url.split(/[?#]/)[0].split("/").pop() || "") || "download"};
        this.downloads.push(entry);
        if (url.startsWith("blob:")) {
            const blob = resolveObjectURL(url);
            if (!blob) {
                entry.error = `the blob: URL ${url} names no blob; the page revoked it before the download`;
                return;
            }
            entry.pending = true;
            this.track(blob.arrayBuffer().then((buffer) => { entry.bytes = Buffer.from(buffer); },
                (error) => { entry.error = String(error?.message || error); })
                .finally(() => { entry.pending = false; }));
        } else if (url.startsWith("data:")) {
            const inline = /^data:[^,]*?(;base64)?,(.*)$/s.exec(url);
            entry.bytes = inline[1] ? Buffer.from(decodeURIComponent(inline[2]), "base64")
                : Buffer.from(decodeURIComponent(inline[2]), "utf8");
        } else {
            entry.error = `the fake browser downloads only a blob: or data: URL, not ${url} (${NOTE}, The fake browser)`;
        }
    }

    uncaught(error) {
        const window = this.window;
        if (!window) return;
        window[PropertySymbol.dispatchError](error);
    }

    // A default answer the page was given, by the call and the element's key.
    gave(call, element, answer) {
        const key = `${call} ${element ? doorKey(element) : "window"} -> ${answer}`;
        this.defaults.set(key, (this.defaults.get(key) || 0) + 1);
    }

    console() {
        const page = this;
        const console = {};
        for (const [method, type] of Object.entries(CONSOLE_TYPES)) {
            console[method] = (...args) => {
                if (method === "assert") {
                    if (args[0]) return;
                    args = ["Assertion failed:", ...args.slice(1)];
                }
                page.event({type: "console", level: type, text: formatted(args)});
            };
        }
        return console;
    }

    settings() {
        const page = this;
        // A replayed phone's state is a touch device at its scale, as Chromium's emulated phone is:
        // happy-dom answers `(pointer: coarse)` and `(hover: none)` from the touch points.
        const context = this.recording?.context || {};
        return {
            // A page without scripts, as a frame sandboxed without allow-scripts, runs none of its own.
            enableJavaScriptEvaluation: this.scripts,
            suppressInsecureJavaScriptEnvironmentWarning: true,
            suppressCodeGenerationFromStringsWarning: true,
            device: {...this.media},
            navigator: {maxTouchPoints: context.touch ? 1 : 0},
            viewport: {width: this.viewport[0], height: this.viewport[1], devicePixelRatio: context.scale || 1},
            navigation: {disableMainFrameNavigation: true, disableChildPageNavigation: true},
            fetch: {interceptor: {
                beforeAsyncRequest: ({request, window}) => page.intercept(request, window),
                beforeSyncRequest: ({request, window}) => {
                    page.request(request, window);
                    return undefined;
                },
            }},
        };
    }

    // Each request the page makes through happy-dom's fetch (fetch, XMLHttpRequest and the resources
    // happy-dom loads) is a `request` event, as Playwright's page reports it, but for happy-dom's
    // CORS preflight, which Playwright does not report. The interceptor cannot tell the preflight
    // from a page's own OPTIONS request, which the runtime never makes, so no OPTIONS request is
    // reported. One that leaves the machine is refused.
    request(request, window, routed = false) {
        const url = String(request.url);
        if (request.method !== "OPTIONS") this.event({type: "request", url});
        if (this.aborted.some((pattern) => pattern.test(url))) {
            if (request.method !== "OPTIONS") this.event({type: "requestfailed", url});
            throw new (window || this.window).TypeError(`net::ERR_FAILED: the route aborted ${url}`);
        }
        if (!routed) this.refuse(request.url, window);
    }

    // The latest route whose glob matches the URL, or undefined.
    routeOf(url) {
        return [...this.routes].reverse().find((route) => route.pattern.test(String(url)));
    }

    // Asks the test's route handler for its answer to a request, over the host's channel while the
    // call that made the request runs (fake_page.py, FakeBrowser.call).
    async askHandler(route, request) {
        this.pending += 1;
        try {
            return await askRoute(this.id, route.handler, request);
        } finally {
            this.pending -= 1;
        }
    }

    // The document a route serves for a navigation: its text, with its headers' policy applied.
    async routedDocument(url, route) {
        this.event({type: "request", url});
        const answer = await this.askHandler(route, {url, method: "GET", headers: {accept: "text/html"}});
        if (answer.action !== "fulfill") {
            throw new FakeError("error", `${NAME}: goto ${url}: its route answered ${answer.action}; a routed page must be fulfilled.`);
        }
        const headers = lowerHeaders(answer.headers);
        this.policy = headers["content-security-policy"] ? parsePolicy(headers["content-security-policy"]) : null;
        if (this.policy?.sandbox && !this.policy.sandbox.includes("allow-same-origin")) sandboxStorage(this.window);
        return answer.base64 !== undefined ? Buffer.from(answer.base64, "base64").toString("utf8") : answer.body;
    }

    // The document's origin as a request names it: "null" for an opaque one (a file page, a
    // sandboxed document without allow-same-origin).
    origin(window) {
        if (this.policy?.sandbox && !this.policy.sandbox.includes("allow-same-origin")) return "null";
        const origin = window.location.origin;
        return !origin || origin === "null" || window.location.protocol === "file:" ? "null" : origin;
    }

    // A request the page makes through happy-dom's fetch, as Chromium's network stack takes it: the
    // document's connect-src refuses it with a securitypolicyviolation event; a routed one is answered
    // by its route's handler, the answer held to the request's redirect mode and to CORS, whose
    // response headers the page reads only where safelisted or exposed; an aborted one fails.
    async intercept(request, window, redirects = 0) {
        const url = String(request.url);
        window = window || this.window;
        const navigation = url === String(window.location.href) && request.destination === "document";
        if (this.policy && !navigation && request.method !== "OPTIONS" && !this.policy.connects(url, window, this.origin(window))) {
            const document = window.document;
            // The violation is reported once the refused request has failed, as Chromium reports it.
            window.queueMicrotask(() => {
                const event = new window.Event("securitypolicyviolation", {bubbles: true, composed: true});
                Object.assign(event, {blockedURI: url, violatedDirective: "connect-src", effectiveDirective: "connect-src",
                    originalPolicy: this.policy.text, disposition: "enforce", documentURI: String(window.location.href)});
                document.dispatchEvent(event);
            });
            throw new window.TypeError("Failed to fetch: refused by the page's Content Security Policy (connect-src)");
        }
        this.request(request, window, true);
        const route = request.method === "OPTIONS" ? undefined : this.routeOf(url);
        if (!route) {
            this.refuse(url, window);
            return undefined;
        }
        const answer = await this.askHandler(route, {url, method: request.method, headers: this.sentHeaders(request, window, url)});
        if (answer.action === "abort") {
            this.event({type: "requestfailed", url});
            throw new window.TypeError(`net::ERR_FAILED: the route aborted ${url}`);
        }
        if (answer.action === "continue") {
            this.refuse(url, window);
            return undefined;
        }
        const headers = lowerHeaders(answer.headers);
        const status = answer.status ?? 200;
        if ([301, 302, 303, 307, 308].includes(status) && headers.location) {
            if (request.redirect === "error") throw new window.TypeError(`Failed to fetch: ${url} redirected, and the request's redirect mode is error`);
            if (request.redirect === "manual") throw new FakeError("unsupported", `${NAME}: a manual redirect is not one the fake follows (${NOTE}, The fake browser).`);
            if (redirects >= 20) throw new window.TypeError(`Failed to fetch: too many redirects at ${url}`);
            const next = new window.Request(new URL(headers.location, url).href, {method: status === 303 ? "GET" : request.method,
                headers: request.headers, credentials: request.credentials, mode: request.mode, redirect: request.redirect,
                referrerPolicy: request.referrerPolicy});
            return this.intercept(next, window, redirects + 1);
        }
        const origin = this.origin(window);
        let shown = headers;
        if (origin !== new URL(url).origin && request.mode === "cors") {
            const allowed = headers["access-control-allow-origin"];
            const credentialed = request.credentials === "include";
            if (!(allowed === origin || (allowed === "*" && !credentialed))) {
                throw new window.TypeError(`Failed to fetch: ${url} allows no CORS request from ${origin}`);
            }
            const exposed = new Set((headers["access-control-expose-headers"] || "").split(",").map((name) => name.trim().toLowerCase()).filter(Boolean));
            shown = Object.fromEntries(Object.entries(headers).filter(([name]) =>
                CORS_SAFELISTED.has(name) || exposed.has(name) || (exposed.has("*") && !credentialed)));
        }
        const body = [101, 204, 205, 304].includes(status) ? null
            : answer.base64 !== undefined ? Buffer.from(answer.base64, "base64") : answer.body;
        const response = new window.Response(body, {status, headers: shown});
        Object.defineProperty(response, "url", {configurable: true, value: url});
        Object.defineProperty(response, "redirected", {configurable: true, value: redirects > 0});
        return response;
    }

    // The headers Chromium sends with a request, in lower case, as Playwright's request.headers shows
    // them: the page's own, Origin on a cross-origin CORS request, Referer as the referrer policy
    // allows (strict-origin-when-cross-origin by default) and the context's cookies as the
    // request's credentials mode allows.
    sentHeaders(request, window, url) {
        const sent = {};
        for (const [name, value] of request.headers) sent[name.toLowerCase()] = value;
        const target = new URL(url);
        const origin = this.origin(window);
        const same = origin === target.origin;
        if (!same && request.mode === "cors") sent.origin = origin;
        const policy = request.referrerPolicy || "strict-origin-when-cross-origin";
        const here = new URL(String(window.location.href));
        if (policy !== "no-referrer" && ["http:", "https:"].includes(here.protocol) &&
                !(here.protocol === "https:" && target.protocol === "http:")) {
            here.hash = "";
            const full = ["unsafe-url", "no-referrer-when-downgrade"].includes(policy) ||
                (same && ["strict-origin-when-cross-origin", "origin-when-cross-origin", "same-origin"].includes(policy));
            if (full) sent.referer = here.href;
            else if (policy !== "same-origin") sent.referer = `${here.origin}/`;
        }
        const credentials = request.credentials || "same-origin";
        if (credentials === "include" || (credentials === "same-origin" && same)) {
            const cookies = this.cookies.filter((cookie) => cookie.host === target.hostname && target.pathname.startsWith(cookie.path));
            if (cookies.length) sent.cookie = cookies.map((cookie) => `${cookie.name}=${cookie.value}`).join("; ");
        }
        return sent;
    }

    // Refuses a request that leaves the machine, as test/network_guard.py refuses a socket.
    refuse(url, window) {
        const target = remote(url);
        if (!target) return;
        this.event({type: "network", host: target.host, port: target.port, url});
        throw new (window || this.window).TypeError(
            `${NAME}: the fake page requested ${url}, which leaves the machine; only a local server a test starts ` +
            `answers a fake page (${NOTE}, The fake browser).`);
    }

    close() {
        if (this.browser) {
            const browser = this.browser;
            this.saveStorage();
            this.browser = null;
            this.window = null;
            browser.close().catch(() => {});
        }
    }

    saveStorage() {
        const window = this.window;
        if (!window) return;
        const origin = storageOrigin(window.location.href);
        if (!origin) return;
        const read = (storage) => {
            const entries = {};
            for (let index = 0; index < storage.length; index += 1) entries[storage.key(index)] = storage.getItem(storage.key(index));
            return entries;
        };
        try {
            this.storage[origin] = {local: read(window.localStorage), session: read(window.sessionStorage)};
        } catch {
            // The viewer frame's replayed refusal: its storage keeps nothing.
        }
    }

    restoreStorage(window, url) {
        const saved = this.storage[storageOrigin(url)];
        if (!saved) return;
        for (const [key, value] of Object.entries(saved.local)) window.localStorage.setItem(key, value);
        for (const [key, value] of Object.entries(saved.session)) window.sessionStorage.setItem(key, value);
    }

    // Opens `url`; a file page shows `html` where it is given, in place of the file's own text.
    async open(url, timeout, html) {
        this.close();
        this.policy = null;
        const route = this.routeOf(url);
        const target = route ? null : remote(url);
        if (target) {
            this.event({type: "network", host: target.host, port: target.port, url});
            throw new FakeError("network", `${NAME}: goto ${url} leaves the machine; only a local server a test starts ` +
                `answers a fake page (${NOTE}, The fake browser).`);
        }
        // The URL the page was opened at, which a reopen of a replayed viewer frame opens again.
        this.address = url;
        this.clock = new Clock(this);
        this.locked = false;
        this.hovered = null;
        this.browser = new happyDom.Browser({settings: this.settings(), console: this.console()});
        const page = this.browser.newPage();
        this.happyPage = page;
        this.window = page.mainFrame.window;
        install(this.window, this);
        for (const script of this.initScripts) this.window.eval(script);
        if (url.startsWith("file:")) {
            try {
                html ??= fs.readFileSync(fileURLToPath(url), "utf8");
            } catch (error) {
                throw new FakeError("error", `${NAME}: goto ${url}: the file could not be read: ${error.message}.`);
            }
            // A replayed viewer frame has the address Chromium's had (about:srcdoc), not its file's.
            const frame = this.recording?.context?.frame === "viewer" ? this.recorded("viewer-frame") : undefined;
            page.url = frame?.["location.href"]?.returns || url;
            this.restoreStorage(this.window, url);
            page.content = html;
        } else if (route) {
            // A page a route serves: its answer is the document, and the Content Security Policy
            // its headers declare holds for it (routedDocument).
            page.url = url;
            const answer = await this.routedDocument(url, route);
            try {
                this.restoreStorage(this.window, url);
            } catch {
                // A sandboxed document's storage throws; it keeps nothing.
            }
            page.content = answer;
        } else if (url !== "about:blank") {
            page.url = url;
            this.restoreStorage(this.window, url);
            const response = await this.window.fetch(url);
            page.content = await response.text();
        }
        const loaded = await this.until(() => this.window.document.readyState === "complete", timeout);
        if (!loaded) throw new FakeError("timeout", `${NAME}: goto ${url}: the page did not load within ${timeout} ms of its clock.`);
    }

    // Lets the page run what is due now: its microtasks, its zero-delay tasks and the I/O it awaits.
    async settle() {
        for (let round = 0; round < TASKS_PER_INSTANT; round += 1) {
            await turns(2);
            for (let waited = 0; this.busy() && waited < BUSY_TURNS; waited += 1) await turns(1);
            const task = this.clock.next();
            if (this.locked || !task || task.at > this.clock.now) return;
            this.clock.run(task);
        }
    }

    busy() {
        if (this.pending > 0) return true;
        const manager = this.happyPage?.mainFrame?.[PropertySymbol.asyncTaskManager];
        return manager ? manager.getTaskCount() > 0 : false;
    }

    // Runs the page until `check` answers something truthy, which it returns, or until nothing is left
    // to run before `timeout` milliseconds of its clock have passed, when it returns null.
    async until(check, timeout) {
        const deadline = this.clock.now + timeout;
        for (;;) {
            await this.settle();
            if (this.locked) return null;
            const result = await check();
            if (result) return result;
            const task = this.clock.next();
            if (!task || task.at > deadline) return null;
            this.clock.run(task);
        }
    }

    // What passes between two requests: the page settles and one frame of its clock passes.
    async between() {
        await this.settle();
        await this.clock.advance(this.clock.now + FRAME_MS);
        await this.settle();
    }
}

function storageOrigin(url) {
    try {
        const parsed = new URL(url);
        if (parsed.protocol === "file:") return "file://";
        return ["http:", "https:"].includes(parsed.protocol) ? parsed.origin : "";
    } catch {
        return "";
    }
}

// The initial values of the computed properties the runtime reads, which happy-dom leaves empty
// where no rule sets them (the expectation cascade).
const INITIAL_VALUES = Object.fromEntries([
    ...["padding", "margin"].flatMap((box) => ["Top", "Right", "Bottom", "Left"].map((side) => [`${box}${side}`, "0px"])),
    ...["Top", "Right", "Bottom", "Left"].map((side) => [`border${side}Width`, "0px"]),
    ["visibility", "visible"], ["overflowX", "visible"], ["overflowY", "visible"], ["backgroundColor", "rgba(0, 0, 0, 0)"],
    ["transform", "none"], ["webkitTransform", "none"], ["WebkitTransform", "none"],
    // What a check of whether an element scrolls with its scrollers reads (control-coverage.js, linear).
    ["position", "static"], ["scale", "none"], ["rotate", "none"], ["zoom", "1"], ["contentVisibility", "visible"],
    ["offsetPath", "none"],
]);

// The fake's own reading of a computed style, which the page's `asked` does not list.
const OWN_STYLE = Symbol("ownStyle");
function ownStyle(window, element) {
    return (window[OWN_STYLE] || window.getComputedStyle).call(window, element);
}

// Whether the element takes part in layout: in the document, and neither it nor an ancestor has a
// computed display of `none` (as `[hidden]` and a closed popover have by the user-agent rules above).
function rendered(window, element) {
    if (!element || !element.isConnected) return false;
    for (let current = element; current && current.nodeType === 1; current = current.parentElement) {
        if (ownStyle(window, current).display === "none") return false;
    }
    return true;
}

// innerText as the HTML standard's rendered text collection steps give it, as Chromium does: happy-dom
// 21 breaks the line only before a block or flex child, joins table cells with nothing, keeps a line break of the source and none of a `<br>`, and
// collapses no white space. A table cell ends in a tab and a table row in a line break, a block ends
// in a line break and a paragraph in two, white space collapses as the element's `white-space` says,
// and an element that is not rendered, or a closed details' content, gives nothing. Its element
// classes are shared by every window, so the getter is patched once.
const HTMLElementClass = require(path.join(HAPPY_DOM, "lib", "nodes", "html-element", "HTMLElement.js")).default;
const innerTextOf = Object.getOwnPropertyDescriptor(HTMLElementClass.prototype, "innerText");
const NOT_RENDERED = new Set(["script", "style", "template", "head", "title", "meta", "link", "noscript", "svg"]);
const BLOCK_LEVEL = new Set(["block", "flow-root", "flex", "grid", "table", "list-item", "table-caption", "-webkit-box"]);
// Preserved white space while the collapsible white space around the line breaks is removed.
const KEPT = {" ": "\uE000", "\t": "\uE001", "\n": "\uE002"};
// Where a line ends without a line break of its own: a hidden block's edge.
const LINE_END = "\uE003";
function renderedText(window, root) {
    const items = [];
    // Nothing changes while the text is collected, so each element's style is computed once.
    const styles = new Map();
    const style = (element) => {
        if (!styles.has(element)) styles.set(element, ownStyle(window, element));
        return styles.get(element);
    };
    const lastRows = new Map();
    const lastRow = (table) => {
        if (!lastRows.has(table)) {
            lastRows.set(table, [...table.querySelectorAll("tr")].filter((row) => row.closest("table") === table &&
                style(row).display === "table-row").at(-1));
        }
        return lastRows.get(table);
    };
    const transform = (text, how) => how === "uppercase" ? text.toUpperCase() : how === "lowercase" ? text.toLowerCase()
        : how === "capitalize" ? text.replace(/(^|\s)(\S)/g, (_, space, letter) => space + letter.toUpperCase()) : text;
    const collect = (node) => {
        const details = node.parentElement;
        if (details?.localName === "details" && !details.hasAttribute("open") &&
            [...details.children].find((child) => child.localName === "summary") !== node) return;
        if (node.nodeType === 3) {
            const parent = node.parentElement;
            const computed = parent ? style(parent) : null;
            if (computed && computed.visibility && computed.visibility !== "visible") return;
            const space = computed?.whiteSpace || "normal";
            let text = node.data;
            if (["pre", "pre-wrap", "break-spaces"].includes(space)) text = text.replace(/[ \t\n]/g, (character) => KEPT[character]);
            else if (space === "pre-line") text = text.replace(/[ \t]*\n[ \t]*/g, KEPT["\n"]).replace(/[ \t\r]+/g, " ");
            else text = text.replace(/[ \t\n\r\f]+/g, " ");
            items.push(transform(text, computed?.textTransform));
            return;
        }
        if (node.nodeType !== 1 || NOT_RENDERED.has(node.localName)) return;
        const computed = style(node);
        if (computed.display === "none") return;
        // A hidden element gives no line break of its own, but its box still ends the line before it.
        if (computed.visibility && computed.visibility !== "visible") {
            const edge = BLOCK_LEVEL.has(computed.display) ? [0] : [];
            items.push(...edge);
            for (const child of node.childNodes) collect(child);
            items.push(...edge);
            return;
        }
        if (node.localName === "br") {
            items.push(KEPT["\n"]);
            return;
        }
        const paragraph = node.localName === "p";
        const block = BLOCK_LEVEL.has(computed.display);
        if (paragraph) items.push(2);
        else if (block) items.push(1);
        for (const child of node.childNodes) collect(child);
        const next = (element) => {
            for (let sibling = element.nextElementSibling; sibling; sibling = sibling.nextElementSibling) {
                if (style(sibling).display !== "none") return sibling;
            }
            return null;
        };
        const following = computed.display === "table-cell" ? next(node) : null;
        if (following && style(following).display === "table-cell") items.push("\t");
        if (computed.display === "table-row") {
            const table = node.closest("table");
            if (!table || lastRow(table) !== node) items.push(KEPT["\n"]);
        }
        if (paragraph) items.push(2);
        else if (block) items.push(1);
    };
    for (const child of root.childNodes) collect(child);
    while (typeof items[0] === "number") items.shift();
    while (typeof items.at(-1) === "number") items.pop();
    let text = "";
    for (let index = 0; index < items.length; index += 1) {
        if (typeof items[index] !== "number") {
            text += items[index];
            continue;
        }
        let count = 0;
        for (; typeof items[index] === "number"; index += 1) count = Math.max(count, items[index]);
        index -= 1;
        text += count ? KEPT["\n"].repeat(count) : LINE_END;
    }
    // Collapsible spaces: one between words, none at the start or end of a line or around a tab.
    text = text.replace(/ {2,}/g, " ").replace(/ *([\t\uE002\uE003]) */g, (_, mark) => mark).replace(/^ +| +$/g, "");
    return text.replace(/\uE003/g, "").replace(/\uE000/g, " ").replace(/\uE001/g, "\t").replace(/\uE002/g, "\n");
}
Object.defineProperty(HTMLElementClass.prototype, "innerText", {
    configurable: true,
    enumerable: innerTextOf.enumerable,
    get() {
        const window = this[PropertySymbol.window];
        if (!this.isConnected || !windowPages.has(window)) return innerTextOf.get.call(this);
        if (!rendered(window, this)) return this.textContent;
        return renderedText(window, this);
    },
    set: innerTextOf.set,
});

// A compression stream class whose streams keep the page busy (FakePage.busy) until they end.
function tracked(Stream, page) {
    return class {
        constructor(format) {
            const inner = new Stream(format);
            let open = true;
            page.pending += 1;
            const end = () => {
                if (open) {
                    open = false;
                    page.pending -= 1;
                }
            };
            const tap = new TransformStream({
                transform(chunk, controller) { controller.enqueue(chunk); },
                flush() { end(); },
                cancel() { end(); },
            });
            inner.readable.pipeTo(tap.writable).catch(end);
            this.readable = tap.readable;
            this.writable = inner.writable;
        }
    };
}

function closedPopover(element) {
    return element && element.nodeType === 1 && element.hasAttribute("popover") && !openPopovers.has(element);
}

// The stand-ins and the door's default answers, installed in a page before its first script.
// happy-dom's classes, and so their prototypes, are shared by every window of this process: a
// stand-in on a prototype finds the page of the element it is called on, not the page that
// installed it last.
const WINDOW_PAGES = new WeakMap();
function elementPage(element, fallback) {
    return WINDOW_PAGES.get(element?.ownerDocument?.defaultView) || fallback;
}
// happy-dom's own property of a shared prototype, before any stand-in replaced it: a stand-in wraps
// this, never an earlier page's stand-in, which would keep that page alive.
const OWN = new WeakMap();
function own(prototype, name) {
    if (!OWN.has(prototype)) OWN.set(prototype, new Map());
    const known = OWN.get(prototype);
    if (!known.has(name)) {
        let descriptor;
        for (let each = prototype; each && !descriptor; each = Object.getPrototypeOf(each)) {
            descriptor = Object.getOwnPropertyDescriptor(each, name);
        }
        known.set(name, descriptor);
    }
    return known.get(name);
}
// The names a shared prototype already has the one stand-in of.
const INSTALLED = Symbol("installed once");

function install(window, page) {
    WINDOW_PAGES.set(window, page);
    const clock = page.clock;
    const timers = {
        setTimeout: (handler, delay, ...args) => clock.add(handler, delay, args, false),
        clearTimeout: (id) => clock.clear(id),
        setInterval: (handler, delay, ...args) => clock.add(handler, delay, args, true),
        clearInterval: (id) => clock.clear(id),
        requestAnimationFrame: (callback) => clock.frame(callback),
        cancelAnimationFrame: (id) => clock.clear(id),
        requestIdleCallback: (callback) => clock.add(callback, 0, [{didTimeout: false, timeRemaining: () => 50}], false),
        cancelIdleCallback: (id) => clock.clear(id),
    };
    for (const [name, value] of Object.entries(timers)) {
        Object.defineProperty(window, name, {value, writable: true, configurable: true});
    }
    // A message posted on a MessageChannel's port is a task of the page's clock at its current
    // instant, delivered to the other port, as a browser queues it; happy-dom has no MessageChannel.
    class MessagePort {
        constructor() {
            this.other = null;
            this.onmessage = null;
            this.listeners = new Set();
        }

        postMessage(data) {
            const target = this.other;
            clock.add(() => {
                if (target.closed) return;
                const event = new window.MessageEvent("message", {data});
                if (typeof target.onmessage === "function") target.onmessage.call(target, event);
                for (const listener of target.listeners) listener.call(target, event);
            }, 0, [], false);
        }

        addEventListener(type, listener) { if (type === "message") this.listeners.add(listener); }
        removeEventListener(type, listener) { this.listeners.delete(listener); }
        start() {}
        close() { this.closed = true; }
    }
    class MessageChannel {
        constructor() {
            this.port1 = new MessagePort();
            this.port2 = new MessagePort();
            this.port1.other = this.port2;
            this.port2.other = this.port1;
        }
    }
    Object.defineProperty(window, "MessageChannel", {value: MessageChannel, writable: true, configurable: true});
    Object.defineProperty(window, "MessagePort", {value: MessagePort, writable: true, configurable: true});
    // An uncaught error is the page error Playwright reports, not a console message as well.
    window[PropertySymbol.dispatchError] = (error) => {
        const message = error && error.message !== undefined ? String(error.message) : String(error);
        window.dispatchEvent(new window.ErrorEvent("error", {message, error, cancelable: true}));
    };
    // A fragment navigation fires popstate and then hashchange, as Chromium fires them; happy-dom
    // fires only hashchange. The runtime opens a chapter on popstate. history.pushState and
    // replaceState fire neither in Chromium, where happy-dom 21 fires hashchange for them too: the
    // hashchange of a URL the page wrote into its history is stopped, so the runtime does not open
    // the chapter it just opened a second time (which rendered it anew, dropping its search marks).
    const written = [];
    for (const name of ["pushState", "replaceState"]) {
        const real = window.history[name];
        window.history[name] = function (state, title, url) {
            if (url !== undefined && url !== null) written.push(new window.URL(String(url), window.location.href).href);
            return real.call(this, state, title, url);
        };
    }
    window.addEventListener("hashchange", (event) => {
        const index = written.indexOf(event.newURL);
        if (index >= 0) {
            written.splice(0, index + 1);
            event.stopImmediatePropagation();
            return;
        }
        window.dispatchEvent(new window.PopStateEvent("popstate", {state: window.history.state}));
    }, true);
    window.addEventListener("error", (event) => {
        if (event.target !== window) return;
        const error = event.error;
        page.event({type: "pageerror", name: error?.name || "Error",
            message: error?.message !== undefined ? String(error.message) : String(event.message),
            stack: error?.stack ? String(error.stack) : ""});
    });

    // Node's compression streams and Node's crypto, whose work runs on Node's thread pool: the page
    // counts as busy until each stream ends and each digest resolves. And a structured clone and
    // Option in the page's own realm.
    window.CompressionStream = tracked(globalThis.CompressionStream, page);
    window.DecompressionStream = tracked(globalThis.DecompressionStream, page);
    const subtle = globalThis.crypto.subtle;
    Object.defineProperty(window, "crypto", {configurable: true, value: {
        getRandomValues: (array) => globalThis.crypto.getRandomValues(array),
        randomUUID: () => globalThis.crypto.randomUUID(),
        subtle: new Proxy(subtle, {get: (target, name) => typeof target[name] === "function"
            ? (...args) => page.track(target[name](...args)) : target[name]}),
    }});
    window.structuredClone = window.eval(`(${structuredCloneStandIn.toString()})`);
    // happy-dom's TextEncoder is Node's, whose bytes are Node's Uint8Array: the runtime's
    // `bytes instanceof Uint8Array` refused them. The stand-in encodes with Node's and hands the
    // bytes over as the page's own Uint8Array, as Chromium does.
    const encoder = new globalThis.TextEncoder();
    window.TextEncoder = window.eval(`(encode, encodeInto) => class TextEncoder {
        get encoding() { return "utf-8"; }
        encode(text = "") { return new Uint8Array(encode(String(text))); }
        encodeInto(text, target) { return encodeInto(String(text), target); }
    }`)((text) => encoder.encode(text), (text, target) => encoder.encodeInto(text, target));
    // happy-dom's DOMException derives from Node's Error, not the page's: the runtime's `error
    // instanceof Error` refused a DOMException the page made, where Chromium's is an Error. The
    // page's Error counts the page's DOMException as its own.
    const PageError = window.Error;
    const ownInstance = Function.prototype[Symbol.hasInstance];
    Object.defineProperty(PageError, Symbol.hasInstance, {configurable: true,
        value: (value) => ownInstance.call(PageError, value) || value instanceof window.DOMException});
    // The CSS Custom Highlight API, which happy-dom 21 lacks: a Highlight is a set of ranges, and
    // CSS.highlights the page's map of them by name, as Chromium's HighlightRegistry is maplike.
    // Nothing is painted; a test reads the registry.
    window.Highlight = window.eval(`(class Highlight extends Set {
        constructor(...ranges) { super(ranges); this.priority = 0; this.type = "highlight"; }
    })`);
    // happy-dom's CSS is a getter that makes a new object on every read, so the page's CSS is one.
    window.eval(`(() => {
        const css = globalThis.CSS || {};
        if (!css.highlights) Object.defineProperty(css, "highlights", {configurable: true, value: new Map()});
        Object.defineProperty(globalThis, "CSS", {configurable: true, writable: true, value: css});
    })()`);
    window.Option = window.eval(`(function Option(text, value, defaultSelected, selected) {
        const option = document.createElement("option");
        if (text !== undefined) option.textContent = String(text);
        if (value !== undefined) option.value = String(value);
        if (defaultSelected) option.setAttribute("selected", "");
        if (selected || defaultSelected) option.selected = true;
        return option;
    })`);

    windowPages.set(window, page);

    // print fires beforeprint and afterprint, as Chromium's returns at once in a test run. Nothing is
    // laid out for print, so no print media is applied in between: print layout and the printed PDF
    // are recorded answers (browser-door.md); emulate_media("print") gives print media.
    window.print = () => {
        window.dispatchEvent(new window.Event("beforeprint"));
        window.dispatchEvent(new window.Event("afterprint"));
    };

    // A modal dialog is reported to the test as a `dialog` event and dismissed at once, as Playwright
    // dismisses one: alert returns nothing, confirm false and prompt null.
    for (const [type, dismissed] of [["alert", undefined], ["confirm", false], ["prompt", null]]) {
        window[type] = (message = "") => {
            page.event({type: "dialog", kind: type, message: String(message)});
            return dismissed;
        };
    }

    // The canvas text measure: a 2D context whose measureText is the recorded width, else the default.
    window.HTMLCanvasElement.prototype.getContext = function (type) {
        if (type !== "2d") return null;
        const canvas = this;
        const context = {
            canvas, font: "10px sans-serif",
            measureText(text) {
                const key = `${context.font}|${text}`;
                page.ask("text-width", key);
                const recorded = page.recorded("text-width", key);
                const width = recorded ?? String(text).length * CHARACTER_WIDTH;
                if (recorded === undefined) page.gave("measureText", null, `${width}`);
                return {width, actualBoundingBoxLeft: 0, actualBoundingBoxRight: width,
                    actualBoundingBoxAscent: 8, actualBoundingBoxDescent: 2, fontBoundingBoxAscent: 8,
                    fontBoundingBoxDescent: 2};
            },
        };
        return new Proxy(context, {get: (target, name) => name in target ? target[name] : () => undefined});
    };

    installPopovers(window, page);
    installFocus(window);
    installUserActivation(window);
    installLayout(window, page);
    installRecorded(window, page);
    installNetwork(window, page);
}

// `navigator.userActivation` (happy-dom 21 has none): the page has been active once the reader
// pressed a pointer or a key in it, as in Chromium; the fake's input marks it (Input, activated).
function installUserActivation(window) {
    const activation = {hasBeenActive: false, isActive: false};
    Object.defineProperty(window.navigator, "userActivation", {configurable: true, get: () => activation});
}

// What the page asks that the recorder measures, and the supplied answers that are not layout: the
// computed styles and media queries the page reads (listed, never replayed: happy-dom computes
// them), decoded image sizes, `document.fonts`, where `scrollIntoView` scrolls to, and the viewer
// frame's refusals (browser-door.md, Recording and replay).
function installRecorded(window, page) {
    const getComputedStyle = window.getComputedStyle;
    window[OWN_STYLE] = getComputedStyle;
    // Each property the page reads of an element's computed style is listed as `<key>|<property>`;
    // one no rule sets has its initial value, where happy-dom leaves it empty.
    window.getComputedStyle = function (element, pseudo) {
        const style = getComputedStyle.call(window, element, pseudo);
        if (!element || element.nodeType !== 1 || pseudo) return style;
        const key = doorKey(element);
        const initial = (property, value) => value === "" && INITIAL_VALUES[property] !== undefined ? INITIAL_VALUES[property] : value;
        // An auto or percentage width or height resolves, as in Chromium, to the used size: the
        // recorded border box's, less its paddings and borders where its box-sizing is content-box;
        // where no box is recorded it stays as happy-dom computes it.
        const used = (camel, value) => {
            if ((camel !== "width" && camel !== "height") || (value !== "" && value !== "auto" && !/%$/.test(value))) return null;
            // The box it resolves from is listed, so the recorder records it at every step that reads it.
            page.ask("box", key);
            // Chromium's own answer where the recording holds it (Plotly reads its chart's width so).
            const answered = page.recorded("cascade", `${key}|${camel}`);
            if (typeof answered === "string" && answered) return answered;
            const recorded = page.recorded("box", key);
            if (!recorded) return null;
            const sides = camel === "width" ? ["Left", "Right"] : ["Top", "Bottom"];
            const inner = style.boxSizing === "border-box" ? 0 : sides.reduce((sum, side) =>
                sum + (parseFloat(style[`padding${side}`]) || 0) + (parseFloat(style[`border${side}Width`]) || 0), 0);
            return `${recorded.border[camel === "width" ? 2 : 3] - inner}px`;
        };
        return new Proxy(style, {get(target, name) {
            if (name === "getPropertyValue") {
                return (property) => {
                    page.ask("cascade", `${key}|${property}`);
                    const camel = String(property).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase());
                    if (PHYSICAL[camel]) return initial(PHYSICAL[camel], target[PHYSICAL[camel]]);
                    if (LOGICAL_PAIRS[camel]) return logicalPair(target, camel);
                    if (camel === "font") return computedFont(window, element, target);
                    if (camel === "lineHeight") return computedLineHeight(window, element, target);
                    if (camel === "fontSize" && fakeFontSize(window, element) !== null) return lengthText(fontSizeOf(window, element));
                    if (camel === "fontWeight") return FONT_WEIGHTS[target.fontWeight] || target.fontWeight;
                    const value = target.getPropertyValue(property);
                    const size = used(camel, value);
                    if (size !== null) return size;
                    return initial(camel, String(property).startsWith("--") ? value : resolvedValue(value));
                };
            }
            const value = resolvedValue(typeof name === "string" && PHYSICAL[name] ? target[PHYSICAL[name]] : target[name]);
            if (typeof value === "function") return value.bind(target);
            if (typeof name === "string" && /^[a-z]/i.test(name) && name !== "length") {
                page.ask("cascade", `${key}|${name}`);
                if (name === "font") return computedFont(window, element, target);
                if (name === "lineHeight") return computedLineHeight(window, element, target);
                if (name === "fontSize" && fakeFontSize(window, element) !== null) return lengthText(fontSizeOf(window, element));
                if (name === "fontWeight") return FONT_WEIGHTS[value] || value;
                if (LOGICAL_PAIRS[name]) return logicalPair(target, name);
                const size = used(name, value);
                if (size !== null) return size;
                return initial(PHYSICAL[name] || name, value);
            }
            return value;
        }});
    };
    const matchMedia = window.matchMedia;
    window.matchMedia = function (query) {
        page.ask("media", String(query));
        return matchMedia.call(window, query);
    };
    for (const [name, side] of [["naturalWidth", 0], ["naturalHeight", 1]]) {
        Object.defineProperty(window.HTMLImageElement.prototype, name, {configurable: true, get() {
            const key = doorKey(this);
            page.ask("image-size", key);
            const recorded = page.recorded("image-size", key);
            if (recorded) return recorded[side];
            const decoded = decodedSize(this.getAttribute("src") ? this.src : "");
            if (decoded) return decoded[side];
            page.gave(name, this, "0");
            return 0;
        }});
    }
    // Installed once over happy-dom's own (OWN): a stand-in that wrapped the one before it kept every
    // earlier page, its window and its DOM alive through the chain (browser-door.md, The fake browser).
    const scrollIntoView = own(window.Element.prototype, "scrollIntoView").value;
    window.Element.prototype.scrollIntoView = function (...args) {
        const page = elementPage(this);
        if (!page) return scrollIntoView.apply(this, args);
        const window = page.window;
        const key = doorKey(this);
        page.ask("scroll-into-view", key);
        if (scrollIntoView) scrollIntoView.apply(this, args);
        const recorded = page.recorded("scroll-into-view", key);
        const scroller = window.document.scrollingElement || window.document.documentElement;
        if (recorded && scroller) scroller.scrollTop = recorded.scrollTop;
        for (const [scrollerKey, [top, left]] of Object.entries(page.scrolled(key) || {})) {
            const element = doorElement(scrollerKey, window.document);
            if (element) Object.assign(element, {scrollTop: top, scrollLeft: left});
        }
        page.epoch = key;
        page.epochs.add(key);
    };
    const fonts = page.recorded("fonts");
    if (fonts) {
        const set = {
            status: fonts.status, size: 0,
            check: () => true, load: () => Promise.resolve([]), forEach() {}, addEventListener() {},
            removeEventListener() {}, [Symbol.iterator]: function* () {},
        };
        set.ready = Promise.resolve(set);
        Object.defineProperty(window.document, "fonts", {configurable: true, get: () => set});
    }
    if (page.recording?.context?.frame === "viewer") refuse(window, page.recorded("viewer-frame") || {});
}

// What the viewer frame's probe records for `window.top` and `window.parent` where they are another
// window than the frame's own: Chromium's cross-origin host page.
const ANOTHER_WINDOW = "another window";

// The viewer frame's refusals as Chromium gave them (the expectation viewer-frame): each call path,
// `window.open()` for a method and `window.localStorage` for a property, throws, returns or rejects
// as recorded, and fires the events recorded with it. A window recorded as another window is a
// stand-in for the host page, which the frame may not look into. A method whose API happy-dom lacks
// gets that API where Chromium answered it something (`document.featurePolicy`), as the document's
// own property, since happy-dom's document does not inherit from the page's `Document.prototype`;
// one Chromium answered nothing (null) stays absent.
function refuse(window, refusals) {
    const host = Object.assign(Object.create(null), {closed: false, length: 0, postMessage() {}});
    for (const name of ["top", "parent", "self", "window", "frames"]) {
        Object.defineProperty(host, name, {get: () => host});
    }
    Object.freeze(host);
    for (const [path, outcome] of Object.entries(refusals)) {
        // The frame's address is the page's own, which open gives it.
        if (path.startsWith("location.")) continue;
        const method = path.endsWith("()");
        const names = path.replace(/\(\)$/, "").split(".");
        const parts = names[0] === "window" ? names.slice(1) : names;
        let owner = window;
        for (const name of parts.slice(0, -1)) {
            if (owner?.[name] === undefined && method && outcome.returns !== null && owner === window.document) {
                const api = {};
                Object.defineProperty(window.document, name, {configurable: true, get: () => api});
            }
            owner = owner?.[name];
        }
        if (!owner) continue;
        const refusal = (name) => new window.DOMException(
            `${path} is refused in the viewer frame, as the recorded Chromium refused it (${NOTE}).`, name);
        const act = () => {
            for (const type of outcome.fires || []) window.dispatchEvent(new window.Event(type));
            if (outcome.throws) throw refusal(outcome.throws);
            if (outcome.rejects) return Promise.reject(refusal(outcome.rejects));
            if (Object.prototype.hasOwnProperty.call(outcome, "resolves")) return Promise.resolve(outcome.resolves);
            if (outcome.returns === ANOTHER_WINDOW) return host;
            return outcome.returns ?? (method ? undefined : null);
        };
        const last = parts[parts.length - 1];
        const descriptor = method ? {configurable: true, writable: true, value: () => act()}
            : {configurable: true, get: act, set() { if (outcome.throws) throw refusal(outcome.throws); }};
        // A property of the window is defined on the page's own global: a getter that throws on the
        // window object outside it reads as undefined inside the page.
        if (owner === window) window.eval("(name, descriptor) => Object.defineProperty(globalThis, name, descriptor)")(last, descriptor);
        else Object.defineProperty(owner, last, descriptor);
    }
}

// Focus as Chromium moves it (the expectation focus): focus() on an element that cannot take focus
// does nothing, and a dialog that opens focuses its first focusable descendant and, as it closes,
// gives focus back to the element that had it.
function installFocus(window) {
    // Installed once over happy-dom's own (own): happy-dom's prototypes are shared by every window of
    // this process, and a stand-in that wrapped the one before it kept every earlier window alive.
    const prototype = window.HTMLElement.prototype;
    if (prototype[INSTALLED]?.has("focus")) return;
    (prototype[INSTALLED] ??= new Set()).add("focus");
    const focus = own(prototype, "focus").value;
    const windowOf = (element) => element.ownerDocument?.defaultView || window;
    const focusable = (element) => element.isConnected && element.matches(FOCUSABLE) && !element.disabled &&
        !(element.localName === "input" && element.type === "hidden") && rendered(windowOf(element), element);
    // The modal dialogs open now in each document, the last the topmost: outside it the document is
    // inert, as Chromium makes it, so focus() of an element outside it does nothing.
    const MODALS = new WeakMap();
    const modalsOf = (element) => {
        const document = element.ownerDocument;
        if (!MODALS.has(document)) MODALS.set(document, []);
        return MODALS.get(document);
    };
    const topModal = (element) => {
        const modals = modalsOf(element);
        while (modals.length && !(modals[modals.length - 1].open && modals[modals.length - 1].isConnected)) modals.pop();
        return modals[modals.length - 1];
    };
    prototype.focus = function (...args) {
        const modal = topModal(this);
        if (focusable(this) && (!modal || modal.contains(this))) focus.apply(this, args);
    };
    const dialog = window.HTMLDialogElement?.prototype;
    if (!dialog) return;
    const before = new WeakMap();
    for (const name of ["show", "showModal"]) {
        const open = own(dialog, name).value;
        dialog[name] = function (...args) {
            const wasOpen = this.open;
            before.set(this, this.ownerDocument.activeElement);
            const result = open.apply(this, args);
            if (!wasOpen && name === "showModal") modalsOf(this).push(this);
            if (!wasOpen) {
                const first = [...this.querySelectorAll("*")].find(focusable);
                if (first) first.focus();
            }
            return result;
        };
    }
    const close = own(dialog, "close").value;
    dialog.close = function (...args) {
        const wasOpen = this.open;
        const result = close.apply(this, args);
        const modals = modalsOf(this);
        const at = modals.indexOf(this);
        if (at >= 0) modals.splice(at, 1);
        const previous = before.get(this);
        if (wasOpen && previous && previous.isConnected && previous !== this.ownerDocument.body) previous.focus();
        return result;
    };
}

function installPopovers(window, page) {
    const prototype = window.HTMLElement.prototype;
    Object.defineProperty(prototype, CLOSED_POPOVER, {configurable: true, enumerable: false,
        get() { return closedPopover(this); }});
    // A popover's state is no attribute, so happy-dom's caches of its styles and matches are cleared by hand.
    const restyle = (element) => {
        for (const each of [element, ...element.querySelectorAll("*")]) each[PropertySymbol.clearCache]();
    };
    const toggle = (element, from, to) => {
        restyle(element);
        const event = new window.Event("toggle");
        Object.assign(event, {oldState: from, newState: to});
        page.clock.add(() => element.dispatchEvent(event), 0, [], false);
    };
    const hide = (element) => {
        if (!openPopovers.has(element)) return;
        openPopovers.delete(element);
        changed(element);
        toggle(element, "open", "closed");
    };
    Object.defineProperty(prototype, "popover", {
        configurable: true,
        get() { return this.hasAttribute("popover") ? (this.getAttribute("popover") || "auto") : null; },
        set(value) { if (value === null) this.removeAttribute("popover"); else this.setAttribute("popover", value); },
    });
    prototype.showPopover = function () {
        if (!this.hasAttribute("popover")) {
            throw new window.DOMException("Not supported on elements that do not have a valid value for the 'popover' attribute.", "NotSupportedError");
        }
        if (openPopovers.has(this)) return;
        if (this.popover === "auto") {
            for (const other of window.document.querySelectorAll("[popover]")) {
                if (other !== this && other.popover === "auto" && !other.contains(this)) hide(other);
            }
        }
        openPopovers.add(this);
        changed(this);
        toggle(this, "closed", "open");
    };
    prototype.hidePopover = function () { hide(this); };
    prototype.togglePopover = function (force) {
        const open = force === undefined ? !openPopovers.has(this) : Boolean(force);
        if (open) this.showPopover(); else this.hidePopover();
        return open;
    };
    // Light dismiss of `auto` popovers: Escape, and a pointerdown outside them. The listeners are the
    // window's: writing the page's content removes the document's own.
    window.addEventListener("keydown", (event) => {
        if (event.key !== "Escape") return;
        const open = [...window.document.querySelectorAll("[popover]")].filter((each) => each.popover === "auto" && openPopovers.has(each));
        if (open.length) hide(open[open.length - 1]);
    }, true);
    window.addEventListener("pointerdown", (event) => {
        for (const each of window.document.querySelectorAll("[popover]")) {
            if (each.popover === "auto" && openPopovers.has(each) && !each.contains(event.target)) hide(each);
        }
    }, true);
}

// Layout: the recorded answers of the latest step reached, else the door's defaults
// (browser-door.md, Recording and replay).
function installLayout(window, page) {
    // Setting a scroll position that changes it fires the element's `scroll` event a frame later, at
    // most once a frame, as Chromium does (happy-dom 21 fires none); the document's goes to the window.
    // Within a step that recorded Chromium's scroll offsets in the order the page read them
    // (`scroll-sequence`), a read answers the next of them. Both are one stand-in over happy-dom's
    // own, installed once and answering from the element's page.
    page.scrollPending = new Set();
    for (const [name, side] of [["scrollTop", "top"], ["scrollLeft", "left"]]) {
        const native = own(window.Element.prototype, name);
        if (!native?.set || window.Element.prototype[INSTALLED]?.has(name)) continue;
        (window.Element.prototype[INSTALLED] ??= new Set()).add(name);
        Object.defineProperty(window.Element.prototype, name, {configurable: true, get() {
            const owner = elementPage(this);
            const next = owner?.recordedAt("scroll-sequence") ? owner.next("scroll-sequence", `${doorKey(this)}|${side}`) : undefined;
            return next !== undefined ? next : native.get.call(this);
        }, set(value) {
            const before = native.get.call(this);
            native.set.call(this, value);
            const owner = elementPage(this);
            if (!owner || native.get.call(this) === before || owner.scrollPending.has(this)) return;
            owner.scrollPending.add(this);
            owner.clock.frame(() => {
                owner.scrollPending.delete(this);
                const window = owner.window;
                const root = this === window.document.scrollingElement || this === window.document.documentElement;
                (root ? window.document : this).dispatchEvent(new window.Event("scroll", {bubbles: root}));
            });
        }});
    }
    const sharesSheet = (chapter) => {
        const tried = [...chapter.parentElement.children].map((each) => each.dataset.sharedChapter);
        return (page.recording?.sharedSheets || []).some((names) => tried.every((name, index) => names[index] === name));
    };
    // The root element's box is the viewport, the window's inner size, which happy-dom knows.
    const measure = (element) => element === window.document.documentElement
        ? {x: 0, y: 0, width: page.viewport[0], height: page.viewport[1]}
        : !rendered(window, element) ? {x: 0, y: 0, width: 0, height: 0}
        : element.matches(PAPER_SELECTOR) ? {x: 0, y: 0, ...PAPER}
            : element.matches(MEASURED_SELECTOR) || element.matches(TRIED_CHAPTER_SELECTOR) && !sharesSheet(element) ? {x: 0, y: 0, width: 0, height: 0} : {x: 0, y: 0, ...BOX};
    const fromRecording = (element) => {
        const recorded = page.recorded("box", doorKey(element));
        if (!recorded) return null;
        const [x, y, width, height] = recorded.border;
        return {x, y, width, height};
    };
    // `call` is the runtime's call, listed for the recorder; the fake's own hit test lists nothing.
    const box = (element, call) => {
        const key = doorKey(element);
        if (call !== "elementFromPoint") page.ask("box", key);
        const next = call === "getBoundingClientRect" ? page.nextBox(key) : undefined;
        if (next) return {x: next[0], y: next[1], width: next[2], height: next[3]};
        const recorded = fromRecording(element);
        if (recorded) return recorded;
        const answer = measure(element);
        if (element !== window.document.documentElement) {
            page.gave(call, element, answer.width ? `${answer.width}x${answer.height}` : "empty");
        }
        return answer;
    };
    const rect = ({x, y, width, height}) => new window.DOMRect(x, y, width, height);
    const prototypes = [window.Element.prototype, window.HTMLElement.prototype];
    window.Element.prototype.getBoundingClientRect = function () { return rect(box(this, "getBoundingClientRect")); };
    window.Element.prototype.getClientRects = function () {
        const next = page.next("rects-sequence", doorKey(this));
        if (next) return next.map(([x, y, width, height]) => rect({x, y, width, height}));
        const answer = box(this, "getClientRects");
        const recorded = page.recorded("box", doorKey(this));
        if (recorded) return recorded.rects.map(([x, y, width, height]) => rect({x, y, width, height}));
        return answer.width || answer.height ? [rect(answer)] : [];
    };
    if (window.HTMLElement.prototype.hasOwnProperty("getBoundingClientRect")) {
        window.HTMLElement.prototype.getBoundingClientRect = window.Element.prototype.getBoundingClientRect;
        window.HTMLElement.prototype.getClientRects = window.Element.prototype.getClientRects;
    }
    const sizes = {
        clientWidth: "width", clientHeight: "height", offsetWidth: "width", offsetHeight: "height",
        scrollWidth: "width", scrollHeight: "height",
    };
    const recordedSize = (element, name) => {
        const key = doorKey(element);
        // Within a step that recorded each size the page read in order (`sizes-sequence`), the next.
        const owner = elementPage(element, page);
        const next = owner.recordedAt("sizes-sequence") ? owner.next("sizes-sequence", `${key}|${name}`) : undefined;
        if (next !== undefined) return next;
        page.ask("sizes", key);
        const within = page.nextSize(key, name);
        if (within !== undefined) return within;
        const recorded = page.recorded("sizes", key);
        return recorded && Object.prototype.hasOwnProperty.call(recorded, name) ? recorded[name] : undefined;
    };
    for (const [name, side] of Object.entries(sizes)) {
        for (const prototype of prototypes) {
            Object.defineProperty(prototype, name, {configurable: true, get() {
                const recorded = recordedSize(this, name);
                if (recorded !== undefined) return recorded;
                const value = measure(this)[side];
                if (this !== window.document.documentElement) page.gave(name, this, String(value));
                return value;
            }});
        }
    }
    for (const name of ["offsetLeft", "offsetTop", "clientLeft", "clientTop"]) {
        for (const prototype of prototypes) {
            Object.defineProperty(prototype, name, {configurable: true, get() { return recordedSize(this, name) ?? 0; }});
        }
    }
    // The window's inner size, where the latest step reached recorded it, else the viewport's.
    for (const [index, name] of ["innerWidth", "innerHeight"].entries()) {
        Object.defineProperty(window, name, {configurable: true,
            get: () => page.recorded("sizes", "window")?.[name] ?? page.viewport[index]});
    }
    // Pointer capture (happy-dom 21 has none): the element that captures the pointer receives its
    // moves and its release, wherever the pointer is, until the release ends the capture, as in
    // Chromium; a drag that leaves the element it started on (an axis label dragged past another
    // axis) still ends there.
    window.Element.prototype.setPointerCapture = function () { page.captured = this; };
    window.Element.prototype.releasePointerCapture = function () { if (page.captured === this) page.captured = null; };
    window.Element.prototype.hasPointerCapture = function () { return page.captured === this; };
    // A Range's client rects (happy-dom 21 has none): those of each text node it holds, from the
    // recording's text rects (`<key>|text:<n>`, the element's nth text child), and the border box of
    // each element it holds whole whose parent it does not, as Chromium reports them; a text node it
    // holds in part reports its whole rects. Its bounding rect is their union.
    const textKey = (text) => `${doorKey(text.parentNode)}|text:${[...text.parentNode.childNodes]
        .filter((node) => node.nodeType === 3).indexOf(text) + 1}`;
    const rangeRects = (range) => {
        const rects = [];
        const root = range.commonAncestorContainer;
        const holds = (node) => {
            const parent = node.parentNode;
            if (!parent) return false;
            const index = [...parent.childNodes].indexOf(node);
            return range.comparePoint(parent, index) >= 0 && range.comparePoint(parent, index + 1) <= 0;
        };
        const visit = (node, held) => {
            if (node.nodeType === 3) {
                if (!range.intersectsNode(node) || !node.parentNode || node.parentNode.nodeType !== 1) return;
                const key = textKey(node);
                page.ask("text-rects", key);
                const recorded = page.recorded("text-rects", key);
                if (recorded) rects.push(...recorded.map(([x, y, width, height]) => rect({x, y, width, height})));
                else if (node.textContent.trim()) page.gave("Range.getClientRects", node.parentNode, "no text rects");
                return;
            }
            if (node.nodeType !== 1 && node.nodeType !== 9 && node.nodeType !== 11) return;
            const whole = node.nodeType === 1 && node !== root && holds(node);
            if (whole && !held) rects.push(rect(box(node, "Range.getClientRects")));
            for (const child of node.childNodes) visit(child, held || whole);
        };
        visit(root, false);
        return rects;
    };
    window.Range.prototype.getClientRects = function () { return rangeRects(this); };
    window.Range.prototype.getBoundingClientRect = function () {
        const rects = rangeRects(this).filter((each) => each.width || each.height);
        if (!rects.length) return rect({x: 0, y: 0, width: 0, height: 0});
        const left = Math.min(...rects.map((each) => each.left)), top = Math.min(...rects.map((each) => each.top));
        const right = Math.max(...rects.map((each) => each.right)), bottom = Math.max(...rects.map((each) => each.bottom));
        return rect({x: left, y: top, width: right - left, height: bottom - top});
    };
    // The point under the pointer: the last shown element whose box holds it. An element whose box
    // the recording does not hold lies inside its nearest ancestor whose box it holds: where that box
    // does not hold the point, neither does the element, whose default box would.
    const holds = (answer, x, y) => answer.width && x >= answer.x && x < answer.x + answer.width && y >= answer.y
        && y < answer.y + answer.height;
    const outsideRecorded = (element, x, y) => {
        for (let ancestor = element.parentElement; ancestor && ancestor !== window.document.body; ancestor = ancestor.parentElement) {
            const recorded = fromRecording(ancestor);
            if (recorded) return !holds(recorded, x, y);
        }
        return false;
    };
    // Paint order, as far as the hit test needs it: an element inside a positioned element with a
    // z-index, its outermost one, is painted at that z-index above the others (a fixed top band over
    // the reader that follows it); otherwise the later element is painted over the earlier.
    const layer = (element) => {
        let z = 0;
        for (let node = element; node && node !== window.document.body; node = node.parentElement) {
            const style = ownStyle(window, node);
            const index = parseInt(style.zIndex, 10);
            if (style.position && style.position !== "static" && Number.isFinite(index)) z = index;
        }
        return z;
    };
    // A point at the centre of an element whose hit the recording holds (a state's `hits`) answers
    // what Chromium found on top there; any other point walks the boxes in reverse document order.
    const recordedHit = (x, y) => {
        const hits = page.recorded("hit");
        if (!hits) return undefined;
        const near = (a, b) => Math.abs(a - b) < 0.02;
        for (const [key, top] of Object.entries(hits)) {
            const box = page.recorded("box", key);
            if (!box) continue;
            const [left, upper, width, height] = box.border;
            if (near(left + width / 2, x) && near(upper + height / 2, y)) {
                return top === null ? null : doorElement(top, window.document);
            }
        }
        return undefined;
    };
    // Within a step that recorded Chromium's hit tests at the point, in order (`hit-sequence`), the
    // next of them; else a recorded hit at an element's centre; else the boxes in paint order.
    window.document.elementFromPoint = (x, y) => {
        const round = (value) => Math.round(value * 100) / 100;
        // At the recorded point, or one within rounding of it: a box replayed after its step is
        // rounded to hundredths, so the point the page computes from it may be off by as much.
        const points = Object.keys(page.recordedAt("hit-sequence") || {});
        const near = points.find((point) => {
            const [px, py] = point.split(",").map(Number);
            return Math.abs(px - x) <= 0.015 && Math.abs(py - y) <= 0.015;
        });
        const exact = `${round(x)},${round(y)}`;
        const next = page.next("hit-sequence", points.includes(exact) ? exact : near ?? exact);
        if (next !== undefined) return next === null ? null : doorElement(next, window.document);
        if (page.recordedAt("hit-sequence")) page.gave("elementFromPoint", null, `no recorded hit at ${round(x)},${round(y)}`);
        const hit = recordedHit(x, y);
        if (hit !== undefined) return hit;
        return window.document.elementsFromPoint(x, y)[0] || null;
    };
    // Within a step that recorded Chromium's checkVisibility answers in order (`visible-sequence`), the next of them.
    // happy-dom's element prototypes can be shared by the pages of this process: each page's
    // stand-in wraps happy-dom's own, kept once on the prototype, never an earlier page's stand-in.
    const checkVisibility = own(window.Element.prototype, "checkVisibility").value;
    window.Element.prototype.checkVisibility = function (...options) {
        const page = elementPage(this);
        if (!page?.recordedAt("visible-sequence")) return checkVisibility.apply(this, options);
        const key = doorKey(this);
        const next = page.next("visible-sequence", key);
        if (next !== undefined) return next;
        // Within such a step, an element Chromium was never asked about was not there to show.
        const recorded = page.recordedAt("visible-sequence");
        if (recorded && !Object.prototype.hasOwnProperty.call(recorded, key)) return false;
        return checkVisibility.apply(this, options);
    };
    window.document.elementsFromPoint = (x, y) => {
        const found = [];
        for (const element of [...window.document.querySelectorAll("body *")].reverse()) {
            if (!fromRecording(element) && outsideRecorded(element, x, y)) continue;
            if (holds(box(element, "elementFromPoint"), x, y)) found.push(element);
        }
        const layers = new Map(found.map((element) => [element, layer(element)]));
        found.sort((first, second) => layers.get(second) - layers.get(first));
        return found.length ? [...found, window.document.body, window.document.documentElement] : [];
    };
    // A ResizeObserver reports each observed element a frame after observe, with its box, and again
    // a frame after a step is reached whose recording changes the element's resize answer.
    window.ResizeObserver = class ResizeObserver {
        constructor(callback) {
            this.callback = callback;
            this.observed = new Set();
        }

        observe(element) {
            this.observed.add(element);
            page.ask("resize", doorKey(element));
            const entry = {last: undefined, again: () => {
                if (!this.observed.has(element) || !element.isConnected) { page.observed.delete(entry); return; }
                const now = JSON.stringify(page.recorded("resize", doorKey(element)) ?? null);
                if (entry.last !== undefined && now !== entry.last) report();
            }};
            page.observed.add(entry);
            const report = () => page.clock.frame(() => {
                if (!this.observed.has(element)) return;
                const answer = box(element, "ResizeObserver");
                const recorded = page.recorded("resize", doorKey(element));
                entry.last = JSON.stringify(recorded ?? null);
                const [contentWidth, contentHeight] = recorded?.content || [answer.width, answer.height];
                const [borderWidth, borderHeight] = recorded?.border || [answer.width, answer.height];
                const content = [{inlineSize: contentWidth, blockSize: contentHeight}];
                const border = [{inlineSize: borderWidth, blockSize: borderHeight}];
                this.callback([{target: element, contentRect: rect({x: 0, y: 0, width: contentWidth, height: contentHeight}),
                    borderBoxSize: border, contentBoxSize: content, devicePixelContentBoxSize: content}], this);
            });
            report();
        }

        unobserve(element) { this.observed.delete(element); }

        disconnect() { this.observed.clear(); }
    };
}

function installNetwork(window, page) {
    const WebSocket = window.WebSocket;
    if (WebSocket) {
        window.WebSocket = class extends WebSocket {
            constructor(url, protocols) {
                page.refuse(String(url), window);
                super(url, protocols);
            }
        };
    }
}

// ---- Locators: a chain of steps the facade builds, resolved to elements in document order.

function regex(pattern) {
    return new RegExp(pattern.regex, pattern.flags || "");
}

function normalize(text) {
    return String(text ?? "").replace(/[​\s]+/g, " ").trim();
}

function textMatches(element, text) {
    const content = normalize(element.textContent);
    if (text && typeof text === "object") return regex(text).test(content);
    return content.toLowerCase().includes(normalize(text).toLowerCase());
}

function documentOrder(window, elements) {
    const unique = [...new Set(elements)];
    return unique.sort((a, b) => {
        if (a === b) return 0;
        return a.compareDocumentPosition(b) & window.Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1;
    });
}

// A selector inside an element matches within that element's subtree only, as Playwright's do: each
// of its comma-separated selectors starts at :scope unless it names :scope itself.
function scoped(selector) {
    const parts = [];
    let depth = 0;
    let quote = "";
    let start = 0;
    for (let index = 0; index < selector.length; index += 1) {
        const character = selector[index];
        if (quote) {
            if (character === "\\") index += 1;
            else if (character === quote) quote = "";
        } else if (character === "\"" || character === "'") quote = character;
        else if (character === "(" || character === "[") depth += 1;
        else if (character === ")" || character === "]") depth -= 1;
        else if (character === "," && depth === 0) {
            parts.push(selector.slice(start, index));
            start = index + 1;
        }
    }
    parts.push(selector.slice(start));
    return parts.map((part) => part.includes(":scope") ? part.trim() : `:scope ${part.trim()}`).join(", ");
}

function resolve(page, chain, roots) {
    const window = page.window;
    let current = roots || [window.document];
    for (const step of chain) {
        if (step.css !== undefined) {
            // Playwright's `:visible` at the selector's end keeps the shown elements it finds; happy-dom
            // knows no such pseudo-class and matched nothing.
            const shownOnly = !step.css.includes(",") && /:visible\s*$/.test(step.css);
            const css = shownOnly ? step.css.replace(/:visible\s*$/, "") : step.css;
            const found = [];
            for (const root of current) {
                let matched;
                try {
                    matched = root.querySelectorAll(root.nodeType === 1 ? scoped(css) : css);
                } catch (error) {
                    throw new FakeError("unsupported", `${NAME}: the selector ${JSON.stringify(step.css)} is no CSS ` +
                        `selector the fake browser knows (${error.message}). Playwright's text and role selectors do not ` +
                        `exist there: write it as CSS and a text filter (has_text) (${NOTE}, The fake browser).`);
                }
                found.push(...(shownOnly ? [...matched].filter((element) => visible(window, element)) : matched));
            }
            current = documentOrder(window, found);
        } else if (step.nth !== undefined) {
            const index = step.nth < 0 ? current.length + step.nth : step.nth;
            current = current[index] ? [current[index]] : [];
        } else if (step.filter) {
            const filter = step.filter;
            current = current.filter((element) =>
                (filter.hasText === undefined || textMatches(element, filter.hasText)) &&
                (filter.hasNotText === undefined || !textMatches(element, filter.hasNotText)) &&
                (filter.has === undefined || resolve(page, filter.has, [element]).length > 0) &&
                (filter.hasNot === undefined || resolve(page, filter.hasNot, [element]).length === 0) &&
                (filter.visible === undefined || visible(window, element) === filter.visible));
        }
    }
    return current.filter((each) => each && each.nodeType === 1);
}

function describe(chain) {
    return chain.map((step) => step.css !== undefined ? `locator(${JSON.stringify(step.css)})`
        : step.nth !== undefined ? `nth(${step.nth})` : `filter(${JSON.stringify(step.filter)})`).join(".");
}

function visible(window, element) {
    if (!rendered(window, element)) return false;
    const visibility = ownStyle(window, element).visibility;
    return visibility !== "hidden" && visibility !== "collapse";
}

function enabled(element) {
    return !(element.disabled || element.closest?.("fieldset[disabled]") || element.getAttribute("aria-disabled") === "true");
}

const FOCUSABLE = "a[href], area[href], button, input, select, textarea, summary, iframe, [tabindex], [contenteditable]:not([contenteditable='false'])";

function pageValue(window, value) {
    return value === undefined ? undefined : window.JSON.parse(JSON.stringify(value));
}

// A value the page returns, as Playwright serializes it: a value met twice is written twice, as
// Chromium writes it (two traces of one plot that share their x values); only a value that holds
// itself is refused.
function serialized(value) {
    let text;
    try {
        text = JSON.stringify(value === undefined ? null : value, (key, item) => {
            if (item && typeof item === "object") {
                if (typeof item.nodeType === "number" && typeof item.nodeName === "string") return {};
                if (item instanceof Map || Object.prototype.toString.call(item) === "[object Map]") return Object.fromEntries(item);
                if (Object.prototype.toString.call(item) === "[object Set]") return [...item];
            }
            return item === undefined ? null : item;
        });
    } catch (error) {
        if (error instanceof TypeError && /circular/i.test(error.message)) {
            throw new FakeError("error", `${NAME}: evaluate returned a value that refers to itself.`);
        }
        throw error;
    }
    return JSON.parse(text ?? "null");
}

// Evaluates a Playwright page function: an expression, or a function called with its arguments. A
// promise it returns is awaited while the page's clock runs, as time passes in a browser.
async function evaluate(page, expression, args, timeout) {
    const window = page.window;
    let source = String(expression).trim();
    if (/^(async)?\s*function(\s|\()/.test(source)) source = `(${source})`;
    let value = window.eval(source);
    if (typeof value === "function") value = value(...args);
    if (!value || typeof value.then !== "function") return value;
    const outcome = {done: false};
    value.then((result) => Object.assign(outcome, {done: true, result}),
        (error) => Object.assign(outcome, {done: true, error, failed: true}));
    if (!await page.until(() => outcome.done, timeout)) {
        throw new FakeError("timeout", `${NAME}: evaluate ${JSON.stringify(String(expression).slice(0, 200))}: its promise did ` +
            `not settle within ${timeout} ms of the page's clock, and the page had nothing left to run.`);
    }
    if (outcome.failed) throw outcome.error;
    return outcome.result;
}

// ---- Input: what a reader's click, key or pointer does, as Chromium dispatches it.

const KEYS = {
    Enter: {key: "Enter", code: "Enter", keyCode: 13}, Space: {key: " ", code: "Space", keyCode: 32},
    " ": {key: " ", code: "Space", keyCode: 32}, Escape: {key: "Escape", code: "Escape", keyCode: 27},
    Tab: {key: "Tab", code: "Tab", keyCode: 9}, Backspace: {key: "Backspace", code: "Backspace", keyCode: 8},
    Delete: {key: "Delete", code: "Delete", keyCode: 46}, ArrowUp: {key: "ArrowUp", code: "ArrowUp", keyCode: 38},
    ArrowDown: {key: "ArrowDown", code: "ArrowDown", keyCode: 40}, ArrowLeft: {key: "ArrowLeft", code: "ArrowLeft", keyCode: 37},
    ArrowRight: {key: "ArrowRight", code: "ArrowRight", keyCode: 39}, Home: {key: "Home", code: "Home", keyCode: 36},
    End: {key: "End", code: "End", keyCode: 35}, PageUp: {key: "PageUp", code: "PageUp", keyCode: 33},
    PageDown: {key: "PageDown", code: "PageDown", keyCode: 34}, Shift: {key: "Shift", code: "ShiftLeft", keyCode: 16},
    Control: {key: "Control", code: "ControlLeft", keyCode: 17}, Alt: {key: "Alt", code: "AltLeft", keyCode: 18},
    Meta: {key: "Meta", code: "MetaLeft", keyCode: 91},
};
for (let number = 1; number <= 12; number += 1) KEYS[`F${number}`] = {key: `F${number}`, code: `F${number}`, keyCode: 111 + number};

function keyOf(name) {
    if (KEYS[name]) return KEYS[name];
    if ([...name].length === 1) {
        const upper = name.toUpperCase();
        return {key: name, code: /[a-z]/i.test(name) ? `Key${upper}` : /\d/.test(name) ? `Digit${name}` : "",
            keyCode: upper.charCodeAt(0), text: name};
    }
    throw new FakeError("unsupported", `${NAME}: the key ${JSON.stringify(name)} is not one the fake keyboard knows (${NOTE}, The fake browser).`);
}

class Input {
    constructor(page) {
        this.page = page;
        this.modifiers = new Set();
    }

    get window() { return this.page.window; }

    active() {
        const document = this.window.document;
        return document.activeElement && document.activeElement !== document.body ? document.activeElement : document.body;
    }

    // A text field the reader typed into fires change as it loses focus (before blur).
    leave(element) {
        if (element && this.page.dirty.has(element)) {
            this.page.dirty.delete(element);
            element.dispatchEvent(new this.window.Event("change", {bubbles: true}));
        }
    }

    focus(element) {
        const current = this.window.document.activeElement;
        if (current && current !== element) this.leave(current);
        element.focus();
    }

    blur(element) {
        this.leave(element);
        element.blur();
    }

    flags() {
        return {shiftKey: this.modifiers.has("Shift"), ctrlKey: this.modifiers.has("Control"),
            altKey: this.modifiers.has("Alt"), metaKey: this.modifiers.has("Meta")};
    }

    pointer(type, target, init = {}) {
        const window = this.window;
        const captured = this.page.captured;
        if (captured && !captured.isConnected) this.page.captured = null;
        else if (captured && /^(pointer|mouse)(move|up)$/.test(type)) target = captured;
        const Event = type.startsWith("pointer") ? window.PointerEvent || window.MouseEvent : window.MouseEvent;
        const options = {bubbles: !type.endsWith("enter") && !type.endsWith("leave"), cancelable: true, composed: true,
            view: window, button: 0, buttons: type.endsWith("down") ? 1 : 0, clientX: 0, clientY: 0, detail: 1,
            pointerId: 1, pointerType: "mouse", isPrimary: true, ...this.flags(), ...init};
        return target.dispatchEvent(new Event(type, options));
    }

    hover(target, init) {
        if (this.page.hovered === target) {
            this.pointer("pointermove", target, init);
            this.pointer("mousemove", target, init);
            return;
        }
        const previous = this.page.hovered;
        if (previous && previous.isConnected) {
            this.pointer("pointerout", previous, init);
            this.pointer("pointerleave", previous, init);
            this.pointer("mouseout", previous, init);
            this.pointer("mouseleave", previous, init);
        }
        this.page.hovered = target;
        this.pointer("pointerover", target, init);
        this.pointer("pointerenter", target, init);
        this.pointer("mouseover", target, init);
        this.pointer("mouseenter", target, init);
        this.pointer("pointermove", target, init);
        this.pointer("mousemove", target, init);
    }

    // The reader's gesture activates the page (navigator.userActivation).
    activated() {
        const activation = this.window.navigator.userActivation;
        if (activation) activation.hasBeenActive = activation.isActive = true;
    }

    down(target, init) {
        this.activated();
        const pointer = this.pointer("pointerdown", target, init);
        const mouse = pointer && this.pointer("mousedown", target, init);
        if (mouse) {
            const focusable = target.closest?.(FOCUSABLE);
            if (focusable) this.focus(focusable);
            else {
                const active = this.window.document.activeElement;
                if (active && active !== this.window.document.body) this.blur(active);
            }
        }
    }

    up(target, init) {
        this.pointer("pointerup", target, init);
        this.pointer("mouseup", target, init);
        const captured = this.page.captured;
        if (captured) {
            this.page.captured = null;
            this.pointer("lostpointercapture", captured, init);
        }
    }

    activate(target, init) {
        if (typeof target.click === "function" && target instanceof this.window.HTMLElement && !this.modifiers.size && !init?.button) {
            target.click();
        } else {
            this.pointer("click", target, init);
        }
    }

    click(target, init = {}, count = 1) {
        this.hover(target, init);
        for (let index = 1; index <= count; index += 1) {
            this.down(target, {...init, detail: index});
            this.up(target, {...init, detail: index});
            this.activate(target, {...init, detail: index});
        }
        if (count === 2) this.pointer("dblclick", target, {...init, detail: 2});
    }

    // A key's events on the focused element, and what Chromium does by default for them.
    press(name) {
        const parts = name.split("+");
        const keys = parts.map(keyOf);
        const modifiers = keys.slice(0, -1);
        modifiers.forEach((key) => this.modifiers.add(key.key));
        try {
            const key = keys[keys.length - 1];
            this.down_key(key);
            this.up_key(key);
        } finally {
            modifiers.forEach((key) => this.modifiers.delete(key.key));
        }
    }

    keyboardEvent(type, key, target) {
        const window = this.window;
        return target.dispatchEvent(new window.KeyboardEvent(type, {key: key.key, code: key.code, keyCode: key.keyCode,
            which: key.keyCode, bubbles: true, cancelable: true, composed: true, view: window, ...this.flags()}));
    }

    down_key(key) {
        if (["Shift", "Control", "Alt", "Meta"].includes(key.key)) this.modifiers.add(key.key);
        const target = this.active();
        this.activated();
        const allowed = this.keyboardEvent("keydown", key, target);
        if (!allowed) return;
        const tag = target.localName;
        const text = key.text ?? (key.key === " " ? " " : undefined);
        if (key.key === "Enter") {
            if (tag === "button" || tag === "summary" || tag === "a" && target.hasAttribute("href") ||
                    tag === "input" && ["button", "submit", "reset", "image"].includes(target.type)) {
                if (this.keyboardEvent("keypress", key, target)) this.activate(target);
            } else if (tag === "input" && this.editable(target)) {
                // Enter in a text field the reader changed commits it: change fires, as in Chromium.
                if (this.keyboardEvent("keypress", key, target)) this.leave(target);
            }
            return;
        }
        if (key.key === "Tab") {
            this.tab(this.modifiers.has("Shift") ? -1 : 1);
            return;
        }
        if (this.editable(target)) {
            if (text !== undefined && !this.modifiers.has("Control") && !this.modifiers.has("Meta")) {
                if (this.keyboardEvent("keypress", key, target)) this.insert(target, text);
            } else if (key.key === "Backspace") {
                this.replace(target, target.value.slice(0, -1), "deleteContentBackward");
            }
            return;
        }
        if (key.key === "PageDown" || key.key === "PageUp") {
            this.page_scroll(target, key.key === "PageDown" ? 1 : -1);
            return;
        }
        if (text !== undefined) this.keyboardEvent("keypress", key, target);
    }

    // PageDown and PageUp scroll, as Chromium does by default, the focused element's nearest
    // scroller (overflow auto or scroll), else the document, by seven eighths of its client height.
    page_scroll(target, sign) {
        const window = this.window;
        let scroller = target;
        while (scroller && scroller !== window.document.body && scroller !== window.document.documentElement) {
            const style = window.getComputedStyle(scroller);
            const overflow = style.overflowY && style.overflowY !== "visible" ? style.overflowY : style.overflow;
            if (overflow === "auto" || overflow === "scroll") break;
            scroller = scroller.parentElement;
        }
        if (!scroller || scroller === window.document.body) scroller = window.document.scrollingElement || window.document.documentElement;
        const by = Math.max(1, Math.round(scroller.clientHeight * 7 / 8));
        scroller.scrollTop = Math.max(0, scroller.scrollTop + sign * by);
    }

    up_key(key) {
        if (["Shift", "Control", "Alt", "Meta"].includes(key.key)) this.modifiers.delete(key.key);
        const target = this.active();
        const allowed = this.keyboardEvent("keyup", key, target);
        if (allowed && key.key === " ") {
            const tag = target.localName;
            if (tag === "button" || tag === "summary" ||
                    tag === "input" && ["button", "submit", "reset", "checkbox", "radio", "image"].includes(target.type)) {
                this.activate(target);
            }
        }
    }

    editable(target) {
        return target.localName === "textarea" || target.localName === "input" &&
            !["button", "submit", "reset", "checkbox", "radio", "image", "file", "range", "color"].includes(target.type);
    }

    insert(target, text) {
        this.replace(target, `${target.value ?? ""}${text}`, "insertText", text);
    }

    replace(target, value, inputType, data = null) {
        const window = this.window;
        if (!target.dispatchEvent(new window.InputEvent("beforeinput", {bubbles: true, cancelable: true, inputType, data}))) return;
        target.value = value;
        this.page.dirty.add(target);
        target.dispatchEvent(new window.InputEvent("input", {bubbles: true, inputType, data}));
    }

    fill(target, value) {
        if (target.isContentEditable || target.getAttribute?.("contenteditable") === "true") {
            this.focus(target);
            target.textContent = value;
            target.dispatchEvent(new this.window.InputEvent("input", {bubbles: true, inputType: "insertText", data: value}));
            return;
        }
        if (!this.editable(target) && target.localName !== "input") {
            throw new FakeError("error", `${NAME}: fill: the element is no <input>, <textarea> or [contenteditable] element.`);
        }
        this.focus(target);
        if (target.localName === "input" && ["checkbox", "radio", "file"].includes(target.type)) {
            throw new FakeError("error", `${NAME}: fill: an input of type ${target.type} cannot be filled.`);
        }
        this.replace(target, value, value ? "insertText" : "deleteContentBackward", value || null);
    }

    tab(direction) {
        const document = this.window.document;
        const candidates = [...document.querySelectorAll(FOCUSABLE)].filter((element) =>
            !element.disabled && element.getAttribute("tabindex") !== "-1" && visible(this.window, element));
        if (!candidates.length) return;
        const index = candidates.indexOf(document.activeElement);
        const next = candidates[(index + direction + candidates.length + (index < 0 && direction < 0 ? 1 : 0)) % candidates.length];
        this.focus(next);
    }
}

// ---- Assertions: the retried checks of the facade's expect().

function assertion(page, request) {
    const window = page.window;
    const {name, expected} = request;
    const single = () => {
        const found = resolve(page, request.chain, undefined);
        if (found.length > 1) return {error: strict(request.chain, found.length)};
        return {element: found[0], count: found.length};
    };
    const textOf = (element) => request.useInnerText ? element.innerText : element.textContent;
    const same = (actual, wanted, partial) => {
        if (wanted && typeof wanted === "object") return regex(wanted).test(partial ? actual : actual);
        const want = normalize(wanted);
        const have = normalize(actual);
        if (request.ignoreCase) return partial ? have.toLowerCase().includes(want.toLowerCase()) : have.toLowerCase() === want.toLowerCase();
        return partial ? have.includes(want) : have === want;
    };
    const many = (values, partial) => {
        const found = resolve(page, request.chain, undefined);
        const actual = found.map(values);
        const pass = Array.isArray(expected) && actual.length === expected.length &&
            actual.every((value, index) => same(value, expected[index], partial));
        return {pass, actual};
    };
    switch (name) {
        case "to_have_text":
        case "to_contain_text":
            if (Array.isArray(expected)) return many((element) => textOf(element), name === "to_contain_text");
            {
                const {element, error} = single();
                if (error) return {error};
                if (!element) return {pass: false, actual: null};
                const actual = textOf(element);
                return {pass: same(actual, expected, name === "to_contain_text"), actual};
            }
        case "to_have_count": {
            const actual = resolve(page, request.chain, undefined).length;
            return {pass: actual === expected, actual};
        }
        case "to_have_class":
            if (Array.isArray(expected)) return many((element) => element.getAttribute("class") || "", false);
            {
                const {element, error} = single();
                if (error) return {error};
                if (!element) return {pass: false, actual: null};
                const actual = element.getAttribute("class") || "";
                return {pass: expected && typeof expected === "object" ? regex(expected).test(actual) : actual === expected, actual};
            }
        case "to_have_attribute": {
            const {element, error} = single();
            if (error) return {error};
            if (!element) return {pass: false, actual: null};
            const actual = element.getAttribute(request.attribute);
            if (expected === undefined) return {pass: actual !== null, actual};
            return {pass: actual !== null && (expected && typeof expected === "object" ? regex(expected).test(actual) : actual === expected), actual};
        }
        case "to_have_value": {
            const {element, error} = single();
            if (error) return {error};
            if (!element) return {pass: false, actual: null};
            const actual = element.value;
            return {pass: expected && typeof expected === "object" ? regex(expected).test(actual) : actual === expected, actual};
        }
        case "to_have_id": {
            const {element, error} = single();
            if (error) return {error};
            return element ? {pass: element.id === expected, actual: element.id} : {pass: false, actual: null};
        }
        case "to_be_visible":
        case "to_be_hidden": {
            const {element, error} = single();
            if (error) return {error};
            const shown = Boolean(element) && visible(window, element);
            return {pass: name === "to_be_visible" ? shown : !shown, actual: shown ? "visible" : "hidden"};
        }
        case "to_be_attached": {
            const {element, error} = single();
            if (error) return {error};
            return {pass: Boolean(element), actual: element ? "attached" : "detached"};
        }
        case "to_be_checked": {
            const {element, error} = single();
            if (error) return {error};
            if (!element) return {pass: false, actual: null};
            const checked = element.checked ?? element.getAttribute("aria-checked") === "true";
            return {pass: checked === (expected ?? true), actual: checked};
        }
        case "to_be_enabled":
        case "to_be_disabled": {
            const {element, error} = single();
            if (error) return {error};
            if (!element) return {pass: false, actual: null};
            const on = enabled(element);
            return {pass: name === "to_be_enabled" ? on : !on, actual: on ? "enabled" : "disabled"};
        }
        case "to_be_focused": {
            const {element, error} = single();
            if (error) return {error};
            return {pass: Boolean(element) && window.document.activeElement === element, actual: window.document.activeElement?.localName};
        }
        case "to_have_url":
            return {pass: expected && typeof expected === "object" ? regex(expected).test(window.location.href) : window.location.href === expected,
                actual: window.location.href};
        case "to_have_title":
            return {pass: same(window.document.title, expected, false), actual: window.document.title};
        default:
            throw new FakeError("unsupported", `${NAME}: expect(...).${name} is not an assertion the fake browser has ` +
                `(${NOTE}, The fake browser).`);
    }
}

function strict(chain, count) {
    return `${NAME}: strict mode violation: ${describe(chain)} resolved to ${count} elements; an action and a single ` +
        "read need one element (narrow the locator, or take .first or .nth()).";
}

// ---- Requests.

const pages = new Map();
let current = null;

process.on("unhandledRejection", (reason) => {
    if (!current || !current.window) return;
    current.event({type: "pageerror", name: reason?.name || "Error",
        message: reason?.message !== undefined ? String(reason.message) : String(reason), stack: reason?.stack ? String(reason.stack) : ""});
});

// The page the next request is for: page errors and light-dark() answer for it.
function use(page) {
    current = page;
    usedScheme = schemeOf(page);
    viewportOf = () => page.viewport;
}

function pageOf(request) {
    const page = pages.get(request.page);
    if (!page) throw new FakeError("error", `${NAME}: no page ${request.page}; it was closed or never opened.`);
    return page;
}

function opened(page) {
    if (!page.window) {
        throw new FakeError("error", `${NAME}: the page shows nothing yet; call goto first (${NOTE}, The fake browser).`);
    }
    return page.window;
}

// One element for an action or a single read: it waits, on the page's clock, for exactly one match
// that meets `condition`, as Playwright's actionability checks wait.
async function one(page, request, condition, what) {
    const window = opened(page);
    let problem = "matched no element";
    const found = await page.until(() => {
        const elements = resolve(page, request.chain, undefined);
        if (elements.length > 1) throw new FakeError("error", strict(request.chain, elements.length));
        if (!elements.length) {
            problem = "matched no element";
            return null;
        }
        const element = elements[0];
        const failed = condition ? condition(window, element) : "";
        if (failed) {
            problem = failed;
            return null;
        }
        return element;
    }, request.timeout);
    if (!found) {
        throw new FakeError("timeout", `${NAME}: ${what}: ${describe(request.chain)} ${problem} within ${request.timeout} ms ` +
            "of the page's clock, and the page had nothing left to run.");
    }
    return found;
}

const actionable = (window, element) => !visible(window, element) ? "is not visible" : !enabled(element) ? "is not enabled" : "";
const shown = (window, element) => !visible(window, element) ? "is not visible" : "";

const OPERATIONS = {
    // The page's download after the first `after` it made: its name, URL and bytes, base64.
    async wait_for_download(page, request) {
        const done = await page.until(() => {
            const entry = page.downloads[request.after];
            return entry && !entry.pending ? entry : null;
        }, request.timeout);
        if (!done) {
            throw new FakeError("timeout", `${NAME}: expect_download: the page downloaded nothing within ${request.timeout} ` +
                "ms of its clock, and had nothing left to run.");
        }
        if (done.error) throw new FakeError("error", `${NAME}: expect_download: ${done.error}.`);
        await page.between();
        return {filename: done.filename, url: done.url, data: done.bytes.toString("base64")};
    },
    async downloads(page) {
        return page.downloads.length;
    },
    // The URL of the page's popup after the first `after` it opened.
    async wait_for_popup(page, request) {
        const url = await page.until(() => page.popups[request.after], request.timeout);
        if (!url) {
            throw new FakeError("timeout", `${NAME}: expect_popup: the page opened no new page within ${request.timeout} ` +
                "ms of its clock, and had nothing left to run.");
        }
        await page.between();
        return url;
    },
    async popups(page) {
        return page.popups.length;
    },
    async new_page(request) {
        const id = pages.size ? Math.max(...pages.keys()) + 1 : 1;
        pages.set(id, new FakePage(id, request));
        return id;
    },
    async goto(page, request) {
        await page.open(request.url, request.timeout);
        await page.between();
    },
    async close(page) {
        page.close();
        pages.delete(page.id);
    },
    async set_viewport_size(page, request) {
        page.viewport = request.viewport;
        if (page.window) {
            // Where the page is now, but a replayed viewer frame's file, since its address is about:srcdoc.
            const shown = page.window.location.href;
            await page.open(shown.startsWith("about:") ? page.address : shown, request.timeout);
            await page.between();
        }
    },
    // The open page's viewport resized in place, as Chromium resizes it: the window takes the new
    // size, fires resize and answers its media queries anew; nothing reloads.
    async resize(page, request) {
        page.viewport = request.viewport;
        opened(page);
        page.happyPage.setViewport({width: request.viewport[0], height: request.viewport[1]});
        await page.between();
    },
    // A script that runs before the page's own at each open from the next on, as add_init_script.
    async add_init_script(page, request) {
        page.initScripts.push(request.script);
    },
    // Requests whose URL matches the glob fail from now on, as a route whose handler aborts them.
    async abort_route(page, request) {
        page.aborted.push(globPattern(request.url));
    },
    // Requests whose URL matches the glob go to the test's route handler (fake_page.py, route).
    async route(page, request) {
        page.routes.push({pattern: globPattern(request.url), handler: request.handler});
    },
    // Cookies of the page's context, as Playwright's add_cookies takes them (by url, or domain and path).
    async add_cookies(page, request) {
        for (const cookie of request.cookies) {
            const url = cookie.url ? new URL(cookie.url) : null;
            page.cookies.push({name: cookie.name, value: cookie.value,
                host: url ? url.hostname : String(cookie.domain || "").replace(/^\./, ""),
                path: cookie.path || (url ? "/" : "/")});
        }
    },
    // What a print of the page holds, as the page shows it now: the @page size its stylesheets
    // declare and, for each paper sheet of its print book (or the body, where it has none), the
    // sheet's text, its shown links (a place in the page, or the resolved address) and the ids it holds. test/browser/fake_pdf.py
    // writes the PDF from it.
    async print_layout(page) {
        const window = opened(page);
        const document = window.document;
        let size = null;
        for (const sheet of document.styleSheets) {
            let rules = [];
            try { rules = [...sheet.cssRules]; } catch { continue; }
            for (const rule of rules) {
                const text = rule.cssText || "";
                const found = /^@page\b[^{]*\{[^}]*\bsize\s*:\s*([^;}]+)/.exec(text);
                if (found) size = found[1].trim();
            }
        }
        const sheets = [...document.querySelectorAll(".print-book .paper-sheet")];
        const shown = sheets.length ? sheets : [document.body];
        // A link is printed as Chromium prints it: only where it is shown, its address resolved
        // against the page's, and a link to a place in the page a jump to its named destination.
        const here = window.location.href.split("#", 1)[0];
        const printedLink = (link) => {
            const resolved = link.href;
            const [address, fragment] = [resolved.split("#", 1)[0], resolved.includes("#") ? resolved.slice(resolved.indexOf("#") + 1) : ""];
            return address === here && fragment ? {place: decodeURIComponent(fragment)} : {uri: resolved};
        };
        return {size, sheets: shown.map((sheet) => ({
            text: sheet.textContent.replace(/\s+/g, " ").trim(),
            links: [...sheet.querySelectorAll("a[href]")].filter((link) => rendered(window, link)).map(printedLink),
            ids: [sheet, ...sheet.querySelectorAll("[id]")].filter((element) => element.id).map((element) => element.id),
        }))};
    },
    // The page runs its own scripts or none, from its next open on.
    async set_scripts(page, request) {
        page.scripts = Boolean(request.enabled);
    },
    async emulate_media(page, request) {
        Object.assign(page.media, request.media);
        if (page.browser) Object.assign(page.browser.settings.device, request.media);
        // happy-dom 21 keeps each computed style it gave, so a media rule the new media turns on or
        // off changed nothing on an open page: its computed styles are given anew, as Chromium's are.
        if (page.window) page.window.document[PropertySymbol.clearComputedStyleCache]();
        if (page.window) await page.between();
    },
    async evaluate(page, request) {
        const window = opened(page);
        let args = [pageValue(window, request.arg)];
        if (request.chain) {
            if (request.all) args = [resolve(page, request.chain, undefined), ...args];
            else args = [await one(page, request, null, "evaluate"), ...args];
        }
        const value = await evaluate(page, request.expression, args, request.timeout ?? 30000);
        await page.between();
        return serialized(value);
    },
    async wait_for_function(page, request) {
        const window = opened(page);
        const arg = pageValue(window, request.arg);
        let failure = null;
        const value = await page.until(async () => {
            try {
                return await evaluate(page, request.expression, [arg], request.timeout);
            } catch (error) {
                failure = error;
                return true;
            }
        }, request.timeout);
        if (failure) throw failure;
        if (!value) {
            throw new FakeError("timeout", `${NAME}: wait_for_function ${JSON.stringify(request.expression)} stayed false ` +
                `within ${request.timeout} ms of the page's clock, and the page had nothing left to run.`);
        }
        await page.between();
        return serialized(value);
    },
    async wait_for(page, request) {
        const window = opened(page);
        const state = request.state || "visible";
        const met = await page.until(() => {
            const elements = resolve(page, request.chain, undefined);
            if (request.strict !== false && elements.length > 1) throw new FakeError("error", strict(request.chain, elements.length));
            const element = elements[0];
            if (state === "attached") return Boolean(element);
            if (state === "detached") return !element;
            if (state === "visible") return Boolean(element) && visible(window, element);
            return !element || !visible(window, element);
        }, request.timeout);
        if (!met) {
            throw new FakeError("timeout", `${NAME}: wait_for: ${describe(request.chain)} was not ${state} within ` +
                `${request.timeout} ms of the page's clock, and the page had nothing left to run.`);
        }
        await page.between();
    },
    async count(page, request) {
        opened(page);
        return resolve(page, request.chain, undefined).length;
    },
    async read(page, request) {
        const window = opened(page);
        if (["is_visible", "is_hidden"].includes(request.what)) {
            const elements = resolve(page, request.chain, undefined);
            if (elements.length > 1) throw new FakeError("error", strict(request.chain, elements.length));
            const shownNow = Boolean(elements[0]) && visible(window, elements[0]);
            return request.what === "is_visible" ? shownNow : !shownNow;
        }
        const element = await one(page, request, null, request.what);
        switch (request.what) {
            case "text_content": return element.textContent;
            case "inner_text": return element.innerText;
            case "inner_html": return element.innerHTML;
            case "get_attribute": return element.getAttribute(request.name);
            case "input_value": return element.value ?? "";
            case "is_enabled": return enabled(element);
            case "is_disabled": return !enabled(element);
            case "is_checked": return Boolean(element.checked);
            case "bounding_box": {
                const rect = element.getBoundingClientRect();
                return rect.width || rect.height ? {x: rect.x, y: rect.y, width: rect.width, height: rect.height} : null;
            }
            default: throw new FakeError("unsupported", `${NAME}: ${request.what} is not a read the fake browser has (${NOTE}).`);
        }
    },
    async act(page, request) {
        opened(page);
        const input = new Input(page);
        const action = request.action;
        // Playwright's actionability checks: a pointer action and fill wait for a visible, enabled
        // element, hover for a visible one, the rest for an attached one.
        const condition = action === "hover" ? shown
            : ["press", "focus", "blur", "dispatch_event", "scroll_into_view_if_needed", "set_input_files"].includes(action)
                ? null : actionable;
        const element = await one(page, request, condition, action);
        switch (action) {
            case "click":
            case "tap":
                for (const modifier of request.modifiers || []) input.modifiers.add(modifier);
                input.click(element, {button: {left: 0, middle: 1, right: 2}[request.button || "left"]}, request.clickCount || 1);
                break;
            case "dblclick": input.click(element, {}, 2); break;
            case "check":
            case "uncheck":
                if (Boolean(element.checked) !== (action === "check")) input.click(element);
                break;
            case "hover": input.hover(element); break;
            case "fill": input.fill(element, request.value); break;
            case "press":
                input.focus(element);
                input.press(request.key);
                break;
            case "focus": input.focus(element); break;
            case "blur": input.blur(element); break;
            case "dispatch_event": {
                const window = page.window;
                element.dispatchEvent(new window.Event(request.type, {bubbles: true, cancelable: true, composed: true}));
                break;
            }
            case "scroll_into_view_if_needed": element.scrollIntoView(); break;
            case "select_option": {
                // Playwright's select_option: each option whose value, else whose label, is given.
                if (element.localName !== "select") {
                    throw new FakeError("error", `${NAME}: select_option: the element is no <select>.`);
                }
                const wanted = request.values.map(String);
                const options = [...element.options];
                const chosen = wanted.map((value) => options.find((option) => option.value === value) ||
                    options.find((option) => option.label === value || option.textContent.trim() === value));
                if (chosen.some((option) => !option)) {
                    throw new FakeError("error", `${NAME}: select_option: no option of the <select> is ${JSON.stringify(wanted)}.`);
                }
                input.focus(element);
                for (const option of options) option.selected = chosen.includes(option);
                const window = page.window;
                element.dispatchEvent(new window.Event("input", {bubbles: true, composed: true}));
                element.dispatchEvent(new window.Event("change", {bubbles: true}));
                break;
            }
            case "set_input_files": {
                // Playwright's set_input_files: the files, each {name, mimeType, data (base64)}, become the
                // input's files, and it fires input and change.
                if (element.localName !== "input" || element.type !== "file") {
                    throw new FakeError("error", `${NAME}: set_input_files: the element is no <input type=file>.`);
                }
                const window = page.window;
                const files = request.files.map((file) => new window.File([Buffer.from(file.data, "base64")], file.name,
                    {type: file.mimeType}));
                const list = Object.assign(Object.create(window.FileList?.prototype || Object.prototype),
                    {length: files.length, item: (index) => files[index] ?? null, [Symbol.iterator]: () => files[Symbol.iterator]()});
                files.forEach((file, index) => { list[index] = file; });
                Object.defineProperty(element, "files", {configurable: true, get: () => list});
                element.dispatchEvent(new window.Event("input", {bubbles: true, composed: true}));
                element.dispatchEvent(new window.Event("change", {bubbles: true}));
                break;
            }
            default: throw new FakeError("unsupported", `${NAME}: ${action} is not an action the fake browser has (${NOTE}).`);
        }
        await page.between();
    },
    async keyboard(page, request) {
        opened(page);
        const input = new Input(page);
        input.modifiers = page.modifiers || new Set();
        page.modifiers = input.modifiers;
        if (request.action === "press") input.press(request.key);
        else if (request.action === "down") input.down_key(keyOf(request.key));
        else if (request.action === "up") input.up_key(keyOf(request.key));
        else if (request.action === "type") for (const character of request.text) input.press(character === " " ? "Space" : character);
        else if (request.action === "insert_text") {
            const target = input.active();
            if (input.editable(target)) input.insert(target, request.text);
        }
        await page.between();
    },
    async mouse(page, request) {
        const window = opened(page);
        const input = new Input(page);
        const [x, y] = [request.x ?? page.mouseAt?.[0] ?? 0, request.y ?? page.mouseAt?.[1] ?? 0];
        page.mouseAt = [x, y];
        const target = window.document.elementFromPoint(x, y) || window.document.documentElement;
        const init = {clientX: x, clientY: y, button: {left: 0, middle: 1, right: 2}[request.button || "left"]};
        if (request.action === "move") input.hover(target, init);
        else if (request.action === "down") input.down(target, init);
        else if (request.action === "up") input.up(target, init);
        else if (request.action === "click") input.click(target, init, request.clickCount || 1);
        else if (request.action === "dblclick") input.click(target, init, 2);
        else if (request.action === "wheel") target.dispatchEvent(new window.WheelEvent("wheel", {bubbles: true, deltaX: request.deltaX, deltaY: request.deltaY}));
        await page.between();
    },
    async expect(page, request) {
        opened(page);
        let last = null;
        const met = await page.until(() => {
            last = assertion(page, request);
            if (last.error) throw new FakeError("error", last.error);
            return last.pass !== Boolean(request.negated);
        }, request.timeout);
        await page.between();
        return {pass: Boolean(met), actual: last ? serialized(last.actual) : null};
    },
    async state(page) {
        const window = page.window;
        return window ? {url: window.location.href, title: window.document.title,
            content: `<!DOCTYPE html>${window.document.documentElement.outerHTML}`} : {url: "about:blank", title: "", content: ""};
    },
    async defaults(page) {
        const listed = [...page.defaults.entries()].map(([answer, times]) => ({answer, times}));
        page.defaults.clear();
        return listed;
    },
    // The state's recording the page replays from its next open on, or null for the door's defaults.
    // A state opens as the recorder opens it, in a new browser context: with no storage kept from
    // the page's earlier openings.
    async replay(page, request) {
        page.recording = request.recording;
        page.reached = 0;
        page.storage = {};
        try {
            page.window?.localStorage.clear();
            page.window?.sessionStorage.clear();
        } catch {
            // The viewer frame's replayed refusal: its storage keeps nothing.
        }
    },
    // The test begins a state's step: from now on the page answers from that step's recording.
    async reach(page, request) {
        page.reached = request.step;
        page.stepEnded = false;
        page.taken.clear();
        page.epoch = "";
        page.epochs = new Set([""]);
        // An observed element whose recorded resize answer the new step changes is reported again.
        for (const each of page.observed) each.again();
    },
    // A test of a page that locks takes a shorter bound, so it need not spin for the whole of it.
    async bound(page, request) {
        page.taskBound = request.milliseconds;
    },
    // The test has taken the state's step it reached: within-step answers no longer apply.
    async end_step(page) {
        page.stepEnded = true;
    },
    // What the page asked since the last call, by step, expectation and key, each list sorted.
    async asked(page) {
        const listed = {};
        for (const [step, kinds] of page.asked) {
            listed[step] = Object.fromEntries(Object.entries(kinds).map(([kind, keys]) => [kind, [...keys].sort()]));
        }
        page.asked.clear();
        return listed;
    },
};

async function answer(request) {
    const operation = OPERATIONS[request.op];
    if (!operation) {
        throw new FakeError("unsupported", `${NAME}: ${request.op} is no request the fake browser serves (${NOTE}).`);
    }
    if (request.op === "new_page") return operation(request);
    const page = pageOf(request);
    use(page);
    return operation(page, request);
}

// Runs a script's source in the page as a classic script of its own, named `filename` in the stacks of
// what it calls; what it throws is thrown to the caller.
function runScript(window, source, filename) {
    window[PropertySymbol.evaluateScript](`(function () {\n${source}\n})`, {filename}).call(window);
}

// As a module, the DOM tier's harness (artifact-harness.cjs) opens a page in its own process.
module.exports = {FakePage, FakeError, use, runScript, NAME, NOTE};

if (require.main === module) {
    const lines = readline.createInterface({input: process.stdin});
    let queue = Promise.resolve();
    lines.on("line", (line) => {
        // The facade's answer to a routed request goes to it at once: the call that made the request
        // is still running, so it cannot wait its turn.
        if (line.startsWith('{"routeReply":')) {
            const reply = JSON.parse(line);
            const resolve = ROUTE_ANSWERS.get(reply.routeReply);
            ROUTE_ANSWERS.delete(reply.routeReply);
            if (resolve) resolve(reply.answer);
            return;
        }
        queue = queue.then(async () => {
            let request;
            try {
                request = JSON.parse(line);
            } catch (error) {
                process.stdout.write(JSON.stringify({id: 0, ok: false, error: {kind: "error", message: `${NAME}: a request was no JSON: ${error.message}`}}) + "\n");
                return;
            }
            let reply;
            try {
                reply = {id: request.id, ok: true, value: await answer(request)};
            } catch (error) {
                reply = {id: request.id, ok: false, error: {kind: error instanceof FakeError ? error.kind : "pageerror",
                    name: error?.name || "Error", message: error?.message !== undefined ? String(error.message) : String(error),
                    stack: error?.stack ? String(error.stack) : ""}};
            }
            const page = pages.get(request.page);
            reply.events = page ? page.events.splice(0) : [];
            process.stdout.write(JSON.stringify(reply) + "\n");
        });
    });
    lines.on("close", () => {
        for (const page of pages.values()) page.close();
        process.exit(0);
    });
}
