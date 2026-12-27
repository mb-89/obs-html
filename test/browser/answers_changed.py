"""Name each expectation whose recorded answer changed (test/browser/browser-door.md, When hot tests run).

Reader: whoever changes the page's code and asks what it moves in the browser.

Copy test/browser/recordings before the change, or take the folder of another checkout, and record
again after it (`uv run python test/browser/record.py`). It compares the two folders and names, by
state, step and expectation, each answer that differs, so a changed page is told from a changed
digest. Numbers that differ by at most TOLERANCE pixels count as equal: Chromium's column widths jitter by
up to 2 px between recordings of one tree. It judges nothing, for a wanted change moves answers too: exit status
0 where it compared, 2 where it could not, and then it says NOT COMPARED and why. CI's job ``moved`` runs it
against main's answers, whose folder names in ``commit`` and ``image`` where they come from.

    uv run python test/browser/answers_changed.py BEFORE [IMAGE [COMMIT OF MAIN BELOW]]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BROWSER = Path(__file__).parent
ROOT = BROWSER.parents[1]
if str(ROOT / "test") not in sys.path:
    sys.path.insert(0, str(ROOT / "test"))
RECORDINGS = BROWSER / "recordings"
# What is the browser's answer in a recording, by step; the rest says what was asked.
SKIPPED = {"step", "asked"}
# Chromium's column widths jitter by up to 2 px between two readings of one page.
TOLERANCE = 2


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
                found += [f"state {name}, step {answer['step']}, {expectation}, key {key}: before "
                          f"{mine[key]!r}, Chromium answered {theirs[key]!r}"
                          for key in sorted(mine.keys() & theirs.keys()) if not same(mine[key], theirs[key])]
                # A key on one side only is an element that came or went, or one that only one page asked of.
                if apart := mine.keys() ^ theirs.keys():
                    found.append(f"state {name}, step {answer['step']}, {expectation}: {len(theirs.keys() - mine.keys())} "
                                 f"keys are new and {len(mine.keys() - theirs.keys())} gone, such as {min(apart)}")
            elif not same(mine, theirs):
                found.append(f"state {name}, step {answer['step']}, {expectation}: before {mine!r}, "
                             f"Chromium answered {theirs!r}")
    found += [f"state {name}, step {step}: the step is gone" for step in sorted(steps)]
    return found


def report(before: dict[str, dict], after: dict[str, dict], most: int = 200) -> str:
    """What moved between two sets of recordings, by state, as Markdown: the numbers first, then the first
    ``most`` answers."""
    found = {name: lines for name in sorted(before.keys() | after.keys())
             if (lines := changed(name, before.get(name), after.get(name)))}
    if not found:
        return f"No answer of Chromium moved in {len(after)} states."
    lines = [line for each in found.values() for line in each]
    return "\n".join([f"{len(lines)} answers of Chromium moved in {len(found)} of {len(after)} states.", "",
                      "| State | Answers |", "|---|---|",
                      *(f"| {name} | {len(each)} |" for name, each in sorted(found.items(), key=lambda pair: -len(pair[1]))),
                      "", f"The first {min(most, len(lines))}:", "", "```text", *(line[:300] for line in lines[:most]), "```"])


def origin(folder: Path, image: str, below: str = "") -> str:
    """Where the answers in ``folder`` come from, by its files ``commit`` and ``image``, as sentences: nothing
    where it names no commit; ``image`` is this run's, and ``below`` the commit of main that it stands on."""
    commit, theirs = ((folder / name).read_text(encoding="utf-8").strip() if (folder / name).is_file() else ""
                      for name in ("commit", "image"))
    if not commit:
        return ""
    images = "" if not image else f" Both were taken on the image {image}." if theirs == image else (
        f" They were taken on the image {theirs or 'of no known name'}, these on {image}: other fonts move answers too.")
    apart = "" if below in ("", commit) else (
        f" This commit stands on main at {below}, so what main changed between the two shows below too.")
    return f"Compared with main at {commit}.{apart}{images}\n\n"


def compared(folder: Path, image: str = "", below: str = "") -> str:
    """The report on the recordings in ``folder`` beside this checkout's; a ValueError says why there is none."""
    recordings = []
    for each in (folder, RECORDINGS):
        found = {}
        for path in sorted(each.glob("*.json")):
            try:
                found[path.stem] = json.loads(path.read_bytes())
            except ValueError as error:
                raise ValueError(f"the recording {path} is cut or damaged: {error}") from None
        if not found:
            raise ValueError(f"no recordings are in {each}")
        recordings.append(found)
    before, after = recordings
    recorders = [{each.get("recorderDigest") for each in side.values()} for side in recordings]
    other = "" if recorders[0] == recorders[1] else (
        "Another version of the recorder took them, so an answer can differ for that alone.\n\n")
    try:
        return origin(folder, image, below) + other + report(before, after)
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError(f"the recordings in {folder} have another form: {type(error).__name__}: {error}") from None


def main(argv: list[str]) -> int:
    if not 1 <= len(argv) <= 3:
        print("NOT COMPARED: name the folder of the recordings from before the change")
        return 2
    try:
        print(compared(Path(argv[0]), *argv[1:]))
    except ValueError as error:
        print(f"NOT COMPARED: {error}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
