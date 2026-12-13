"use strict";

// A progress cell's pure layer (src/obs_html/table.js, progressReading and progressTone;
// generic-tables.md, Progress): what a note's value and total show as, a bar's value and maximum
// with the value as text, or nothing where the value cannot show as a bar, and the bar's tone. No
// page: the runtime's only top-level use of the page is the canvas it measures text with.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const context = {document: {createElement: () => ({getContext: () => ({})})}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "src", "obs_html", "table.js"), "utf8"), context);
const {progressReading, progressTone} = context.obsDataTable;
const plain = value => JSON.parse(JSON.stringify(value));

// A fraction from 0 to 1 shows as a whole percentage.
assert.deepEqual(plain(progressReading(0.4)), {value: 0.4, max: 1, text: "40%"});
assert.deepEqual(plain(progressReading(0)), {value: 0, max: 1, text: "0%"});
assert.deepEqual(plain(progressReading(1)), {value: 1, max: 1, text: "100%"});
assert.deepEqual(plain(progressReading(0.125)), {value: 0.125, max: 1, text: "13%"});
// A count shows with its total.
assert.deepEqual(plain(progressReading(4, 10)), {value: 4, max: 10, text: "4 of 10"});
assert.deepEqual(plain(progressReading(0, 3)), {value: 0, max: 3, text: "0 of 3"});
assert.deepEqual(plain(progressReading(3, 3)), {value: 3, max: 3, text: "3 of 3"});
// A value it cannot show: no bar.
for (const args of [
    ["0.4"], [null], [undefined], [Number.NaN], [-0.1], [1.5], [Infinity],
    [11, 10], [-1, 10], ["4", 10], [4, 0], [4, -2], [4, "10"], [4, null], [4, Number.NaN], [4, 2.5],
]) {
    assert.equal(progressReading(...args), null, JSON.stringify(args));
}

// The tone: success or error where the state's value is listed, active otherwise; a list value
// reads as its text, so a number or a boolean front matter value matches its text.
assert.equal(progressTone("done", ["done"], ["failed"]), "success");
assert.equal(progressTone("failed", ["done"], ["failed", "blocked"]), "error");
assert.equal(progressTone("running", ["done"], ["failed"]), "active");
assert.equal(progressTone(undefined, ["done"], ["failed"]), "active");
assert.equal(progressTone(true, ["true"], undefined), "success");
assert.equal(progressTone("done", undefined, undefined), "active");
