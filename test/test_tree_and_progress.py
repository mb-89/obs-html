"""The build's side of a tree view and a progress column, and the interface colours' names.

Provisional, from SE's UI direction (decisions O5, O6 and O7, 13 Dec 2026). The owners are
generic-tables.md (Tree view; Progress), input-model.md (Compact declarative table presentation: the
options and their fields) and semantic-assets.md (Interface colours; Deterministic inheritance and
override order, step 1). The build ships each option's part only where a view or property sets it,
refuses what the schema and base.js refuse at the option's field, and refuses a cycle of parent
links naming its notes; obs-html's index declares the interface colours as aliases only, and a
style's value replaces such an alias. The pages are tested in test_tree_view_browser.py and
test_progress_browser.py, the pure layers in Node (tree-view.test.js, progress.test.js).
"""
import json

import pytest

from documents import chapter, document, heading, node, paragraph
from obs_html.artifact_data import decode_artifact_data
from obs_html.config import load_config
from obs_html.errors import InputError
from obs_html.features import FEATURES, feature_source
from obs_html.render import render
from obs_html.semantic_assets import ROOT, SemanticAssets, color_variable

CONFIG = load_config()
TABLE_PAGE = ["detail-comments", "table-rows-one-line"]
TREE_FILES = ("table.js", "tables.js", "tables.css", "base.js", "base.schema.json")
PROGRESS_FILES = ("table.js", "tables.js", "tables.css", "base.js", "base.schema.json")
INTERFACE_COLOURS = {"progress-track": "color.accent-soft", "progress-fill": "color.information",
                     "progress-success": "color.success", "progress-error": "color.error",
                     "tree-guide": "color.border", "tab-active": "color.text", "live": "color.text",
                     "live-reconnecting": "color.text-muted", "live-standalone": "color.text-muted"}


def _link(target: str) -> dict:
    return {"type": "text", "attrs": {"link": target}, "children": [], "text": target.title()}


def _note(identifier: str, *parents: str) -> dict:
    """A step note outside the contents, under ``parents`` by its parent property."""
    metadata = {"kind": "step", **({"parent": [f"[[{parent}]]" for parent in parents]} if parents else {})}
    fields = {f"parent.{index}": [_link(parent)] for index, parent in enumerate(parents)}
    return {**chapter(identifier, identifier.title(), paragraph(f"Step {identifier}."), metadata=metadata,
                      fields=fields or None), "toc": False}


def _tree_document(view_options: dict | None = None, properties: dict | None = None,
                   notes: tuple[tuple[str, tuple[str, ...]], ...] = (("a", ()), ("b", ("a",)))) -> dict:
    view = {"type": "table", "name": "Steps", "order": ["file.name", "kind"]}
    if view_options is not None:
        view["obsHtml"] = view_options
    spec = {"filters": 'kind == "step"', "views": [view], **({"properties": properties} if properties else {})}
    source = document("Steps", chapter("plan", "Plan", heading(1, "Plan"), node("bases", source="", spec=spec)),
                      *(_note(name, *parents) for name, parents in notes),
                      records=tuple({"id": name, "type": "note", "path": f"{name}.md",
                                     "fields": {"kind": "step", **({"parent": [f"[[{p}]]" for p in parents]}
                                                                   if parents else {})}}
                                    for name, parents in notes))
    source["links"] = [{"id": name, "href": f"{name}.md", "label": name.title()} for name, _ in notes]
    return source


def _part(key: str):
    return next(part for feature in FEATURES if feature.key == "tables" for part in feature.parts if part.key == key)


@pytest.mark.parametrize(("key", "files", "words", "on"), [
    ("tree-view", TREE_FILES, ("tree-view", "treeRows", '"tree"'), {"view_options": {"tree": {"parent": "parent"}}}),
    ("progress", PROGRESS_FILES, ("progressReading", '"progress"'),
     {"properties": {"done": {"obsHtml": {"progress": {}}}}}),
])
def test_each_part_ships_only_where_the_document_sets_its_option_and_strips_without_it(key, files, words, on):
    """features.py, the tables feature's parts tree-view and progress: each ships where a view sets
    obsHtml.tree, or a property obsHtml.progress, and without it the files the renderer embeds carry
    none of its regions, so such an artifact is what it was (architecture.md, Rendering and runtime)."""
    part = _part(key)
    assert part.option == ()
    for name in files:
        plain_source, kept = feature_source(name), feature_source(name, [key])
        assert kept != plain_source, name
        assert not any(word in plain_source for word in words if word in kept), name
    shipped = {}
    for label, source in (("off", _tree_document()), ("on", _tree_document(**on))):
        html = render(source, CONFIG)
        shipped[label] = [name for name in files if feature_source(name, [key, *TABLE_PAGE]) in html]
    assert shipped == {"off": [], "on": list(files)}


@pytest.mark.parametrize(("view_options", "properties", "field"), [
    ({"tree": {}}, None, "base.views[0].obsHtml.tree.parent"),
    ({"tree": {"parent": " "}}, None, "base.views[0].obsHtml.tree.parent"),
    ({"tree": {"parent": "parent", "depth": 2}}, None, "base.views[0].obsHtml.tree.depth"),
    ({"tree": "parent"}, None, "base.views[0].obsHtml.tree"),
    ({"tree": {"parent": "file.ctime"}}, None, "base.views[0].obsHtml.tree.parent"),
    (None, {"done": {"obsHtml": {"progress": {"total": 0}}}}, "base.properties.done.obsHtml.progress.total"),
    (None, {"done": {"obsHtml": {"progress": {"total": 2.5}}}}, "base.properties.done.obsHtml.progress.total"),
    (None, {"done": {"obsHtml": {"progress": {"success": ["done"]}}}}, "base.properties.done.obsHtml.progress"),
    (None, {"done": {"obsHtml": {"progress": {"state": "status"}}}}, "base.properties.done.obsHtml.progress.error"),
    (None, {"done": {"obsHtml": {"progress": {"state": "status", "error": []}}}},
     "base.properties.done.obsHtml.progress.error"),
    (None, {"done": {"obsHtml": {"progress": {"shape": "ring"}}}}, "base.properties.done.obsHtml.progress.shape"),
    (None, {"done": {"obsHtml": {"progress": {}, "editable": True}}}, "base.properties.done.obsHtml.editable"),
    (None, {"done": {"obsHtml": {"progress": {}, "linkProperty": "url"}}},
     "base.properties.done.obsHtml.linkProperty"),
    (None, {"done": {"obsHtml": {"progress": {}, "leadingLines": ["kind"]}}},
     "base.properties.done.obsHtml.leadingLines"),
])
def test_an_option_its_schema_or_base_js_refuses_fails_the_build_at_its_field(view_options, properties, field):
    """input-model.md, Compact declarative table presentation: obsHtml.tree takes only a nonblank
    parent, a property obs-html can read; obsHtml.progress a total that is a property or a whole
    number above 0, a state with success or error lists, and none of the presentations it cannot
    combine with."""
    with pytest.raises(InputError) as failure:
        render(_tree_document(view_options, properties), CONFIG)
    assert (failure.value.source, failure.value.field) == ("chapter plan", field)


def test_a_progress_column_and_a_tree_view_that_the_schema_accepts_build():
    properties = {"done": {"obsHtml": {"progress": {"total": "steps", "state": "status", "success": ["done"],
                                                    "error": ["failed"]}}},
                  "share": {"obsHtml": {"progress": {"total": 10}}}}
    model = decode_artifact_data(render(_tree_document({"tree": {"parent": "parent"}}, properties), CONFIG))
    [table] = [table for note in model["notes"] for table in note["tables"]]
    assert table["definition"]["properties"]["share"]["obsHtml"]["progress"] == {"total": 10}


def test_a_cycle_of_parent_links_fails_the_build_naming_its_notes():
    """generic-tables.md, Tree view: a cycle fails the build at the view's tree.parent and names the
    notes of the cycle in their order; a note under two parents is no cycle."""
    notes = (("a", ()), ("b", ("a", "d")), ("c", ("b",)), ("d", ("c",)), ("e", ("a", "b")))
    with pytest.raises(InputError) as failure:
        render(_tree_document({"tree": {"parent": "parent"}}, notes=notes), CONFIG)
    assert (failure.value.source, failure.value.field) == ("chapter plan", "base.views[0].obsHtml.tree.parent")
    # The notes of the cycle are named; the error is matched by its field and owner, not its wording.
    assert all(name in failure.value.problem for name in ("b.md", "c.md", "d.md"))
    assert "a.md" not in failure.value.problem and "e.md" not in failure.value.problem
    assert "generic-tables.md, Tree view" in failure.value.remedy
    render(_tree_document({"tree": {"parent": "parent"}}, notes=(("a", ()), ("e", ("a", "a")))), CONFIG)
    # A note that is its own parent is a cycle of one.
    with pytest.raises(InputError) as failure:
        render(_tree_document({"tree": {"parent": "parent"}}, notes=(("a", ("a",)),)), CONFIG)
    assert failure.value.field == "base.views[0].obsHtml.tree.parent" and "a.md" in failure.value.problem


def test_the_packaged_index_declares_the_interface_colours_as_aliases_only():
    """semantic-assets.md, Interface colours: obs-html holds the names, never a value of its own."""
    index = json.loads((ROOT / "assets.json").read_text(encoding="utf-8"))
    colours = index["assets"]["color"]["children"]
    assert {name: colours[name] for name in INTERFACE_COLOURS} == {
        name: {"ref": target} for name, target in INTERFACE_COLOURS.items()}
    css = SemanticAssets().css()
    for name, target in INTERFACE_COLOURS.items():
        assert f"{color_variable('color.' + name)}:var({color_variable(target)});" in css, name
        assert f"--color-{name}:var({color_variable('color.' + name)});" in css, name


def test_a_styles_value_replaces_an_alias_of_the_packaged_index(tmp_path):
    """semantic-assets.md, step 1: a style's concrete value for a name the packaged index declares as
    an alias makes it concrete, and a style's alias makes a concrete name an alias."""
    index = tmp_path / "assets.json"
    index.write_text(json.dumps({"schemaVersion": 1, "assets": {"color": {"children": {
        "progress-fill": {"value": {"light": "#1f6db5", "dark": "#6cb0ee"}},
        "success": {"ref": "color.information"}}}}}), encoding="utf-8")
    css = SemanticAssets(index).css()
    assert f"{color_variable('color.progress-fill')}:light-dark(#1f6db5,#6cb0ee);" in css
    assert f"{color_variable('color.success')}:var({color_variable('color.information')});" in css
    # The aliases of the replaced names follow them.
    assert f"{color_variable('color.progress-success')}:var({color_variable('color.success')});" in css
