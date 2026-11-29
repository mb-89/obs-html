"""DOM tier: the artifact verification harness (test/browser/artifact-harness.cjs) on a rendered artifact, in the
fake browser (test/browser/browser-door.md)."""
import json
import shutil
from pathlib import Path

import pytest

from browser import door
from conftest import NODE_HOST, ROOT
from documents import chapter, document, heading, node, paragraph
from obs_html.config import load_config
from obs_html.render import render


# The harness runs in the test process's one Node.js (test/node_host.py), started by its fixture.
pytestmark = [pytest.mark.dom, pytest.mark.usefixtures("node_host")]
HARNESS = ROOT / "test" / "browser" / "artifact-harness.cjs"
TABLE = "items-base-1"
LETTER = {"widthMillimeters": 215.9, "heightMillimeters": 279.4, "marginMillimeters": 15}


@pytest.fixture(scope="module")
def artifact(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """An artifact with two chapters, one Base table over three records, printed on Letter paper."""
    records = tuple({"id": name, "type": "note", "path": f"{name}.md", "fields": {"kind": "item", "rank": rank}}
                    for rank, name in enumerate(["alpha", "beta", "gamma"], 1))
    base = node("bases", source="filters: ...\n", spec={
        "filters": {"and": ['kind == "item"']},
        "views": [{"type": "table", "name": "Items", "order": ["file.name", "rank"],
                   "sort": [{"property": "rank", "direction": "DESC"}]}],
    })
    source = document(
        "Harness",
        chapter("intro", "Intro", heading(1, "Intro"), paragraph("Intro prose.")),
        chapter("items", "Items", heading(1, "Items"), paragraph("Items prose."), base),
        metadata={"obsHtml": {"print": {"paper": "Letter", "margin": "15mm"}}},
        records=records,
    )
    path = tmp_path_factory.mktemp("harness") / "artifact.html"
    path.write_text(render(source, load_config()), encoding="utf-8")
    return path


def run_harness(artifact: Path, tmp_path: Path, *steps: dict, check: bool = True,
                recording: dict | None = None) -> list | str:
    """Run the harness's steps on the artifact, answering from a state's recording where given; returns
    each step's result, or stderr when failing."""
    node_program = shutil.which("node")
    if not node_program or not (ROOT / "test" / "browser" / "node_modules" / "happy-dom").is_dir():
        pytest.fail("The DOM tier needs Node and the fake browser: npm --prefix test/browser ci")
    script = tmp_path / "steps.json"
    script.write_text(json.dumps(list(steps)), encoding="utf-8")
    replayed = []
    if recording is not None:
        replayed = [tmp_path / "recording.json"]
        replayed[0].write_text(json.dumps(recording), encoding="utf-8")
    result = NODE_HOST.run(HARNESS, str(artifact), str(script), *map(str, replayed))
    if not check:
        assert result.returncode == 1, result.stdout
        return result.stderr
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout)


def test_harness_loads_the_artifact_data(artifact: Path, tmp_path: Path) -> None:
    [data] = run_harness(artifact, tmp_path, {"step": "data"})
    assert data["status"] == "ready"
    assert [note["slug"] for note in data["notes"]][:3] == ["home", "intro", "items"]
    assert data["tables"] == [{"note": "items", "key": TABLE}]
    assert data["paper"] == LETTER


def test_harness_activates_a_chapter(artifact: Path, tmp_path: Path) -> None:
    [active] = run_harness(artifact, tmp_path, {"step": "activate", "chapter": "intro"})
    assert active == {"chapter": "intro", "hash": "#intro", "title": "Intro"}
    error = run_harness(artifact, tmp_path, {"step": "activate", "chapter": "missing"}, check=False)
    assert 'artifact-harness.cjs: activate: the artifact has no chapter "missing".' in error
    assert "Remedy:" in error


def test_harness_mounts_a_table(artifact: Path, tmp_path: Path) -> None:
    _, table = run_harness(artifact, tmp_path, {"step": "activate", "chapter": "items"},
                           {"step": "table", "key": TABLE})
    assert [column["key"] for column in table["columns"]] == ["file.name", "rank"]
    assert table["rows"] == ["note:gamma", "note:beta", "note:alpha"]
    assert table["count"] == "3 of 3 items"
    error = run_harness(artifact, tmp_path, {"step": "table", "key": TABLE}, check=False)
    assert f'table: the active chapter "home" mounted no table "{TABLE}".' in error


def test_harness_switches_page_mode(artifact: Path, tmp_path: Path) -> None:
    _, off, on = run_harness(artifact, tmp_path, {"step": "activate", "chapter": "items"},
                             {"step": "paged", "enabled": False}, {"step": "paged", "enabled": True})
    assert off == {"paged": False, "reader": False, "chapter": "items", "sheets": 0}
    assert on["paged"] is True and on["reader"] is True and on["chapter"] == "items"
    assert on["sheets"] >= 1


def test_harness_reports_print_and_presentation_geometry(artifact: Path, tmp_path: Path) -> None:
    _, _, paged, _, flowing = run_harness(
        artifact, tmp_path, {"step": "activate", "chapter": "items"}, {"step": "paged", "enabled": True},
        {"step": "geometry"}, {"step": "paged", "enabled": False}, {"step": "geometry"})
    portrait = {"orientation": "portrait", **LETTER}
    assert [sheet["chapter"] for sheet in paged["presentation"]] == ["items"]
    assert all(sheet.items() >= portrait.items() for sheet in paged["presentation"])
    printed = paged["print"]["sheets"]
    assert [sheet["chapter"] for sheet in printed] == ["home", "@abstract", "@contents", "intro", "items"]
    assert [sheet["page"] for sheet in printed] == [1, 2, 3, 4, 5]
    assert all(sheet.items() >= portrait.items() for sheet in printed)
    assert paged["print"]["mediaBoxes"] == [
        {"widthMillimeters": 215.9, "heightMillimeters": 279.4}] * len(printed)
    assert paged["presentation"][0]["page"] == printed[-1]["page"]
    assert flowing["presentation"] is None
    assert flowing["print"] == paged["print"]


def test_harness_opens_a_toc_false_chapter_by_its_fragment(tmp_path: Path) -> None:
    unlisted = chapter("reached", "Reached", heading(1, "Reached"), paragraph("Unlisted prose."))
    unlisted["toc"] = False
    path = tmp_path / "artifact.html"
    path.write_text(render(document("Unlisted", chapter("intro", "Intro", heading(1, "Intro")), unlisted),
                           load_config()), encoding="utf-8")
    data, active = run_harness(path, tmp_path, {"step": "data"}, {"step": "activate", "chapter": "reached"})
    assert (data["status"], data["toc"]) == ("ready", 2)
    assert active == {"chapter": "reached", "hash": "#reached", "title": "Reached"}


def test_harness_answers_layout_from_the_recording_of_the_state_it_opens(door_artifact, tmp_path: Path) -> None:
    """The harness opens a door state's artifact with its recording: from the step it has reached on, a
    box that step recorded is the recorded Chromium's; before it, the door's default."""
    recording = door.load_recording("features-desktop")
    earlier = set(recording["answers"][0].get("box", {}))
    later = next(answer for answer in recording["answers"][1:] if set(answer.get("box", {})) - earlier)
    key = sorted(set(later["box"]) - earlier)[0]
    chapter = recording["steps"][later["step"]]["id"]
    _, defaulted, _, replayed = run_harness(
        door_artifact("features-desktop"), tmp_path, {"step": "activate", "chapter": chapter}, {"step": "box", "key": key},
        {"step": "reach", "index": later["step"]}, {"step": "box", "key": key}, recording=recording)
    assert replayed == {"key": key, "border": later["box"][key]["border"]}
    assert defaulted["border"] != replayed["border"]
