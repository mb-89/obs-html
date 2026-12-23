"""Name each expectation whose recorded answer changed (test/browser/browser-door.md, When hot tests run).

Reader: whoever has recorded states anew and asks which answers changed.

Run it after `uv run python test/browser/record.py`, before committing. It
compares each recording in the tree with the one the commit holds (``git show HEAD:<path>``) and
names, by state, step and expectation, each answer that differs, so a changed page
is told from a changed digest. Numbers that differ by
at most TOLERANCE pixels count as equal: Chromium's column widths jitter by up to 2 px between
recordings of one tree. Exit status 1 when an answer changed, 0 otherwise.

    uv run python test/browser/answers_changed.py
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BROWSER = Path(__file__).parent
ROOT = BROWSER.parents[1]
if str(ROOT / "test") not in sys.path:
    sys.path.insert(0, str(ROOT / "test"))
RECORDINGS = BROWSER / "recordings"
# What is the browser's answer in a recording, by step; the rest says what was asked.
SKIPPED = {"step", "asked"}
# Chromium's column widths jitter by up to 2 px between two readings of one page, and a symbol the
# page's font lacks is up to 2.3 px wider in one host's fallback font than in another's.
TOLERANCE = 3


def same(before, after) -> bool:
    if isinstance(before, bool) or isinstance(after, bool):
        return before == after
    if isinstance(before, (int, float)) and isinstance(after, (int, float)):
        return abs(before - after) <= TOLERANCE
    if isinstance(before, dict) and isinstance(after, dict):
        return before.keys() == after.keys() and all(same(before[key], after[key]) for key in before)
    if isinstance(before, list) and isinstance(after, list):
        return len(before) == len(after) and all(same(b, a) for b, a in zip(before, after))
    return before == after


def changed(name: str, before: dict | None, after: dict | None) -> list[str]:
    """Each expectation of the state ``name`` whose answer differs between the two recordings."""
    if before is None or after is None:
        return [f"state {name}: the recording is {'new' if before is None else 'gone'}"]
    found = []
    steps = {answer["step"]: answer for answer in before.get("answers", [])}
    for answer in after.get("answers", []):
        old = steps.pop(answer["step"], None)
        if old is None:
            found.append(f"state {name}, step {answer['step']}: the step is new")
            continue
        for expectation in sorted((answer.keys() | old.keys()) - SKIPPED):
            mine, theirs = old.get(expectation), answer.get(expectation)
            if isinstance(mine, dict) and isinstance(theirs, dict):
                found += [f"state {name}, step {answer['step']}, {expectation}, key {key}: committed "
                          f"{mine.get(key)!r}, Chromium answered {theirs.get(key)!r}"
                          for key in sorted(mine.keys() | theirs.keys()) if not same(mine.get(key), theirs.get(key))]
            elif not same(mine, theirs):
                found.append(f"state {name}, step {answer['step']}, {expectation}: committed {mine!r}, "
                             f"Chromium answered {theirs!r}")
    found += [f"state {name}, step {step}: the step is gone" for step in sorted(steps)]
    return found


def committed(path: Path) -> dict[str, dict]:
    from browser import book

    shown = subprocess.run(["git", "show", f"HEAD:{path.relative_to(ROOT).as_posix()}"], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8")
    return book.unpack(shown.stdout) if shown.returncode == 0 else {}


def main() -> int:
    from browser import book

    found = []
    for path in sorted(RECORDINGS.glob("*.txt")):
        before, after = committed(path), book.unpack(path.read_text(encoding="utf-8"))
        for name in sorted(before.keys() | after.keys()):
            found += changed(name, before.get(name), after.get(name))
    if found:
        print("test/browser/answers_changed.py: these answers differ from the committed recordings:", *found,
              "Remedy: where the page changed, commit the recordings `uv run python test/browser/record.py` wrote; "
              "where Chromium drifted, make the fake and the expectations follow it "
              "(test/browser/browser-door.md, When hot tests run).", sep="\n")
        return 1
    print("test/browser/answers_changed.py: every committed answer is the one Chromium gives.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
