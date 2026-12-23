"""The files of the flow and the start file fit each other, and nothing of the flow starts by itself
(docs/maintaining.md, Work on obs-html).

Reader: whoever takes a new version of the flow's files or changes se.yaml.
"""
import json

import yaml

from conftest import ROOT

WORKFLOWS = ROOT / ".github" / "workflows"
SETTINGS = yaml.safe_load((ROOT / "se.yaml").read_text(encoding="utf-8"))


def triggers(workflow: str) -> dict:
    """The workflow's ``on`` section, which YAML 1.1 reads as the key True."""
    return yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))[True]


def test_the_flows_workflows_run_only_when_started() -> None:
    found = {path.name: set(triggers(path.name)) for path in WORKFLOWS.glob("flow-*.yml")}
    # Without flow-runner.yml the integrator's round starts no merge either.
    assert found == {"flow-merge.yml": {"workflow_dispatch"}, "flow-runner.yml": {"workflow_dispatch"}}


def test_the_workflows_the_flow_starts_can_be_started() -> None:
    flow = SETTINGS["components"]["flow"]
    assert "workflow_dispatch" in triggers(flow["after_merge"])
    assert "workflow_dispatch" in triggers(flow["runner_check"])
    jobs = yaml.safe_load((WORKFLOWS / flow["runner_check"]).read_text(encoding="utf-8"))["jobs"]
    assert flow["runner_check_jobs"] in jobs
    assert flow["by_rule"] == "off"  # YAML would read a bare off as false.


def test_the_sessions_find_the_flows_tool_and_the_roles() -> None:
    server = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["flow"]
    assert (ROOT / server["args"][0].split("}/")[1]).is_file()
    assert {path.stem for path in (ROOT / ".claude" / "agents").glob("*.md")} == {"dispatcher", "integrator", "worker"}


def test_runme_can_read_its_section() -> None:
    """RUNME.cmd reads plain text values only, one line each."""
    assert set(SETTINGS["runme"]) == {"need", "prepare", "run"}
    assert all(isinstance(value, str) and "\n" not in value for value in SETTINGS["runme"].values())
    assert b"\r" not in (ROOT / "RUNME.cmd").read_bytes()
