"""The landing's staleness check of the browser door's recordings (test/browser/browser-door.md, When
hot tests run).

Reader: whoever lands a change and reads why this check failed.

It runs without a browser. A recording is stale when its ``artifactDigest`` differs from its state's
artifact as the tree builds it, or its ``chromium`` names another Playwright than the one uv.lock
pins. The check fails naming each stale state with the remedy `uv run python test/browser/record.py`; the
hot tests then run, in CI's job ``hot``. With every recording fresh, the landing starts no browser:
the hot tests run only with ``-m hot`` and nightly (test/conftest.py, hot_runs).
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
    reason = door.stale(name, door_artifact(name), door.recording_header(name))
    assert not reason, (f"{door.OWNER}: the recording of {name} is stale: {reason}. "
                        f"Remedy: run `{door.REMEDY} {name}` and commit the recording.")


def test_a_changed_artifact_makes_its_recording_stale_naming_both_digests(door_artifact, tmp_path: Path) -> None:
    name = "features-desktop"
    recording = door.load_recording(name)
    changed = tmp_path / "artifact.html"
    changed.write_bytes(door_artifact(name).read_bytes() + b"<!-- changed -->")
    reason = door.stale(name, changed, recording)
    assert reason.startswith(f"the recording of {name} was taken of an artifact with the digest "
                             f"{recording['artifactDigest']}")
    assert door.digest(changed) in reason


@pytest.mark.parametrize("name", STATES)
def test_a_moved_playwright_pin_makes_every_recording_stale(name: str, door_artifact) -> None:
    moved = "0.0.1"
    reason = door.stale(name, door_artifact(name), door.recording_header(name), playwright=moved)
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
        "state s, step 0, box, key #a: committed {'border': [0, 0, 100, 20]}, Chromium answered "
        "{'border': [0, 0, 140, 20]}",
        "state s, step 0, frames: committed ['one'], Chromium answered ['two']"]
    assert answers_changed.changed("s", None, before) == ["state s: the recording is new"]
