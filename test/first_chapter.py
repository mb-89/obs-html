"""Judge the spec artifact's first chapter on CI: the median of RUNS runs alone against its second.

Reader: whoever reads or changes how CI checks that obs's spec artifact shows its first chapter
within a second (spec/artifact-ui.md), and CI's `first chapter` job (.github/workflows/release-tests.yml),
which runs it outside the suite.

It measures the spec artifact itself, in the one real Chromium, as no test does (the suite's tests
run on the fake browser; test/test_startup_browser.py proves the startup's order there). Each of
its RUNS runs is a process of its own (`--once`): it builds the spec once per run folder (the
core's test/spec_build.py, RUN_FOLDER), opens it in Claude's preview frame (test/preview.py) in full
Chromium, reads the artifact's own startup marks (test_startup_browser.py's READ) and prints its
painted time, the budget and whether its order held. It prints every run's painted time and their
median (statistics.median: the middle time of an odd count), judges the median against the budget
(verdict: over it, not at it, misses), and names its own time. On GitHub Actions it also writes
one annotation titled TITLE.

While BLOCKING is false nothing it finds fails it: a missed median is a warning, and a run that
failed (the test's order or errors, which the suite's shards judge as well) or recorded no time is
an error annotation, and it exits 0. Once BLOCKING is true either fails it, and CI's `check`,
which needs its job, fails with it.

    uv run python test/first_chapter.py
"""
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ADAPTER = Path(__file__).resolve().parents[1]
TEST = "test/first_chapter.py --once"
RUNS = 5
TITLE = "obs first chapter"
RUN_FOLDER = "OBS_SPEC_BUILD"  # the core's test/spec_build.py's RUN_FOLDER
PAINTED = "startup painted ms"
BUDGET = "startup first chapter budget ms"

# Warn-only for now. It becomes blocking (True) after five runs on main in a row whose median is
# under the budget; a later work issue flips it, nothing flips it on its own.
BLOCKING = False


def median(times: list[float]) -> float:
    """The median of the runs' painted times: the middle one of an odd count."""
    return statistics.median(times)


def verdict(median_ms: float, budget_ms: float, blocking: bool) -> str:
    """``pass`` at or under the budget; over it ``fail`` where blocking, else ``warn``."""
    if median_ms <= budget_ms:
        return "pass"
    return "fail" if blocking else "warn"


def once(folder: Path) -> dict:
    """One run in this process: the spec built into ``folder``, opened in full Chromium in the
    preview frame; its painted time, the budget and the order's failure ("" where it held)."""
    import types

    from playwright.sync_api import sync_playwright

    sys.path.insert(0, str(ADAPTER / "test"))
    import conftest
    from preview import open_preview
    from spec_artifact import spec_artifact
    from test_startup_browser import FIRST_CHAPTER_MILLISECONDS, MARKS, READ, order_failure

    os.environ[RUN_FOLDER] = str(folder)
    html = spec_artifact(types.SimpleNamespace(getbasetemp=lambda: folder,
                                               mktemp=lambda name, numbered=True: Path(tempfile.mkdtemp(dir=folder)))
                         ).read_text(encoding="utf-8")
    errors: list[str] = []
    conftest.install_test_packages()  # It runs without pytest, whose session start installs them.
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=conftest._full_chromium())
        try:
            _page, frame = open_preview(Path(tempfile.mkdtemp(dir=folder)), browser, errors, html, "null-origin")
            measured = frame.evaluate(READ, MARKS)
        finally:
            browser.close()
    failure = "; ".join(errors) or order_failure(measured)
    return {PAINTED: measured.get("painted"), BUDGET: FIRST_CHAPTER_MILLISECONDS, "failure": failure}


def measure(run: int, folder: Path, environment: dict[str, str]) -> tuple[float | None, float | None, str]:
    """One run alone, in a process of its own: its painted time, its budget (None where not recorded)
    and its failure."""
    result = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--once", str(folder)],
                            cwd=ADAPTER, env=environment, capture_output=True, text=True)
    lines = result.stdout.strip().splitlines()
    try:
        recorded = json.loads(lines[-1])
    except (IndexError, ValueError):
        return None, None, (result.stdout + result.stderr).strip()[-2000:] or f"run {run} printed nothing"
    painted, budget = (float(recorded[name]) if recorded.get(name) is not None else None for name in (PAINTED, BUDGET))
    failure = recorded.get("failure") or ("" if result.returncode == 0 else result.stderr.strip()[-2000:])
    return painted, budget, failure


def judge(runs: list[tuple[float | None, float | None, str]], blocking: bool,
          seconds: float, actions: bool) -> tuple[list[str], int]:
    """The lines to print for the runs and the exit code; ``actions`` adds TITLE's annotation."""
    lines = [f"first chapter: run {index} painted {'no time' if painted is None else f'{painted:.0f} ms'}"
             for index, (painted, _budget, _failure) in enumerate(runs, 1)]
    failed = [index for index, (painted, budget, failure) in enumerate(runs, 1)
              if failure or painted is None or budget is None]
    for index in failed:
        lines.append(f"first chapter: run {index} failed: {runs[index - 1][2] or 'it recorded no time'}")
    if failed:
        summary = (f"test/first_chapter.py: runs {failed} of {TEST} failed or recorded no time, so "
                   f"no median is judged. Remedy: run `uv run python {TEST} FOLDER` here.")
        state = "fail" if blocking else "error"
    else:
        times = [painted for painted, _budget, _failure in runs]
        middle, budget = median(times), max(budget for _painted, budget, _failure in runs)
        state = verdict(middle, budget, blocking)
        summary = (f"test/first_chapter.py: the spec artifact painted its first chapter in a median "
                   f"{middle:.0f} ms of {len(times)} runs alone ({', '.join(f'{t:.0f}' for t in times)} ms), "
                   f"{'within' if state == 'pass' else 'over'} its {budget:.0f} ms budget"
                   + ("" if state == "pass" else
                      f"; {'blocking' if blocking else 'warn-only'} (test/first_chapter.py, BLOCKING)"))
    summary += f"; the step took {seconds:.0f} s."
    lines.append(summary)
    if actions:
        level = {"pass": "notice", "warn": "warning", "error": "error", "fail": "error"}[state]
        lines.append(f"::{level} title={TITLE}::{summary}")
    return lines, 1 if state == "fail" else 0


def main(environment: dict[str, str] = os.environ, clock=time.monotonic, run=measure) -> int:
    started = clock()
    with tempfile.TemporaryDirectory(prefix="obs-first-chapter-") as folder:
        runs = [run(index, Path(folder), dict(environment)) for index in range(1, RUNS + 1)]
    lines, code = judge(runs, BLOCKING, clock() - started, environment.get("GITHUB_ACTIONS") == "true")
    print("\n".join(lines), flush=True)
    return code


if __name__ == "__main__":
    if sys.argv[1:2] == ["--once"]:
        print(json.dumps(once(Path(sys.argv[2]))), flush=True)
        raise SystemExit(0)
    raise SystemExit(main())
