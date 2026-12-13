// Canary of the live connection (features.py, live): whether obs-html serve --live served this page
// (its URL carries the obs-live token over http), so the page follows the server's builds (live.js).
// Elsewhere it stays silent: the page is standalone, as every artifact is, and its band says so.
globalThis.obsCapabilities.canary({
    key: "live", feature: "Live connection",
    blocks: "following the server's builds, so the page shows the data it carries",
    remedy: "Open the URL obs-html serve --live prints to follow the vault's changes.",
    probe({view}) {
        const {protocol, search, origin, pathname} = view.location;
        return /^https?:$/.test(protocol) && new URLSearchParams(search).get("obs-live")
            ? {allowed: true, observation: `served live by obs-html serve at ${origin}${pathname}`}
            : {allowed: undefined, observation: "not served live; the page is standalone"};
    },
});
