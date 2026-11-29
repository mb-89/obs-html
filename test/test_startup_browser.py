"""Startup: obs's spec artifact shows its first chapter before the rest loads.

The spec is opened as a reader sees it in Claude's preview, in the fake browser's recorded viewer
frame (test/browser/viewer.py, open_fake_viewer). The test reads the artifact's own marks and
startup measures, all set by src/obs_html/artifact-data.js on the page's clock: "obs-startup first
chapter shown", "obs-startup first chapter painted", "obs-startup interactive" (every startup
script has run; the deferred work starts after it) and "obs-startup ready", and the
"obs-startup <step>" measures.

The promise is proved by order, which no runner's speed changes (spec/design_input/quality.md,
Testing boundaries): the first chapter is shown before the artifact is interactive, so before
any deferred step, and no startup step starts between its being shown and its being painted.
A first chapter held back behind the rest fails, naming the steps that came first.

The second, FIRST_CHAPTER_MILLISECONDS, is real paint time, which no fake has: test/first_chapter.py
measures it in the one real Chromium, the median of five runs, on CI outside the suite.

It reuses the parity gate's build of the spec (test/test_parity_browser.py), made once per run.
"""
from pathlib import Path

import pytest

from test_parity_browser import spec_html  # noqa: F401  (the spec, built once per run)

FIRST_CHAPTER_MILLISECONDS = 1000
MARKS = {
    "shown": "obs-startup first chapter shown",
    "painted": "obs-startup first chapter painted",
    "interactive": "obs-startup interactive",
    "ready": "obs-startup ready",
}

# The artifact is ready (open_preview), so every mark it sets is set by then; the first chapter's
# paint follows its showing by two frames, so its mark is awaited (buffered: at once if set).
READ = """async (marks) => {
    await new Promise(resolve => new PerformanceObserver((list, observer) => {
        if (list.getEntriesByName(marks.painted).length) { observer.disconnect(); resolve(); }
    }).observe({type: "mark", buffered: true}));
    const mark = name => performance.getEntriesByName(name, "mark")[0]?.startTime ?? null;
    return {
        firstPaint: performance.getEntriesByName("first-paint")[0]?.startTime ?? null,
        ...Object.fromEntries(Object.entries(marks).map(([key, name]) => [key, mark(name)])),
        steps: performance.getEntriesByType("measure")
            .filter(entry => entry.name.startsWith("obs-startup "))
            .map(entry => ({name: entry.name.slice(12), start: entry.startTime, duration: entry.duration})),
    };
}"""


def order_failure(measured: dict) -> str:
    """Why the measured startup breaks its order, or "" where it holds (the module docstring)."""
    missing = [MARKS[key] for key in MARKS if measured.get(key) is None]
    if missing:
        return (f"test/test_startup_browser.py: the spec artifact set no {missing} mark while opening. Remedy: "
                "set them in src/obs_html/artifact-data.js as adapters/html/spec/artifact-ui.md says.")
    steps = measured["steps"]
    if measured["shown"] > measured["interactive"]:
        before = [step["name"] for step in steps if step["start"] < measured["shown"]]
        return (f"test/test_startup_browser.py: the spec artifact showed its first chapter after "
                f"{round(measured['shown'])} ms, after it was interactive ({round(measured['interactive'])} ms): the "
                f"first chapter waited for the rest. Steps started before it: {'; '.join(before)}. Remedy: show "
                "the first chapter as the startup scripts run (src/obs_html/artifact.js), not in work "
                "deferred to after obs-html-interactive (adapters/html/spec/artifact-ui.md).")
    between = [step["name"] for step in steps if measured["shown"] <= step["start"] < measured["painted"]]
    if between:
        return (f"test/test_startup_browser.py: the spec artifact started {between} after showing its first "
                f"chapter ({round(measured['shown'])} ms) and before painting it ({round(measured['painted'])} ms). "
                "Remedy: the startup paints the first chapter before its next step "
                "(src/obs_html/artifact-data.js, yieldSlice).")
    return ""


@pytest.mark.dom
def test_the_spec_artifact_shows_its_first_chapter_before_the_rest(tmp_path: Path, fake_page, spec_html: str) -> None:
    from browser.viewer import open_fake_viewer

    errors: list[str] = []
    _page, frame = open_fake_viewer(fake_page, tmp_path, errors, spec_html)
    measured = frame.evaluate(READ, MARKS)
    assert not errors, f"test/test_startup_browser.py: the spec artifact raised errors while opening: {errors}"
    failure = order_failure(measured)
    assert not failure, failure
