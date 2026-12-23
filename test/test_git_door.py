"""The git door's contract: the real git answers each provenance query as test/git_fake.py assumes.

Reader: whoever changes obs_html/git_door.py, its fake or the queries render.py asks. This is the
one test in the suite that starts git (SE's guidance note tests-spawn-no-processes).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import command_line
import git_fake
from obs_html import git_door

pytestmark = pytest.mark.spawns("contract: git")

QUERIES = (("rev-parse", "--show-toplevel"), ("rev-parse", "HEAD"), ("describe", "--tags", "--always"),
           ("ls-files", "-z", "--", *command_line.core_lockfiles()), ("remote", "get-url", "origin"))


def _git(folder: Path, *arguments: str) -> None:
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=test", "-c", "user.email=test@example.invalid",
                    "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *arguments],
                   check=True, capture_output=True)


def test_the_fake_answers_as_the_real_git(tmp_path: Path) -> None:
    repository = tmp_path / "repository"
    (repository / "nested").mkdir(parents=True)
    plain = tmp_path / "plain"
    plain.mkdir()
    _git(repository, "init", "--quiet")
    (repository / "file.txt").write_text("one\n", encoding="utf-8")
    for lockfile in ("uv.lock", "nested/package-lock.json", "untracked-uv.lock"):
        (repository / lockfile).write_text("{}\n", encoding="utf-8")
    _git(repository, "add", "file.txt", "uv.lock", "nested/package-lock.json")
    _git(repository, "commit", "--quiet", "-m", "first")
    answers = []
    for stage in ("untagged", "tagged", "packed"):
        if stage == "tagged":
            _git(repository, "tag", "-a", "v1.0.0", "-m", "release")
            _git(repository, "remote", "add", "origin", "https://example.invalid/owner/repository.git")
        if stage == "packed":
            _git(repository, "pack-refs", "--all")
        for folder in (repository, repository / "nested", plain):
            for query in QUERIES:
                answers.append((stage, folder.name, query, git_door.real(folder, *query), git_fake.output(folder, *query)))
    mismatched = [answer for answer in answers if answer[3] != answer[4]]
    assert not mismatched
    assert any(answer[3] == "v1.0.0" for answer in answers)
    assert any(answer[3] == "nested/package-lock.json\0uv.lock\0" for answer in answers)
    assert any(answer[3] == "https://example.invalid/owner/repository.git" for answer in answers)
    assert git_door.real(plain, *QUERIES[1]) is None
