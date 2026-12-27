"""What may lie in Git, checked on any system: files a checkout on Windows can hold (docs/maintaining.md,
Windows), and nothing a run of the tests can make again (AGENTS.md, Browser tests).

Reader: whoever adds a file whose name or line endings Windows would treat in its own way, or that a
test run wrote.
"""
import re
import subprocess

import pytest

from conftest import ROOT

ATTRIBUTES = ["* text=auto eol=lf", "*.cmd text eol=crlf", "*.bat text eol=crlf"]
RESERVED = re.compile(r"(?i)(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?$")
# Windows' path limit is 260; this leaves room for the folder a person clones into.
LONGEST = 160
# What a run of the tests makes: the browser's recorded answers, and pictures, prints, films, traces and
# reports. A picture a test needs as its input is made in the test (test/conftest.py, PIXEL).
OUTPUT = re.compile(r"(?i)(?:^|/)(?:recordings|test-results|playwright-report)/|"
                    r"^test/.*\.(?:png|jpe?g|gif|webp|pdf|webm|mp4|har|zip|gz|log)$")


def unsafe_names(paths: list[str]) -> list[str]:
    """Each path that Windows cannot hold beside the others, with why."""
    found, seen = [], {}
    for path in paths:
        for part in path.split("/"):
            if re.search(r'[<>:"|?*\\]', part) or part.endswith((" ", ".")) or RESERVED.match(part):
                found.append(f"{path}: Windows allows no file named {part!r}")
        if len(path) > LONGEST:
            found.append(f"{path}: {len(path)} characters, over {LONGEST}")
        other = seen.setdefault(path.lower(), path)
        if other != path:
            found.append(f"{path}: Windows reads it as {other}")
    return found


def test_line_endings_are_the_same_on_every_system() -> None:
    lines = (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
    assert lines[:len(ATTRIBUTES)] == ATTRIBUTES, "a later line wins, so .gitattributes starts with these"


@pytest.mark.spawns("contract: git, the tracked files' names and committed line endings")
def test_the_tracked_files_check_out_on_windows() -> None:
    listed = subprocess.run(["git", "ls-files", "-z", "--eol"], cwd=ROOT, capture_output=True, check=True)
    entries = [entry.split("\t", 1) for entry in listed.stdout.decode("utf-8").split("\0") if entry]
    assert entries
    crlf = [path for state, path in entries if state.split()[0] in ("i/crlf", "i/mixed")]
    assert crlf == [], "commit these with LF: `git add --renormalize .`"
    assert unsafe_names([path for _, path in entries]) == []
    assert [path for _, path in entries if OUTPUT.search(path)] == [], (
        "a test run makes these again, so they are no source. Remedy: `git rm --cached` them, write them "
        "where .gitignore keeps them out, and have the test make what it reads")


def test_an_unsafe_name_is_named_with_its_reason() -> None:
    found = unsafe_names(["a/ok.md", "a/what?.md", "docs/aux.txt", "docs/Note.md", "docs/note.md", "end./x", "x" * 200])
    assert [line.split(":")[0][:12] for line in found] == ["a/what?.md", "docs/aux.txt", "docs/note.md", "end./x", "x" * 12]


def test_the_output_of_a_run_is_told_from_a_source() -> None:
    paths = ["test/browser/recordings/a.json", "test/browser/record.py", "test/shots/page.PNG", "docs/figure.png",
             "test/fixtures/documents/a.json", "test-results/run/trace.zip", "test/a.log"]
    assert [path for path in paths if OUTPUT.search(path)] == [paths[0], paths[2], paths[5], paths[6]]
