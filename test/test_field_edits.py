"""Choice editors and committed field edits render as the spec says (provisional, SE's UI direction O3, O4).

spec/input-model.md (Reviewed copy) owns the choice editor and the recorded answer; spec/capabilities/bless.md
(Contract) what Send hands over. The Documents are built as the core emits them: a ``property-editors``
node names its note in ``attrs.note`` and, built with answers, carries the committed edit in ``attrs.edit``
(obs capabilities/property-editors, Document node).
"""
import json
from html.parser import HTMLParser

import pytest

from obs_html.artifact_data import decode_artifact_data
from obs_html.config import load_config
from obs_html.errors import InputError
from obs_html.render import render

from documents import chapter, document as build, heading, node

CONFIG = load_config()
CHOICE = {"version": 1, "field": "state", "label": "State", "options": ["open", "active", "done"]}


def _source(fence: dict, metadata: dict, **attrs: object) -> dict:
    editor = node("property-editors", source=json.dumps(fence), spec=fence, writes=[fence["field"]],
                  note="work/one.md", **attrs)
    return build("Settings", chapter("one", "One", heading(1, "One"), editor, metadata=metadata))


def _note(html: str) -> dict:
    return next(note for note in decode_artifact_data(html)["notes"] if note["slug"] == "one")


class _Controls(HTMLParser):
    """The note's property-editor controls: each tag with its attributes, and each select's options."""

    def __init__(self) -> None:
        super().__init__()
        self.controls: list[dict] = []
        self.texts: list[str] = []
        self._option: dict | None = None

    def handle_starttag(self, tag: str, attrs: list) -> None:
        attributes = dict(attrs)
        if "data-property-editor" in attributes:
            self.controls.append({"tag": tag, "attrs": attributes, "options": []})
        elif tag == "option" and self.controls and self.controls[-1]["tag"] == "select":
            self._option = {"value": attributes.get("value"), "text": ""}
            self.controls[-1]["options"].append(self._option)

    def handle_endtag(self, tag: str) -> None:
        if tag == "option":
            self._option = None

    def handle_data(self, data: str) -> None:
        if self._option is not None:
            self._option["text"] += data
        self.texts.append(data)


def _controls(note_html: str) -> _Controls:
    parser = _Controls()
    parser.feed(note_html)
    return parser


def test_an_editor_with_options_is_a_native_select_of_exactly_those_options() -> None:
    note = _note(render(_source(CHOICE, {"state": "active"}), CONFIG))
    [control] = _controls(note["html"]).controls
    assert control["tag"] == "select"
    assert [(option["value"], option["text"]) for option in control["options"]] == [
        ("open", "open"), ("active", "active"), ("done", "done")]
    assert (control["attrs"]["data-property-note"], control["attrs"]["data-property-field"]) == ("one", "state")
    assert control["attrs"]["aria-label"] == "State"
    assert note["editableProperties"]["state"]["options"] == ["open", "active", "done"]


def test_an_editor_without_options_stays_a_text_box() -> None:
    fence = {"version": 1, "field": "state", "label": "State"}
    [control] = _controls(_note(render(_source(fence, {"state": "open"}), CONFIG))["html"]).controls
    assert control["tag"] == "textarea" and control["options"] == []


def test_each_editor_carries_its_notes_path_and_the_value_the_build_gave_its_field() -> None:
    definition = _note(render(_source(CHOICE, {"state": "active"}), CONFIG))["editableProperties"]["state"]
    assert (definition["note"], definition["built"]) == ("work/one.md", "active")


def test_an_editor_without_the_cores_note_fails_as_a_stale_document() -> None:
    source = _source(CHOICE, {"state": "active"})
    del source["chapters"][0]["content"][2]["attrs"]["note"]
    with pytest.raises(InputError) as failure:
        render(source, CONFIG)
    assert (failure.value.source, failure.value.field) == ("Document of manifest.md",
                                                           "chapters[0].content[2].attrs.note")
    assert "obs capabilities/property-editors" in failure.value.problem


def test_an_answered_editor_keeps_the_notes_value_and_shows_the_recorded_answer() -> None:
    source = _source(CHOICE, {"state": "active"}, edit={"note": "work/one.md", "field": "state", "value": "done"})
    note = _note(render(source, CONFIG))
    controls = _controls(note["html"])
    [control] = controls.controls
    assert note["frontmatter"]["state"] == "active"
    assert "Recorded answer: done" in "".join(controls.texts)
    described = control["attrs"]["aria-describedby"]
    assert f'id="{described}"' in note["html"]

