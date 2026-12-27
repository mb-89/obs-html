"""The staleness check of the browser door's recordings (test/browser/browser-door.md, When hot tests run).

Reader: whoever changes the recorder or the digests, and reads why this check failed.

A run of the whole suite records each stale state before its first test (test/conftest.py, record_states);
this check proves that it did. A recording is stale when its ``artifactDigest`` differs from its state's
artifact as the tree builds it, or its ``chromium`` names another Playwright than the one uv.lock
pins. The check fails naming each stale state with the remedy `uv run python test/browser/record.py`.
"""
import base64
import gzip
import io
import json
import zipfile
from pathlib import Path

import pytest

import conftest
from browser import door

pytestmark = pytest.mark.dom

STATES = sorted(door.states())


# One case per state, so each builds one artifact within its bound and the cases run in parallel.
@pytest.mark.parametrize("name", STATES)
def test_no_recording_is_stale(name: str, door_artifact) -> None:
    reason = door.stale(name, door_artifact(name), door.load_recording(name))
    assert not reason, (f"{door.OWNER}: the recording of {name} is stale: {reason}. "
                        f"Remedy: run `{door.REMEDY} {name}`, or `{door.REMEDY} --all` where many are.")


def test_a_changed_artifact_makes_its_recording_stale_naming_both_digests(door_artifact, tmp_path: Path) -> None:
    name = "features-desktop"
    recording = door.load_recording(name)
    changed = tmp_path / "artifact.html"
    changed.write_bytes(door_artifact(name).read_bytes() + b"<!-- changed -->")
    reason = door.stale(name, changed, recording)
    assert reason.startswith(f"the recording of {name} was taken of an artifact with the digest "
                             f"{recording['artifactDigest']}")
    assert door.digest(changed) in reason


def test_changed_steps_make_a_recording_stale(door_artifact) -> None:
    name = "appearance-light"
    recording = {**door.load_recording(name), "stepsDigest": "sha256:other"}
    assert "was taken with steps of the digest sha256:other" in door.stale(name, door_artifact(name), recording)


def test_a_changed_recorder_makes_its_recordings_stale(door_artifact, monkeypatch) -> None:
    name = "features-desktop"
    recording = door.load_recording(name)
    monkeypatch.setattr(door, "recorder_digest", lambda: "sha256:other")
    assert "the recorder now digests to sha256:other" in door.stale(name, door_artifact(name), recording)


@pytest.mark.parametrize("name", STATES)
def test_a_moved_playwright_pin_makes_every_recording_stale(name: str, door_artifact) -> None:
    moved = "0.0.1"
    reason = door.stale(name, door_artifact(name), door.load_recording(name), playwright=moved)
    assert f"uv.lock now pins Playwright {moved}" in reason, reason


def test_the_pinned_playwright_is_the_one_uv_lock_names(tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_text('version = 1\n[[package]]\nname = "pytest"\nversion = "9.0.0"\n'
                    '[[package]]\nname = "playwright"\nversion = "2.3.4"\n', encoding="utf-8")
    assert door.pinned_playwright(lock) == "2.3.4"


def test_a_version_bump_alone_leaves_the_digest_as_it_was(tmp_path: Path, monkeypatch) -> None:
    name = "appearance-light"
    (tmp_path / "first").mkdir()
    (tmp_path / "second").mkdir()
    first = door.digest(door.build_artifact(name, tmp_path / "first"))
    from obs_html import render
    real = render.version
    monkeypatch.setattr(render, "version", lambda package: "99.0.0" if package == "obs-html" else real(package))
    assert door.digest(door.build_artifact(name, tmp_path / "second")) == first


def test_a_state_artifact_keeps_the_line_endings_it_was_rendered_with(tmp_path: Path) -> None:
    # A platform newline (CRLF on Windows) would change every digest from the recorded one.
    assert b"\r" not in door.build_artifact("appearance-light", tmp_path).read_bytes()


def test_one_data_island_compressed_by_two_compressors_has_one_digest(tmp_path: Path) -> None:
    # Windows' Python compresses with zlib-ng, Linux's with zlib: the same JSON, other gzip bytes.
    raw = json.dumps({"notes": [{"html": "<p>One</p>" * 200}]}, separators=(",", ":")).replace("<", "\\u003c")
    paths = []
    for level in (1, 9):
        island = base64.b64encode(gzip.compress(raw.encode("utf-8"), compresslevel=level, mtime=0)).decode("ascii")
        paths.append(tmp_path / f"level-{level}.html")
        paths[-1].write_text(f'<html><script id="artifact-data" type="application/octet-stream" data-artifact-data '
                             f'data-compression="gzip" data-encoding="gzip">{island}</script></html>',
                             encoding="utf-8", newline="\n")
    assert paths[0].read_bytes() != paths[1].read_bytes()
    assert door.digest(paths[0]) == door.digest(paths[1])


def test_one_source_archive_zipped_on_two_hosts_has_one_digest(tmp_path: Path) -> None:
    # The ZIP's deflate bytes follow the host's zlib, and ZipInfo's create_system the host's platform.
    from obs_html.source_archive import island

    paths = []
    for level, system in ((1, 0), (9, 3)):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=level) as zipped:
            member = zipfile.ZipInfo("vault/note.md", (1980, 1, 1, 0, 0, 0))
            member.compress_type, member.create_system = zipfile.ZIP_DEFLATED, system
            zipped.writestr(member, "One line of the vault.\n" * 200)
        paths.append(tmp_path / f"level-{level}.html")
        paths[-1].write_text(f"<html>{island(buffer.getvalue())}</html>", encoding="utf-8", newline="\n")
    assert paths[0].read_bytes() != paths[1].read_bytes()
    assert door.digest(paths[0]) == door.digest(paths[1])


@pytest.mark.parametrize(("markexpr", "runs"), [
    ("", False), ("not hot", False), ("dom", False), ("hot", True), ("hot and not slow", True)])
def test_the_hot_tests_run_only_when_asked_for(markexpr: str, runs: bool) -> None:
    assert conftest.hot_runs(markexpr) is runs


def test_a_changed_answer_is_named_by_state_step_and_expectation_and_jitter_is_not() -> None:
    from browser import answers_changed

    before = {"answers": [{"step": 0, "asked": {}, "box": {"#a": {"border": [0, 0, 100, 20]}}, "frames": ["one"]}]}
    jitter = {"answers": [{"step": 0, "asked": {}, "box": {"#a": {"border": [0, 0, 102, 20]}}, "frames": ["one"]}]}
    moved = {"answers": [{"step": 0, "asked": {}, "box": {"#a": {"border": [0, 0, 140, 20]}}, "frames": ["two"]}]}
    assert answers_changed.changed("s", before, jitter) == []
    assert answers_changed.changed("s", before, moved) == [
        "state s, step 0, box, key #a: before {'border': [0, 0, 100, 20]}, Chromium answered "
        "{'border': [0, 0, 140, 20]}",
        "state s, step 0, frames: before ['one'], Chromium answered ['two']"]
    assert answers_changed.changed("s", None, before) == ["state s: the recording is new"]


def test_the_report_of_what_moved_counts_by_state_and_says_when_it_could_not_compare(tmp_path, capsys) -> None:
    from browser import answers_changed

    def recording(width: int, **more) -> dict:
        return {"answers": [{"step": 0, "box": {"#a": {"border": [0, 0, width, 20]}, **more}}]}

    text = answers_changed.report({"one": recording(100), "two": recording(7)}, {"one": recording(140, **{"#b": 1}), "two": recording(8)})
    assert text.startswith("2 answers of Chromium moved in 1 of 2 states.") and "| one | 2 |" in text
    assert "1 keys are new and 0 gone, such as #b" in text
    assert answers_changed.report({"one": recording(100)}, {"one": recording(101)}) == "No answer of Chromium moved in 1 states."
    assert answers_changed.main([str(tmp_path)]) == 2
    assert capsys.readouterr().out.startswith("NOT COMPARED")


def test_the_comparison_names_where_the_answers_come_from_and_why_it_could_not_compare(tmp_path, capsys, monkeypatch) -> None:
    from browser import answers_changed

    before, now = tmp_path / "before", tmp_path / "now"
    before.mkdir()
    now.mkdir()
    monkeypatch.setattr(answers_changed, "RECORDINGS", now)
    recording = json.dumps({"recorderDigest": "sha256:one", "answers": [{"step": 0, "box": {"#a": 1}}]})
    for folder in (before, now):
        (folder / "one.json").write_text(recording, encoding="utf-8")

    def told(status: int) -> str:
        assert answers_changed.main([str(before), "ubuntu-2"]) == status
        return capsys.readouterr().out

    assert told(0) == "No answer of Chromium moved in 1 states.\n"  # No commit is known, so none is named.
    (before / "commit").write_text("abc123\n", encoding="utf-8")
    (before / "image").write_text("ubuntu-2\n", encoding="utf-8")
    assert told(0).startswith("Compared with main at abc123. Both were taken on the image ubuntu-2.\n")
    assert answers_changed.origin(before, "ubuntu-2", "abc123") == answers_changed.origin(before, "ubuntu-2")
    assert "stands on main at def456, so what main changed" in answers_changed.origin(before, "ubuntu-2", "def456")
    (before / "image").write_text("ubuntu-1\n", encoding="utf-8")
    assert "on the image ubuntu-1, these on ubuntu-2" in told(0)
    (before / "one.json").write_text(recording.replace("sha256:one", "sha256:two"), encoding="utf-8")
    assert "Another version of the recorder took them" in told(0)
    (before / "one.json").write_text('{"answers": [1]}', encoding="utf-8")
    assert told(2).startswith("NOT COMPARED: the recordings in ")
    (before / "one.json").write_text(recording[:20], encoding="utf-8")
    assert "one.json is cut or damaged" in (cut := told(2)) and cut.startswith("NOT COMPARED")


def test_what_conftest_gives_the_recorder_is_in_its_digest(monkeypatch) -> None:
    """A phone without is_mobile once left every recording current."""
    before = door.recorder_digest()
    try:
        for name, other in (("PHONE_CONTEXT", {**conftest.PHONE_CONTEXT, "is_mobile": False}),
                            ("hide_scrollbars", lambda page: None), ("_full_chromium", lambda: "")):
            with monkeypatch.context() as patch:
                patch.setattr(conftest, name, other)
                door.recorder_digest.cache_clear()
                assert door.recorder_digest() != before, name
    finally:
        door.recorder_digest.cache_clear()


def test_a_recording_keeps_no_key_that_only_an_older_page_asked_for() -> None:
    """The recorder starts with the keys of the recording from before. One that the page asks no more and Chromium
    has no answer for goes; one with an answer, or that the page asks, stays."""
    recording = {"answers": [{"step": 0, "asked": {"cascade": ["gone", "held", "none"]},
                              "cascade": {"gone": None, "held": "block", "none": None}}]}
    kept = door.without_leftovers(recording, {(0, "cascade", "none")})
    assert kept["answers"] == [{"step": 0, "asked": {"cascade": ["held", "none"]},
                                "cascade": {"held": "block", "none": None}}]
