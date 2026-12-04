import ast
import json
import re
import sys
import tomllib
from pathlib import Path

from jsonschema import Draft202012Validator

from conftest import ROOT
from obs_html.render import CAPABILITIES
import command_line


def _manifest() -> dict[str, object]:
    return json.loads((ROOT / "adapter.json").read_text(encoding="utf-8"))


def test_adapter_manifest_validates_against_the_core_schema(core_root: Path) -> None:
    schema = json.loads((core_root / "src" / "obs" / "adapter.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(_manifest())


def test_adapter_manifest_declares_exactly_the_rendered_capabilities() -> None:
    assert _manifest()["capabilities"] == sorted(CAPABILITIES)


def test_the_adapter_declares_its_serve_command() -> None:
    """obs-document --serve runs the serve command the adapter declares on the built artifact; for this
    adapter `obs-html serve` (test/parity/features.md, `--serve`)."""
    assert _manifest()["serve"] == ["uv", "run", "obs-html", "serve"]


def _note(capability: str, core_root: Path) -> str:
    """The note of a declared capability: the core's capability note, or this adapter's own
    behavior note (kind adapter-behavior), which lives in this adapter's specification."""
    core, own = core_root / "spec" / "capabilities", ROOT / "spec" / "capabilities"
    path = core / f"{capability}.md"
    if not path.is_file():
        path = own / f"{capability}.md"
        assert path.is_file(), (
            f"adapter.json: capability {capability} has no note in {core} or {own}; add its note")
        assert re.search(r"^kind: adapter-behavior$", path.read_text(encoding="utf-8"), re.MULTILINE), path
    return path.read_text(encoding="utf-8")


def test_declared_capabilities_exist_in_the_core_reference(core_root: Path) -> None:
    for capability in _manifest()["capabilities"]:
        note = _note(capability, core_root)
        assert re.search(rf"^  id: {re.escape(capability)}$", note, re.MULTILINE), capability


def test_each_declared_option_is_a_flag_of_the_cli() -> None:
    """obs-document --adapter-option NAME=true passes --NAME, so each boolean option is a flag here."""
    import argparse

    from obs_html.cli import build_parser

    flags = {action.option_strings[0].removeprefix("--") for action in build_parser()._actions
             if isinstance(action, argparse._StoreTrueAction)}
    declared = _manifest()["options"]
    assert declared and {name for name, option in declared.items() if option["type"] == "boolean"} <= flags
    assert "embed-attachments" in declared  # The evidence edition (spec/design_input/cli.md, Attachments per build).


def test_the_core_finds_this_adapter_as_the_installed_component_obs_html_and_its_cli_as_the_executable() -> None:
    """obs finds this checkout, which test/conftest.py installs, as the component obs-html, its
    repository's name (obs's spec/design_input/components.md, Naming a component), and loads the
    manifest, which names the same component."""
    found = command_line.run([sys.executable, "-c", "from obs.adapter import adapter_location, load_adapter; "
                            "print(load_adapter('obs-html')['name']); print(adapter_location('obs-html').manifest)"],
                           capture_output=True, text=True, check=True)
    name, manifest = found.stdout.split()

    assert name == _manifest()["name"] == "obs-html"
    installed = json.loads(Path(manifest).read_text(encoding="utf-8"))
    project = ["uv", "run", "--project", str(ROOT.resolve())]
    assert installed == {**_manifest(), "command": [*project, "obs-html"], "serve": [*project, "obs-html", "serve"]}
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["scripts"]
    assert _manifest()["command"] == ["uv", "run", "obs-html"]
    assert scripts["obs-html"] == "obs_html.cli:main"  # Other scripts, such as obs-html-inspect, are tools.


def test_fixture_is_a_contract_valid_document_using_every_capability(
        document, document_validator, core_root: Path) -> None:
    """The fixture, which the core builds from its vault, uses every capability a Document can
    list: an adapter behavior (kind adapter-behavior) is no Document capability, and no vault
    yields an extensions node, which has no input-model contract yet (capabilities/extensions)."""
    document_validator.validate(document)
    listed = [capability for capability in _manifest()["capabilities"] if capability != "extensions"
              and re.search(r"^kind: capability$", _note(capability, core_root), re.MULTILINE)]
    assert document["capabilities"] == listed


# The command-line door's fake runs the core's commands in the test's process, so it alone imports them.
CORE_DOOR = ROOT / "test" / "command_line.py"


def test_no_module_imports_the_core_package() -> None:
    offenders = []
    for path in sorted([*(ROOT / "src").rglob("*.py"), *(ROOT / "test").rglob("*.py")]):
        if path == CORE_DOOR:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            offenders += [f"{path.relative_to(ROOT)}: {name}" for name in names
                          if name == "obs" or name.startswith("obs.")]
    assert offenders == []
