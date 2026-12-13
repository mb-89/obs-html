"use strict";

// The tree view's pure layer (src/obs_html/table.js, treeRows, keepAncestors and typeAheadIndex;
// generic-tables.md, Tree view): a view's rows placed under the rows their parent property links to,
// each later parent's "also under" row, the ancestors a filter keeps, and the row type-ahead moves to.
// No page: the runtime's only top-level use of the page is the canvas it measures text with, so a
// document stand-in that offers one loads it.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const context = {document: {createElement: () => ({getContext: () => ({})})}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "src", "obs_html", "table.js"), "utf8"), context);
const {treeRows, keepAncestors, typeAheadIndex} = context.obsDataTable;
const plain = value => JSON.parse(JSON.stringify(value));
const row = key => ({key, values: {"file.name": key}});
const placed = rows => plain(rows.map(item => [item.key, item.parentKey, item.depth, item.alsoUnder ?? ""]));

// Parents by row key: a root, its two children, a grandchild, and a note with two parents.
const parents = {a: [], b: ["a"], c: ["a"], d: ["b"], e: ["b", "c"]};
const rows = ["a", "b", "c", "d", "e"].map(row);
const tree = treeRows(rows, item => parents[item.key]);

// Each row under its first parent, with its depth; a later parent gets a row of its own right after
// the note's, keyed apart, under that parent, one level deeper, marked with the first parent.
assert.deepEqual(placed(tree), [
    ["a", "", 0, ""], ["b", "a", 1, ""], ["c", "a", 1, ""], ["d", "b", 2, ""],
    ["e", "b", 2, ""], ["e\u0000also\u0000c", "c", 2, "b"],
]);
// The "also under" row is the same note: its values and its note stay the row's.
const also = tree.find(item => item.alsoUnder);
assert.equal(also.values, rows[4].values);
assert.equal(also.alsoOf, "e");
// No row is a child of an "also under" row: its key is no row's parent.
assert.ok(!tree.some(item => item.parentKey === also.key));
// The rows given are left as they are.
assert.deepEqual(plain(rows.map(item => Object.keys(item))), rows.map(() => ["key", "values"]));

// A parent that is no row of the view is no parent: the row is a root, and a later parent that is
// a row becomes its first.
assert.deepEqual(placed(treeRows(["x", "y"].map(row), item => ({x: ["gone"], y: ["gone", "x"]})[item.key])), [
    ["x", "", 0, ""], ["y", "x", 1, ""],
]);
// A parent named twice is one parent, and a row is never its own parent.
assert.deepEqual(placed(treeRows(["p", "q"].map(row), item => ({p: ["p"], q: ["p", "p"]})[item.key])), [
    ["p", "", 0, ""], ["q", "p", 1, ""],
]);
// A cycle the build did not see (rows laid live) breaks where it closes: no row hangs, none loops.
const cycle = placed(treeRows(["m", "n"].map(row), item => ({m: ["n"], n: ["m"]})[item.key]));
assert.equal(cycle.filter(([, parent]) => !parent).length, 1);
assert.deepEqual(cycle.map(([key]) => key), ["m", "n"]);

// A filter keeps each match with its ancestors, in the rows' order, and nothing else.
assert.deepEqual(plain(keepAncestors(tree, [tree[3]]).map(item => item.key)), ["a", "b", "d"]);
// The "also under" row keeps its own parent's line.
assert.deepEqual(plain(keepAncestors(tree, [also]).map(item => item.key)), ["a", "c", "e\u0000also\u0000c"]);
assert.deepEqual(plain(keepAncestors(tree, []).map(item => item.key)), []);

// Type-ahead: the next row after the focused one whose label starts with the characters, case aside,
// wrapping round; a word of several characters may stay on the focused row.
const labels = ["Alpha", "beta", "Bravo", "alpine", "Charlie"];
assert.equal(typeAheadIndex(labels, 0, "b"), 1);
assert.equal(typeAheadIndex(labels, 1, "b"), 2);
assert.equal(typeAheadIndex(labels, 2, "b"), 1);
assert.equal(typeAheadIndex(labels, 0, "a"), 3);
assert.equal(typeAheadIndex(labels, 0, "al"), 0);
assert.equal(typeAheadIndex(labels, 0, "alpi"), 3);
assert.equal(typeAheadIndex(labels, 4, "z"), -1);
assert.equal(typeAheadIndex([], -1, "a"), -1);
