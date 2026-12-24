"""A run of this adapter's tests installs its Node test package itself (the core's test/suite.py,
install_node_packages), so a fresh checkout needs no setup step first.

Reader: whoever changes how this adapter's tests are set up.
"""
from types import SimpleNamespace

import pytest

import conftest


def test_the_session_start_installs_this_repositorys_node_package(monkeypatch) -> None:
    seen = []
    monkeypatch.setattr(conftest.suite, "install_node_packages", lambda packages: seen.append(("set up", packages)))
    monkeypatch.setattr(conftest.suite, "record_workers", lambda config: seen.append(("workers", config)))
    monkeypatch.setattr(conftest, "record_states", lambda whole: seen.append(("record", whole)))
    sources = pytest.Config.ArgsSource
    config = SimpleNamespace(args_source=sources.TESTPATHS, option=SimpleNamespace(collectonly=False))
    conftest.pytest_sessionstart(SimpleNamespace(config=config))

    assert seen == [("set up", [conftest.ROOT / "test" / "browser"]), ("record", True), ("workers", config)]
    assert conftest.suite.__file__ == str(conftest.CORE_ROOT / "test" / "suite.py")


def test_a_run_of_named_tests_records_only_what_is_missing_and_a_listing_nothing(monkeypatch) -> None:
    seen = []
    monkeypatch.setattr(conftest, "install_test_packages", lambda: None)
    monkeypatch.setattr(conftest.suite, "record_workers", lambda config: None)
    monkeypatch.setattr(conftest, "record_states", lambda whole: seen.append(whole))
    for listing in (False, True):
        config = SimpleNamespace(args_source=pytest.Config.ArgsSource.ARGS, option=SimpleNamespace(collectonly=listing))
        conftest.pytest_sessionstart(SimpleNamespace(config=config))

    assert seen == [False]
