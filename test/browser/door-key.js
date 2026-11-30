// An element's key in the browser door (test/browser/browser-door.md, Recording and replay): the
// id of its nearest ancestor that has one, then its tag and position among its siblings of that tag
// below it, as `#<id> > div:2 > span:1` (positions count from 1). An element outside the document
// starts at its topmost ancestor's tag instead of an id. The fake browser keys its default answers
// and its replayed answers by it; the recorder (test/browser/door.py) loads the same file into the
// one Chromium, and finds the element a key names with doorElement.
//
// A table row the runtime names keeps that name, as `tr@<data-row-key>`, `tr@detail=<data-detail-owner>`
// or `tr@node=<data-node-id>` (a pipe table's row),
// so a sort, a grouping or an opened row's detail moves no other row's key; an unnamed row's position
// counts its unnamed siblings only. A step's answers are those after it, so a row that moved within the
// step is still found by the name it has after it. A paper sheet is named by its chapter and its place
// among that chapter's sheets, `section@sheet=<data-page-chapter>:<n>`, before any id it carries: the
// paged reader and the print book give a sheet its chapter as they create it and its id (`#pdf-home`)
// only once the book is laid out, so what is read while a book is built keeps its key after it.
"use strict";

function sheetName(element) {
    const chapter = element.classList?.contains("paper-sheet") ? element.getAttribute("data-page-chapter") : null;
    if (chapter === null) return null;
    let place = 1;
    for (let sibling = element.previousElementSibling; sibling; sibling = sibling.previousElementSibling) {
        if (sibling.classList?.contains("paper-sheet") && sibling.getAttribute("data-page-chapter") === chapter) place += 1;
    }
    return `sheet=${chapter}:${place}`;
}

// Whether an element is named (doorName gives it a name), without working its name out: the cheap test
// the positions of its unnamed siblings are counted by.
function isNamed(element) {
    const tag = element.localName;
    if (tag !== "tr" && tag !== "section") return false;
    if (tag === "tr") {
        return element.hasAttribute("data-row-key") || element.hasAttribute("data-detail-owner")
            || element.hasAttribute("data-node-id");
    }
    return element.hasAttribute("data-page-chapter") && Boolean(element.classList?.contains("paper-sheet"));
}

function doorName(element) {
    if (!element.getAttribute) return null;
    const sheet = sheetName(element);
    if (sheet !== null) return sheet;
    if (element.localName !== "tr") return null;
    const row = element.getAttribute("data-row-key");
    if (row) return row;
    const owner = element.getAttribute("data-detail-owner");
    if (owner) return `detail=${owner}`;
    const node = element.getAttribute("data-node-id");
    return node ? `node=${node}` : null;
}

function doorKey(element) {
    const parts = [];
    let current = element;
    while (current && current.nodeType === 1) {
        if (current.id && !(current.localName === "section" && isNamed(current))) {
            parts.unshift(`#${current.id}`);
            return parts.join(" > ");
        }
        const tag = current.localName;
        const parent = current.parentElement;
        const name = isNamed(current) ? doorName(current) : null;
        if (name !== null) {
            parts.unshift(`${tag}@${name}`);
            current = parent;
            continue;
        }
        let position = 1;
        if (parent) {
            // A select is found among its siblings by a mark it carries, not by identity alone:
            // happy-dom's children hold a select as the Proxy it wraps the element in, while a
            // method of the select (getBoundingClientRect) sees the element itself. Any other
            // element is found by identity: a mark on every element made each key several times slower.
            const mark = tag === "select" ? Symbol("door-key") : null;
            if (mark) current[mark] = true;
            for (const sibling of parent.children) {
                if (sibling === current || (mark && sibling[mark])) break;
                if (sibling.localName === tag && !isNamed(sibling)) position += 1;
            }
            if (mark) delete current[mark];
        }
        parts.unshift(`${tag}:${position}`);
        current = parent;
    }
    return parts.join(" > ");
}

// The element of `document` a key names, or null where none has it: the inverse of doorKey for an
// element in the document.
function doorElement(key, document) {
    const parts = String(key).split(" > ");
    let current = null;
    let index = 0;
    if (parts[0].startsWith("#")) {
        current = document.getElementById(parts[0].slice(1));
        if (!current) return null;
        index = 1;
    }
    for (; index < parts.length; index += 1) {
        const children = current ? [...current.children] : [document.documentElement];
        const named = parts[index].indexOf("@");
        if (named > 0) {
            const tag = parts[index].slice(0, named);
            const name = parts[index].slice(named + 1);
            current = children.find((child) => child.localName === tag && doorName(child) === name) || null;
            if (!current) return null;
            continue;
        }
        const separator = parts[index].lastIndexOf(":");
        const tag = parts[index].slice(0, separator);
        const position = Number(parts[index].slice(separator + 1));
        current = children.filter((child) => child.localName === tag && !isNamed(child))[position - 1] || null;
        if (!current) return null;
    }
    return current;
}

if (typeof module === "object" && module.exports) module.exports = {doorKey, doorElement};
