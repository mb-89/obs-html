import importlib.util
import sys

from conftest import ROOT

_SPEC = importlib.util.spec_from_file_location("release_check", ROOT / "scripts" / "release_check.py")
release_check = importlib.util.module_from_spec(_SPEC)
sys.modules["release_check"] = release_check
_SPEC.loader.exec_module(release_check)


def _toml(version: str, *components: str) -> str:
    text = f'[project]\nversion = "{version}"\n'
    return text + "".join(f'[components.{name}]\nversion = "^1.0"\n' for name in components)


KEEP = "def kept(a, b=1) -> int:\n    return a\n"
GONE = 'def gone(x):\n    """Old."""\n'
GONE_DEPRECATED = 'def gone(x):\n    """Deprecated: use kept."""\n'


def test_removing_a_public_name_without_a_major_kind_is_refused() -> None:
    old = release_check.release(_toml("1.2.0"), {"render": KEEP + GONE_DEPRECATED})
    new = release_check.release(_toml("1.3.0"), {"render": KEEP})
    assert release_check.judge(old, new) == ["render.gone is removed in a release that is not major"]


def test_removing_a_deprecated_name_with_a_major_kind_passes() -> None:
    old = release_check.release(_toml("1.2.0"), {"render": KEEP + GONE_DEPRECATED})
    new = release_check.release(_toml("2.0.0"), {"render": KEEP})
    assert release_check.judge(old, new) == []


def test_a_minor_step_below_one_is_major() -> None:
    old = release_check.release(_toml("0.6.1"), {"render": KEEP + GONE_DEPRECATED})
    new = release_check.release(_toml("0.7.0"), {"render": KEEP})
    assert release_check.judge(old, new) == []


def test_removing_an_undeprecated_name_is_refused_even_when_major() -> None:
    old = release_check.release(_toml("1.2.0"), {"render": KEEP + GONE})
    new = release_check.release(_toml("2.0.0"), {"render": KEEP})
    assert release_check.judge(old, new) == [
        "render.gone is removed, but the last release did not mark it deprecated"]


def test_a_changed_signature_is_refused_unless_major() -> None:
    old = release_check.release(_toml("1.2.0"), {"render": KEEP})
    changed = {"render": "def kept(a) -> int:\n    return a\n"}
    assert release_check.judge(old, release_check.release(_toml("1.2.1"), changed)) == [
        "render.kept changes its signature from (a, b=1) -> int to (a) -> int in a release that is not major"]
    assert release_check.judge(old, release_check.release(_toml("2.0.0"), changed)) == []


def test_private_names_and_additions_are_free() -> None:
    old = release_check.release(_toml("1.2.0"), {"render": KEEP + "def _helper():\n    pass\n"})
    new = release_check.release(_toml("1.2.1"), {"render": KEEP + "class Added:\n    pass\n", "new": KEEP})
    assert release_check.judge(old, new) == []


def test_a_newly_required_component_is_a_break_unless_major() -> None:
    old = release_check.release(_toml("1.2.0", "style"), {})
    assert release_check.judge(old, release_check.release(_toml("1.3.0", "style", "fonts"), {})) == [
        "the component fonts is newly required in a release that is not major"]
    assert release_check.judge(old, release_check.release(_toml("2.0.0", "style", "fonts"), {})) == []


def test_a_failing_consumer_suite_refuses_a_non_breaking_release() -> None:
    old = release_check.release(_toml("1.2.0"), {})
    assert release_check.judge_consumers(old, release_check.release(_toml("1.2.1"), {}), lambda: 1) == [
        "SE's suite fails against the candidate in a release that is not major"]
    assert release_check.judge_consumers(old, release_check.release(_toml("2.0.0"), {}), lambda: 1) == []
    assert release_check.judge_consumers(old, release_check.release(_toml("1.2.1"), {}), lambda: 0) == []


def test_the_release_workflow_proves_the_release_before_its_tag() -> None:
    workflow = (ROOT / ".github" / "workflows" / "release-tag.yml").read_text(encoding="utf-8")
    prove, tag = workflow.index("  prove:"), workflow.index("  release:")
    assert prove < tag and "needs: prove" in workflow[tag:]
    assert "scripts/release_check.py --se" in workflow[prove:tag]
