"use strict";

// The live connection's client (src/obs_html/live.js; artifact-ui.md, Live connection): where the page
// connects, and what each event of the stream and each state of the browser's EventSource does. No
// page and no network: a stand-in EventSource records the address and fires what a test gives it,
// with the readyState values the HTML standard names.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.resolve(__dirname, "..");
vm.runInThisContext(fs.readFileSync(path.join(root, "src", "obs_html", "live.js"), "utf8"));
const live = globalThis.ObsHtmlLive;

// Where the page connects: its own origin, only over http(s) with an obs-live token.
assert.equal(live.eventsUrl({protocol: "http:", origin: "http://127.0.0.1:8765", search: "?obs-answers=a&obs-live=t%2B1"}),
    "http://127.0.0.1:8765/obs-events?obs-live=t%2B1");
assert.equal(live.eventsUrl({protocol: "file:", origin: "null", search: "?obs-live=t"}), null);
assert.equal(live.eventsUrl({protocol: "http:", origin: "http://127.0.0.1:1", search: "?obs-answers=a"}), null);
assert.equal(live.eventsUrl({protocol: "http:", origin: "http://127.0.0.1:1", search: "?obs-live="}), null);

class Source {
    static CONNECTING = 0;
    static OPEN = 1;
    static CLOSED = 2;
    constructor(url) {
        this.url = url;
        this.readyState = Source.CONNECTING;
        this.listeners = {};
        this.closed = false;
        Source.made.push(this);
    }
    addEventListener(type, listener) { (this.listeners[type] ||= []).push(listener); }
    close() { this.closed = true; this.readyState = Source.CLOSED; }
    fire(type, data, readyState) {
        if (readyState !== undefined) this.readyState = readyState;
        (this.listeners[type] || []).forEach(listener => listener(data === undefined ? {} : {data}));
    }
}
Source.made = [];

const seen = [];
const connection = live.connect({
    url: "http://127.0.0.1:1/obs-events?obs-live=t", EventSource: Source,
    status: state => seen.push(["status", state]),
    rows: data => seen.push(["rows", data]),
    rebuilt: () => seen.push(["rebuilt"]),
});
const [source] = Source.made;
assert.equal(source.url, "http://127.0.0.1:1/obs-events?obs-live=t");
assert.deepEqual(seen, [["status", "reconnecting"]], "connecting reads as reconnecting until the stream opens");
source.fire("open", undefined, Source.OPEN);
assert.deepEqual(seen.at(-1), ["status", "live"]);
source.fire("rows", JSON.stringify({changes: [{slug: "q", fields: {status: "done"}}]}));
assert.deepEqual(seen.at(-1), ["rows", {changes: [{slug: "q", fields: {status: "done"}}]}]);
source.fire("rebuilt", "{}");
assert.deepEqual(seen.at(-1), ["rebuilt"]);
source.fire("rows", "not json");
assert.deepEqual(seen.at(-1), ["rebuilt"], "rows the page cannot read reload it as rebuilt does");
source.fire("error", undefined, Source.CONNECTING);
assert.deepEqual(seen.at(-1), ["status", "reconnecting"], "the browser retries by itself");
source.fire("open", undefined, Source.OPEN);
source.fire("error", undefined, Source.CLOSED);
assert.deepEqual(seen.at(-1), ["status", "standalone"], "a refused stream is not retried");
assert.equal(Source.made.length, 1, "the browser reconnects, not the page");
connection.close();
assert.equal(source.closed, true);

// Without EventSource the page is standalone and opens nothing.
const without = [];
live.connect({url: "http://127.0.0.1:1/obs-events?obs-live=t", EventSource: undefined,
    status: state => without.push(state), rows() {}, rebuilt() {}});
assert.deepEqual(without, ["standalone"]);
