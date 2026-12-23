"""The browser tests' engines (test/conftest.py's PINNED_BROWSERS: the headless shell, test/suite.py's
HEADLESS_SHELL, and full Chromium): each at the revision the installed Playwright pins, installed
where it is missing, or a failure that names where it looked and the remedy; the PDF path launches
the pinned full Chromium in a test process.

Reader: whoever changes how the browser tests find their browsers.
"""
import json
import os
import subprocess
import types
from pathlib import Path

import pytest

from conftest import (BROWSER_REVISION, PINNED_BROWSERS, PLAYWRIGHT_INSTALL, BrowserEngineError, full_chromium, headless_shell,
                      install_pinned_browsers, pinned_revision, suite)


def install(browsers: Path, revision: int | str, name: str = "chromium-headless-shell") -> Path:
    revision_folder, platform, executable = PINNED_BROWSERS[name]
    path = browsers / revision_folder.replace("*", str(revision)) / platform.replace("*", "linux64") / executable
    path.parent.mkdir(parents=True)
    path.write_text("", encoding="utf-8")
    return path


def test_the_pinned_revision_is_the_one_playwrights_browsers_json_names(tmp_path: Path) -> None:
    (tmp_path / "browsers.json").write_text(json.dumps({"browsers": [
        {"name": "chromium", "revision": "1300"},
        {"name": "chromium-headless-shell", "revision": "1248"},
    ]}), encoding="utf-8")

    assert pinned_revision("chromium-headless-shell", tmp_path) == "1248"
    assert pinned_revision("chromium", tmp_path) == "1300"


def test_the_pinned_headless_shell_is_the_engine_beside_a_newer_one(tmp_path: Path) -> None:
    """A Claude Code cloud container holds a newer revision than the pinned Playwright's; the tests
    run on the pinned one, as CI does, never on the newest installed."""
    pinned = install(tmp_path, 1248)
    install(tmp_path, 1243)
    install(tmp_path, 1300)
    (tmp_path / "chromium-1248").mkdir()  # full Chromium is never the bulk's engine

    assert headless_shell(tmp_path, "1248") == str(pinned)


def test_the_pinned_full_chromium_is_the_full_chromium_beside_a_newer_one(tmp_path: Path) -> None:
    pinned = install(tmp_path, 1248, "chromium")
    install(tmp_path, 1300, "chromium")
    install(tmp_path, 1248)  # the headless shell is never full Chromium

    assert full_chromium(tmp_path, "1248") == str(pinned)


def test_the_pdf_path_launches_the_pinned_full_chromium_in_a_test_process() -> None:
    from obs_html import pdf

    assert pdf._executable() == full_chromium(suite.playwright_browsers(), os.environ.get(BROWSER_REVISION))


def test_a_missing_headless_shell_names_the_revision_the_folder_and_the_remedy(tmp_path: Path) -> None:
    install(tmp_path, 1243)
    with pytest.raises(BrowserEngineError) as failure:
        headless_shell(tmp_path, "1248")

    message = str(failure.value)
    assert message.startswith("test/conftest.py:") and "chromium-headless-shell" in message
    assert "1248" in message and str(tmp_path) in message
    assert f"{' '.join(PLAYWRIGHT_INSTALL)} chromium-headless-shell" in message


def test_the_missing_pinned_browsers_are_installed_at_once_and_present_ones_are_not(tmp_path: Path,
                                                                                   monkeypatch) -> None:
    monkeypatch.delenv(BROWSER_REVISION, raising=False)
    monkeypatch.setattr("conftest.pinned_revision", lambda _name: "1248")
    install(tmp_path, 1243)
    install(tmp_path, 1248, "chromium")
    calls = []

    def run(command, **_options):
        calls.append(command)
        install(tmp_path, 1248)
        return subprocess.CompletedProcess(command, 0, stdout="")

    assert install_pinned_browsers(tmp_path, run) == ["chromium-headless-shell"]
    assert calls == [[*PLAYWRIGHT_INSTALL, "chromium-headless-shell"]]
    assert install_pinned_browsers(tmp_path, run) == []
    assert len(calls) == 1


def test_a_named_other_revision_is_used_as_it_is_and_nothing_is_installed(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv(BROWSER_REVISION, "1243")
    install(tmp_path, 1243)

    def run(command, **_options):
        raise AssertionError(f"{command} started")

    with pytest.raises(BrowserEngineError):
        install_pinned_browsers(tmp_path, run)
    install(tmp_path, 1243, "chromium")
    assert install_pinned_browsers(tmp_path, run) == []


def test_a_failed_install_names_the_command_and_its_output(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv(BROWSER_REVISION, raising=False)
    monkeypatch.setattr("conftest.pinned_revision", lambda _name: "1248")

    def run(command, **_options):
        return subprocess.CompletedProcess(command, 1, stdout="no network")

    with pytest.raises(suite.InstallError) as failure:
        install_pinned_browsers(tmp_path, run)
    assert "exit code 1" in str(failure.value) and "no network" in str(failure.value)


def test_playwrights_folder_is_the_one_its_variable_names(tmp_path: Path) -> None:
    assert suite.playwright_browsers({"PLAYWRIGHT_BROWSERS_PATH": str(tmp_path)}) == tmp_path


def test_a_browser_start_outside_a_hot_test_is_refused_and_a_hot_test_may_start_one(monkeypatch) -> None:
    import conftest
    plain = types.SimpleNamespace(nodeid="test_x.py::test_plain", get_closest_marker=lambda name: None)
    monkeypatch.setattr(conftest, "BROWSER_TEST", plain)
    with pytest.raises(conftest.BrowserEngineError, match="test_plain starts the real Chromium browser"):
        conftest.refuse_browser_start("Chromium")
    hot = types.SimpleNamespace(nodeid="test_x.py::test_hot", get_closest_marker=lambda name: name == "hot" or None)
    monkeypatch.setattr(conftest, "BROWSER_TEST", hot)
    conftest.refuse_browser_start("Chromium")
