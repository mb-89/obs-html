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
// step is still found by the name it has after it.
"use strict";

function doorName(element) {
    if (element.localName !== "tr" || !element.getAttribute) return null;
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
        if (current.id) {
            parts.unshift(`#${current.id}`);
            return parts.join(" > ");
        }
        const tag = current.localName;
        const parent = current.parentElement;
        const name = doorName(current);
        if (name !== null) {
            parts.unshift(`${tag}@${name}`);
            current = parent;
            continue;
        }
        let position = 1;
        if (parent) {
            // The element is found among its siblings by a mark it carries, not by identity alone:
            // happy-dom's children hold a select as the Proxy it wraps the element in, while a
            // method of the select (getBoundingClientRect) sees the element itself.
            const mark = Symbol("door-key");
            current[mark] = true;
            for (const sibling of parent.children) {
                if (sibling === current || sibling[mark]) break;
                if (sibling.localName === tag && doorName(sibling) === null) position += 1;
            }
            delete current[mark];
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
        current = children.filter((child) => child.localName === tag && doorName(child) === null)[position - 1] || null;
        if (!current) return null;
    }
    return current;
}

if (typeof module === "object" && module.exports) module.exports = {doorKey, doorElement};
