"""The files of the flow and the start file fit each other (docs/maintaining.md, Work on obs-html).

Reader: whoever takes a new version of the flow's files or changes flow.yaml or se.yaml.
"""
import json

import yaml

from conftest import ROOT

WORKFLOWS = ROOT / ".github" / "workflows"
FLOW = yaml.safe_load((ROOT / "flow.yaml").read_text(encoding="utf-8"))
RUNME = yaml.safe_load((ROOT / "se.yaml").read_text(encoding="utf-8"))["runme"]


def triggers(workflow: str) -> dict:
    """The workflow's ``on`` section, which YAML 1.1 reads as the key True."""
    return yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))[True]


def test_nothing_of_the_flow_runs_on_a_clock_or_on_a_push() -> None:
    found = {path.name: set(triggers(path.name)) for path in WORKFLOWS.glob("flow-*.yml")}
    # The gate answers a change of an issue; the others run only when started.
    assert found == {"flow-gate.yml": {"issues"}, "flow-merge.yml": {"workflow_dispatch"},
                     "flow-runner.yml": {"workflow_dispatch"}, "flow-sweep.yml": {"workflow_dispatch"}}


def test_the_workflows_the_flow_starts_can_be_started() -> None:
    for workflow in str(FLOW.get("after_merge") or "").split():
        assert "workflow_dispatch" in triggers(workflow)
    assert "workflow_dispatch" in triggers(FLOW["runner_check"])
    jobs = yaml.safe_load((WORKFLOWS / FLOW["runner_check"]).read_text(encoding="utf-8"))["jobs"]
    assert FLOW["runner_check_jobs"] in jobs


def test_the_sessions_find_the_flows_tool_and_the_roles() -> None:
    server = json.loads((ROOT / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["flow"]
    assert server["command"] == "node" and server["args"][-1] == "mcp"
    assert not (ROOT / ".flow" / "flow.html").exists(), "the tool comes from se-flow; no copy of it is here"
    assert {path.stem for path in (ROOT / ".claude" / "agents").glob("*.md")} == {"dispatcher", "integrator", "worker"}


def test_runme_can_read_its_section() -> None:
    """RUNME.cmd reads plain text values only, one line each."""
    assert set(RUNME) == {"need", "prepare", "run"}
    assert all(isinstance(value, str) and "\n" not in value for value in RUNME.values())
    assert b"\r" not in (ROOT / "RUNME.cmd").read_bytes()
