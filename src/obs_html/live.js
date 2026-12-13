((root, factory) => {
    const api = factory(root);
    if (typeof module === "object" && module.exports) module.exports = api;
    root.ObsHtmlLive = api;
})(typeof globalThis === "undefined" ? this : globalThis, root => {
    "use strict";

    // The live connection (features.py, live; artifact-ui.md, Live connection): where obs-html serve
    // --live served the page (its address carries an obs-live token over http), the page reads the
    // server's events, /obs-events on its own origin, with the browser's EventSource, which reconnects
    // by itself with the last event's id. `rows` lays front-matter fields over the notes
    // (obsArtifact.layLiveRows); `rebuilt` reloads the page, keeping its view, scroll and filter. The
    // band's item says live, reconnecting or standalone. spec/cli.md (Serving live) owns the server.
    const PARAMETER = "obs-live";
    const TEXT = {live: "Live", reconnecting: "Reconnecting", standalone: "Standalone", stale: "Reload"};

    // Pure: the events' address on the page's own origin, or null where no server served it live.
    const eventsUrl = ({protocol, origin, search}) => {
        const token = new URLSearchParams(search).get(PARAMETER);
        return /^https?:$/.test(protocol) && token ? `${origin}/obs-events?${PARAMETER}=${encodeURIComponent(token)}` : null;
    };

    // The stream: status(state) for each state of the connection, rows(data) and rebuilt() for its
    // events. Rows the page cannot read reload it as rebuilt does. A refused stream (CLOSED) is not
    // retried: the page is standalone.
    const connect = ({url, EventSource, status, rows, rebuilt}) => {
        if (typeof EventSource !== "function") {
            status("standalone");
            return {close() {}};
        }
        const source = new EventSource(url);
        status("reconnecting");
        source.addEventListener("open", () => status("live"));
        source.addEventListener("error", () => status(source.readyState === EventSource.CLOSED ? "standalone" : "reconnecting"));
        source.addEventListener("rows", event => {
            let data;
            try { data = JSON.parse(event.data); } catch { return rebuilt(); }
            rows(data);
        });
        source.addEventListener("rebuilt", () => rebuilt());
        return {close: () => source.close()};
    };

    if (typeof document === "undefined") return Object.freeze({eventsUrl, connect});

    // The page: the band's item, the state a reload keeps, and the connection once the page is ready.
    const key = () => `obs-live-kept:${root.location.pathname}`;
    const scroller = () => document.querySelector("[data-chapter-scroll]");
    const item = document.createElement("span");
    item.className = "live-status";
    item.setAttribute("role", "status");
    const show = state => {
        item.dataset.liveStatus = state;
        item.replaceChildren(TEXT[state]);
        if (state !== "stale") return;
        const reload = document.createElement("button");
        reload.type = "button";
        reload.className = "filter-pill";
        reload.textContent = TEXT.stale;
        reload.dataset.hoverHelp = "A newer build is ready; reloading keeps the view, scroll and filter";
        reload.addEventListener("click", () => { keep(); root.location.reload(); });
        item.replaceChildren(reload);
    };
    document.querySelector("[data-top-band-end]").prepend(item);
    show("standalone");
    // Screens ship this script too (features.py, live): there the item shows only where a server served
    // the page live (artifact-ui.md, Live connection).
    item.hidden = document.documentElement.dataset.layout !== "app" && !eventsUrl(root.location);

    const keep = () => {
        try {
            root.sessionStorage.setItem(key(), JSON.stringify({
                scroll: scroller().scrollTop, filter: root.obsArtifact.readerState().filterExpression,
            }));
        } catch (error) { root.obsCapabilities?.fail("live", `sessionStorage.setItem threw: ${error?.message || error}`); }
    };
    const restore = async () => {
        let kept;
        try {
            kept = JSON.parse(root.sessionStorage.getItem(key()) || "null");
            root.sessionStorage.removeItem(key());
        } catch { return; }
        if (!kept) return;
        if (typeof kept.filter === "string" && kept.filter) root.obsArtifact.setFilter(root.obsQuery.compile(kept.filter));
        await root.obsArtifact.whenChapterReady();
        if (Number.isFinite(kept.scroll)) scroller().scrollTop = kept.scroll;
    };
    // A page with changes of the reader's that a reload would lose waits for the reader's word.
    const rebuilt = () => {
        if (root.obsNotices?.has("changed-html")) return show("stale");
        keep();
        root.location.reload();
    };
    document.addEventListener("obs-html-ready", async () => {
        await restore();
        const url = eventsUrl(root.location);
        if (url) connect({url, EventSource: root.EventSource, status: state => { if (item.dataset.liveStatus !== "stale") show(state); },
            rows: data => { if (!root.obsArtifact.layLiveRows(data)) rebuilt(); }, rebuilt});
    });
    const api = Object.freeze({eventsUrl, connect, keep});
    root.obsLive = api;
    return api;
});
