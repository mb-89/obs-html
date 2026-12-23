"""The chapter sweep: open every chapter of a built artifact and scroll through it, in pages of the one Chromium.

Reader: a test that checks every chapter of an artifact opens and settles, and whoever compares
an artifact's screenshots before and after a change that should not change what it shows.

``sweep`` takes what gives it a page at a viewport: in a test, a lease of the one full Chromium
(test/conftest.py, ``reader_browser`` and ``sweep_phone_browser``); from the command line, a
context of a browser it launches. It opens an artifact at each viewport (VIEWPORTS: a desktop and
a phone) without and with ``prefers-reduced-motion: reduce`` (MOTIONS), each pair in a page of
its own. For each chapter of ``obsArtifact.navigationChapters()`` it calls ``activateChapter``,
awaits ``whenChapterReady()`` and scrolls the chapter scroller (``[data-chapter-scroll]``) one
viewport at a time, waiting two animation frames per step. Each console error and uncaught page
error is reported. Each step runs in the page as a task of its own and the sweep waits for its answer
with a timeout Playwright keeps outside the page, so where the page's main thread locks, the
step's wait ends at its bound and names the chapter, step, viewport and motion preference it was
on, and the sweep closes that page, which ends its renderer; the browser and the next sweep go on.
The sweep also notes how long each page took to open, from its lease to its chapter list; with
``stall``, a step after that which runs past ``stall`` times that time fails the same way, so a
locked page fails at a bound that a busy host stretches as it stretches the opening.

With ``screenshots``, each step is saved as ``<folder>/<viewport>/<motion>/<NN>-<chapter>-<step>.png``;
``compare`` counts the pixels that differ between two such folders. From the adapter's folder:

    uv run python test/chapter_sweep.py <artifact.html>... --screenshots <folder> [--compare <before>]
"""
import argparse
import dataclasses
import functools
import json
import sys
import time
from pathlib import Path

# The emulated motion preferences the sweep opens an artifact with: none, and reduced motion.
MOTIONS = ("no-preference", "reduce")
# The viewports the sweep opens an artifact at, by name: each one's size and whether it is a phone,
# a phone's context (test/conftest.py, PHONE_CONTEXT) at device scale 1 (PHONE_SCALE). The phone
# is an iPhone 13's.
VIEWPORTS = {
    "desktop": ({"width": 1280, "height": 720}, False),
    "phone": ({"width": 390, "height": 844}, True),
}
# The sweep's phone draws at device scale 1, not the phone pool's 3: it looks for a page that
# stops answering and for console errors, not at pixels a person reads, and three times the
# scale draws nine times the pixels on every scroll step.
PHONE_SCALE = 1
# The multiple of a page's own opening time a sweep with a stall bound lets one step after it take.
STALL = 10
# Resolves once the artifact has started, at once if it has; rejects on a failed startup.
READY = """() => new Promise((resolve, reject) => {
    if (document.documentElement.dataset.artifactStatus === "ready") return resolve();
    document.addEventListener("obs-html-ready", () => resolve(), {once: true});
    globalThis.obsHtmlReady?.catch((error) => reject(new Error(String(error))));
})"""
# Opens a chapter and waits until the reader says it is ready; returns the scroller's step count.
OPEN = """async (slug) => {
    await obsArtifact.activateChapter(slug);
    await obsArtifact.whenChapterReady();
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const scroller = document.querySelector("[data-chapter-scroll]");
    return scroller ? Math.max(1, Math.ceil(scroller.scrollHeight / Math.max(1, scroller.clientHeight))) : 1;
}"""
# Scrolls the chapter scroller to its step-th viewport and lets two frames run.
SCROLL = """async (step) => {
    const scroller = document.querySelector("[data-chapter-scroll]");
    if (scroller) scroller.scrollTop = step * scroller.clientHeight;
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
}"""


@dataclasses.dataclass
class Swept:
    """What one sweep of an artifact saw: the chapters it finished and the errors the page reported,
    by (viewport, motion preference), and, where it did not finish, why and the step it was on."""
    artifact: Path
    chapters: dict[tuple[str, str], list[str]]
    errors: list[tuple[str, str, str]]
    failure: str | None

    def problems(self) -> list[str]:
        """Each thing that fails the sweep, as a message naming the artifact, the viewport and the
        motion preference."""
        where = f"test/chapter_sweep.py: {self.artifact.name}"
        found = [f"{where}: {self.failure}"] if self.failure else []
        return found + [f"{where} ({viewport}, prefers-reduced-motion: {motion}): console error: {error}"
                        for viewport, motion, error in self.errors]


# Starts ``step`` (a function's source) on ``argument`` in the page as a task of its own (a message
# posted to itself), so the call that starts it returns even where the step then locks the page's main thread; its answer lands in
# globalThis.__chapterSweep. The step's source is part of the evaluated function, not an eval in the
# page, which the artifact's content security policy refuses.
START = """(argument) => {{
    const step = {step};
    globalThis.__chapterSweep = undefined;
    const channel = new MessageChannel();
    channel.port1.onmessage = async () => {{
        try {{
            globalThis.__chapterSweep = {{value: await step(argument)}};
        }} catch (error) {{
            globalThis.__chapterSweep = {{error: String(error)}};
        }}
    }};
    channel.port2.postMessage(null);
}}"""
ANSWER = "() => globalThis.__chapterSweep"


class Stopped(Exception):
    """A step of the sweep got no answer within its bound, or its page failed."""


def sweep(new_page, artifact: Path, timeout: float, motions=MOTIONS, screenshots: Path | None = None,
          viewports=tuple(VIEWPORTS), stall: float | None = None) -> Swept:
    """Sweep ``artifact`` at each of ``viewports`` with each of ``motions``, each pair in a page
    ``new_page(viewport_name, size)`` gives, within ``timeout`` seconds and, with ``stall``, each
    step after a page opened within ``stall`` times the seconds that page took to open."""
    from playwright.sync_api import Error as PlaywrightError

    from browser.fake_page import FakeBrowserError

    # A page of the fake browser fails as a FakeBrowserError (FakeTimeoutError on a wait unanswered
    # within its bound), a page of Chromium as Playwright's Error.
    PlaywrightError = (PlaywrightError, FakeBrowserError)
    artifact = Path(artifact)
    deadline = time.monotonic() + timeout
    chapters = {(viewport, motion): [] for viewport in viewports for motion in motions}
    errors: list[tuple[str, str, str]] = []
    remedy = ("A loop or wait on the page's main thread never ended there. Remedy: open that chapter with the "
              "same motion preference and pause the page in DevTools (CDP Debugger.pause) to see the stack")
    for viewport in viewports:
        for motion in motions:
            started = time.monotonic()
            page = new_page(viewport, VIEWPORTS[viewport][0])
            page.on("console", lambda message, v=viewport, m=motion: message.type == "error"
                    and errors.append((v, m, message.text)))
            page.on("pageerror", lambda error, v=viewport, m=motion: errors.append((v, m, str(error))))
            page.emulate_media(reduced_motion=motion)
            state = {"place": "opening the artifact", "opening": None}

            def run(step: str, argument=None, doing: str | None = None, slug: str | None = None,
                    v=viewport, m=motion, state=state):
                if slug is not None:
                    state["place"] = f"chapter {slug!r} ({v}, prefers-reduced-motion: {m}), {doing}"
                bound = deadline
                if stall is not None and state["opening"] is not None:
                    bound = min(deadline, time.monotonic() + stall * state["opening"])
                try:
                    page.evaluate(START.format(step=step), argument)
                    answer = page.wait_for_function(ANSWER, timeout=max(1, (bound - time.monotonic()) * 1000))
                    # A fake page answers the value; a Chromium page a handle to it.
                    answer = answer.json_value() if hasattr(answer, "json_value") else answer
                except PlaywrightError as error:
                    if "Timeout" not in type(error).__name__ and "Timeout" not in str(error):
                        raise Stopped(f"the sweep stopped at {state['place']}: {str(error).splitlines()[0]}") from None
                    if bound < deadline:
                        raise Stopped(f"the page stopped answering at {state['place']}: no answer within {stall:g} "
                                      f"times the page's opening time of {state['opening']:.2f} s. {remedy}") from None
                    raise Stopped(f"did not finish within {timeout:g} s; the page stopped answering at "
                                  f"{state['place']}. {remedy}") from None
                if "error" in answer:
                    raise Stopped(f"the sweep stopped at {state['place']}: {answer['error']}")
                return answer.get("value")

            try:
                page.goto(artifact.resolve().as_uri(), timeout=max(1, (deadline - time.monotonic()) * 1000))
                run(READY)
                slugs = run("() => obsArtifact.navigationChapters().map((chapter) => chapter.slug)")
                state["opening"] = time.monotonic() - started
                for number, slug in enumerate(slugs, 1):
                    steps = run(OPEN, slug, "opening it", slug)
                    for step in range(steps):
                        run(SCROLL, step, f"scrolling to step {step + 1} of {steps}", slug)
                        if screenshots:
                            folder = screenshots / viewport / motion
                            folder.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=folder / f"{number:02d}-{slug}-{step}.png", animations="disabled",
                                            caret="hide")
                    chapters[(viewport, motion)].append(slug)
            except Stopped as stopped:
                # Closing the page ends its renderer, locked or not; the lease gives back a closed page.
                page.close(run_before_unload=False)
                return Swept(artifact, chapters, errors, str(stopped))
    return Swept(artifact, chapters, errors, None)


def compare(before: Path, after: Path) -> dict[str, int | None]:
    """For each screenshot in either folder, by its path below it, the number of differing pixels;
    None where only one folder holds it or the sizes differ."""
    from PIL import Image, ImageChops

    names = {path.relative_to(folder).as_posix() for folder in (before, after) for path in folder.rglob("*.png")}
    counts = {}
    for name in sorted(names):
        if not (before / name).is_file() or not (after / name).is_file():
            counts[name] = None
            continue
        with Image.open(before / name) as old, Image.open(after / name) as new:
            if old.size != new.size:
                counts[name] = None
                continue
            difference = ImageChops.difference(old.convert("RGB"), new.convert("RGB")).convert("L")
            counts[name] = sum(difference.point(lambda value: 255 if value else 0).histogram()[255:])
    return counts


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("artifacts", nargs="*", type=Path)
    parser.add_argument("--motion", choices=MOTIONS, action="append",
                        help="the motion preference to sweep with; both where none is named")
    parser.add_argument("--viewport", choices=VIEWPORTS, action="append",
                        help="the viewport to sweep at; each where none is named")
    parser.add_argument("--timeout", type=float, default=120, help="seconds one artifact's sweep may take")
    parser.add_argument("--screenshots", type=Path, help="save each step's screenshot below this folder")
    parser.add_argument("--compare", type=Path, help="count differing pixels against this earlier --screenshots folder")
    options = parser.parse_args(arguments)
    viewports = options.viewport or list(VIEWPORTS)
    motions = options.motion or list(MOTIONS)
    if not options.artifacts:
        parser.error("name at least one artifact")
    if options.compare and not options.screenshots:
        parser.error("--compare needs --screenshots")
    from playwright.sync_api import sync_playwright

    import conftest

    problems = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=conftest._full_chromium())

        def new_page(viewport: str, size: dict):
            context = ({**conftest.PHONE_CONTEXT, "device_scale_factor": PHONE_SCALE}
                       if VIEWPORTS[viewport][1] else {})
            return browser.new_context(viewport=size, **context).new_page()

        for artifact in options.artifacts:
            folder = options.screenshots / artifact.stem if options.screenshots else None
            swept = sweep(new_page, artifact, options.timeout, motions, folder, viewports)
            problems += swept.problems()
            print(f"{artifact.name}: " + ", ".join(f"{viewport} {motion} {len(done)} chapters"
                                                    for (viewport, motion), done in swept.chapters.items())
                  + (", failed" if swept.problems() else ""))
        browser.close()
    if options.compare:
        counts = compare(options.compare, options.screenshots)
        differing = {name: count for name, count in counts.items() if count != 0}
        for name, count in differing.items():
            print(f"{name}: {'missing or resized' if count is None else f'{count} pixels differ'}")
        print(f"compared {len(counts)} screenshots, {len(differing)} differ")
        problems += ["screenshots differ"] if differing else []
    print("\n".join(problems), file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
