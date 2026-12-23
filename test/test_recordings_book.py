"""The recordings of one artifact as one text (test/browser/book.py): what goes in comes out.

Reader: whoever changes the book's text.
"""
import json

import pytest

from browser import book, door

pytestmark = pytest.mark.dom

BOX = {"border": [1.5, 2, 30, 4], "rects": [[1.5, 2, 30, 4]]}
SIZES = dict(zip(book.SHAPES[0], range(12)))


def _recording(state: str, *answers: dict) -> dict:
    return {"state": state, "artifact": "a.json", "answers": [{"step": step, **each} for step, each in enumerate(answers)]}


def test_a_book_gives_back_every_recording_as_it_was() -> None:
    recordings = [
        _recording("one",
                   # Asked and answered, asked and not answered, answered and not asked.
                   {"asked": {"box": ["#a > div:1", "#b"], "cascade": []}, "box": {"#a > div:1": BOX},
                    "sizes": {"window": {"innerWidth": 3}, "#b": SIZES}, "print": None, "hit": {}},
                   {"asked": {"box": ["#a > div:1"]}, "box": {"#a > div:1": BOX, "#c": BOX}}),
        _recording("two",
                   {"asked": {}, "box": {"#a > div:1": {"border": [1, 2, 3, 4], "rects": [[1, 2, 3, 2], [1, 4, 3, 2]]}},
                    "rects-sequence": {"#b": [["", [[0.015625, 2, 3, 4]]], ["#a > div:1", [[0.1, 2, 3, 4]]]]},
                    "hit-sequence": {"3,4": [["", "#a > div:1"]], "5,6": [["", None]]},
                    "size-sequence": {"#b|clientWidth": [3, 4, 5]}, "box-sequence": {"#b": [[1, 2, 3, 4]]}},
                   {"text": {"16px \"A\"\tb\nc|x": 4}, "frames": ["first"], "scrolled": {"#b": {"#a > div:1": [0, 9]}}}),
    ]
    assert list(book.unpack(book.pack(recordings)).values()) == recordings


def test_an_answer_many_steps_share_is_written_once() -> None:
    alike = [_recording(f"state-{number}", *[{"asked": {"box": ["#a > div:1"]}, "box": {"#a > div:1": BOX}}] * 9)
             for number in range(9)]
    text = book.pack(alike)
    assert text.count("1.5,2,30,4") == 1
    assert "\n0-80\n" in text


def test_every_state_lies_in_its_artifacts_book_and_in_no_other() -> None:
    held = [name for path in sorted(door.RECORDINGS.glob("*.txt")) for name in door.recorded_states(path)]
    assert sorted(held) == sorted(door.states())
    assert all(door.recording_header(name) for name in held)


def test_the_recordings_stay_small() -> None:
    """The recordings were 48 MB once. A state whose tests read only what a page function answers is a probe
    (test/browser/browser-door.md, Probes) and keeps that answer, not the whole layout."""
    sizes = {path.name: path.stat().st_size for path in door.RECORDINGS.iterdir()}
    assert too_big(sizes) == []


def too_big(sizes: dict[str, int], each: int = 250_000, together: int = 2_000_000) -> list[str]:
    remedy = "Remedy: make its largest state a probe, which keeps only what the test reads (test/browser/browser-door.md, Probes)"
    found = [f"test/browser/recordings/{name} holds {size:,} bytes; the bound of one file is {each:,}. {remedy}"
             for name, size in sizes.items() if size >= each]
    if (total := sum(sizes.values())) >= together:
        found.append(f"test/browser/recordings holds {total:,} bytes; the bound of all is {together:,}, and "
                     f"{max(sizes, key=sizes.get)} is the largest file. {remedy}")
    return found


def test_a_recording_over_its_bound_is_named_with_the_remedy() -> None:
    [one] = too_big({"a.txt": 300_000, "b.txt": 10})
    assert "recordings/a.txt holds 300,000 bytes; the bound of one file is 250,000. Remedy: make" in one
    [both] = too_big({f"{number}.txt": 240_000 + number for number in range(9)})
    assert "the bound of all is 2,000,000, and 8.txt is the largest file. Remedy: make" in both


def test_changed_steps_make_a_recording_stale(door_artifact) -> None:
    name = "appearance-light"
    header = {**door.recording_header(name), "stepsDigest": "sha256:other"}
    assert "was taken with steps of the digest sha256:other" in door.stale(name, door_artifact(name), header)


def test_a_state_recorded_again_leaves_the_others_of_its_book(tmp_path, monkeypatch) -> None:
    before = {name: door.load_recording(name) for name in door.states() if name.startswith("appearance-")}
    book_path = door.recording_path("appearance-light")
    (tmp_path / book_path.name).write_bytes(book_path.read_bytes())
    monkeypatch.setattr(door, "RECORDINGS", tmp_path)
    changed = json.loads(json.dumps(before["appearance-light"]))
    changed["answers"][0]["frames"] = ["changed"]
    door.write_recordings([changed])
    assert {name: door.load_recording(name) for name in before} == {**before, "appearance-light": changed}
