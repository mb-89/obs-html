import importlib
import json
from importlib.resources import files
from pathlib import Path

import pytest

from artifacts import artifact_html
from browser import door
from documents import chapter, document, heading, paragraph
from obs_html.errors import InputError
from obs_html.bars import discover_bars


def _artifact(*chapters) -> str:
    return artifact_html(document("Bars", *chapters))


def dock_document() -> dict:
    """Three chapters and every bar: the page of the splitter's geometry, the artifact of the browser
    door's state bars-dock-desktop (test/browser/expectations.yaml)."""
    return document("Bars", *(chapter(name, name.title(), heading(1, name.title()), paragraph(f"{name.title()} prose."))
                              for name in ("alpha", "beta", "gamma")))


def _one_chapter() -> str:
    return _artifact(chapter("one", "One", heading(1, "One")))


def test_adding_one_module_is_enough_to_discover_a_bar(
    tmp_path: Path, monkeypatch
) -> None:
    package = tmp_path / "example_bars"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "notes.py").write_text(
        "from obs_html.bars import BarDefinition\n"
        "BAR = BarDefinition(key='notes', label='Notes', icon='N', "
        "help='Read notes', order=5, render=lambda: '<p>Notes</p>')\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()

    bars = discover_bars("example_bars")

    assert [(bar.key, bar.label) for bar in bars] == [("notes", "Notes")]
    assert bars[0].render() == "<p>Notes</p>"
    assert bars[0].script == ""


def test_a_bar_runtime_is_discovered_from_its_sibling_script(tmp_path: Path, monkeypatch) -> None:
    package = tmp_path / "scripted_bars"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "notes.py").write_text(
        "from obs_html.bars import BarDefinition\n"
        "BAR = BarDefinition(key='notes', label='Notes', icon='N', "
        "help='Read notes', order=5, render=lambda: '')\n",
        encoding="utf-8",
    )
    (package / "notes.js").write_text("globalThis.notes = 1;\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()

    assert discover_bars("scripted_bars")[0].script == "globalThis.notes = 1;\n"


def test_a_bar_cannot_carry_its_runtime_as_a_python_string(tmp_path: Path, monkeypatch) -> None:
    package = tmp_path / "inline_bars"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "notes.py").write_text(
        "from obs_html.bars import BarDefinition\n"
        "BAR = BarDefinition(key='notes', label='Notes', icon='N', "
        "help='Read notes', order=5, render=lambda: '', script='alert(1)')\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()

    with pytest.raises(InputError) as failure:
        discover_bars("inline_bars")
    assert (failure.value.source, failure.value.field) == ("inline_bars.notes", "BAR.script")


def test_shipped_bar_runtimes_are_their_sibling_scripts() -> None:
    package = files("obs_html.bars")
    scripted = {bar.key: bar.script for bar in discover_bars() if bar.script}

    assert set(scripted) == {"comments", "filter", "search", "settings"}
    for key, script in scripted.items():
        assert script == package.joinpath(f"{key}.js").read_text(encoding="utf-8")


def test_renderer_infers_menu_and_content_from_discovered_bars() -> None:
    artifact = _one_chapter()

    for bar in discover_bars():
        assert f'data-dock-bar="{bar.key}"' in artifact
        assert f'data-bar="{bar.key}"' in artifact
        assert bar.icon in artifact


def test_filter_and_search_are_separate_discovered_bars() -> None:
    bars = {bar.key: bar for bar in discover_bars()}

    assert bars["filter"].icon == "filter"
    assert bars["search"].icon == "search"
    search_markup = bars["search"].render()
    filter_markup = bars["filter"].render()
    assert "data-search-results" in search_markup
    assert "search-submit" not in search_markup
    assert 'aria-label="Query language help" data-hover-help="Bare terms' in search_markup
    assert 'aria-label="Query language help" data-hover-help="Bare terms' in filter_markup
    assert 'role="tooltip"' not in search_markup + filter_markup
    assert "data-filter-presets" in filter_markup
    assert "data-filter-selections" in filter_markup
    assert "data-filter-fields" in filter_markup
    # The DOM half of this contract runs in test_dom.py.


def test_comments_is_a_discovered_review_bar() -> None:
    comments = {bar.key: bar for bar in discover_bars()}["comments"]
    content = comments.render()

    assert comments.label == "Comments"
    assert "data-comment-add" in content
    assert 'data-storage-warning="reviewer"' in content
    assert "globalThis.obsStorage.read" in comments.script
    assert "globalThis.obsStorage.write" in comments.script
    assert 'data-comment-add disabled' in content
    assert "data-comment-text" not in content
    assert "comment-compose" not in content
    assert "comment-query-row" in content
    assert "data-comment-add-chapter" not in content
    assert "data-comment-save" in content
    assert "data-comment-load" in content
    assert "data-comment-files" in content
    assert "multiple" in content
    assert "data-comment-filter-input" in content
    assert "globalThis.obsQuery.compile" in comments.script
    assert 'text: ""' in comments.script
    assert "comment-toggle" not in comments.script
    assert "collapsed" not in comments.script
    assert "No comments yet" not in comments.script
    assert "No comments match" not in comments.script
    assert "comment-reply-editor" not in comments.script
    assert "Add reply" not in comments.script
    assert 'chapterBody.addEventListener("mousemove"' in comments.script
    assert 'openBar?.("comments", "right")' in comments.script
    assert 'CSS.highlights.set("obs-comments-hover"' in comments.script
    assert "const quote = rangeText(range)" in comments.script
    assert "range.toString() === target.quote" not in comments.script
    assert "data-review-summary" in content
    assert "data-review-summary-count" in content
    assert 'querySelectorAll("p, li, tr, pre, figure")' in comments.script
    assert 'element.matches("tr")' in comments.script
    assert 'document.addEventListener("obs-table-change"' in comments.script
    assert '"--review-rail-offset"' in comments.script
    assert "aggregateState" in comments.script
    assert "reviewerState" in comments.script
    assert 'requestedState === "rejected"' in comments.script
    assert "syncReviewFields" in comments.script
    assert 'openBar("filter", "right")' in comments.script
    assert "obs-filter-change" in comments.script
    assert "data-review-gutter" in comments.script
    assert "reviewers" not in comments.script  # Decisions name their reviewer; no list of reviewers is kept.
    assert "commentModel.reviewState" in comments.script
    assert "data-comment-island" in comments.script
    assert "CSS.highlights" in comments.script
    assert "showSaveFilePicker" in comments.script
    assert "innerHTML" not in comments.script


def test_settings_is_discovered_and_owns_appearance_selection() -> None:
    settings = {bar.key: bar for bar in discover_bars()}["settings"]
    content = settings.render()

    assert settings.label == "Settings + exports"
    assert 'aria-label="Appearance"' in content
    assert '<option value="system">System</option>' in content
    assert '<option value="light">Light</option>' in content
    assert '<option value="dark">Dark</option>' in content
    assert "data-theme-icon" in content
    assert 'globalThis.obsAssets.replace' in settings.script
    assert "data-pages-toggle" in content
    assert "data-export-pdf" in content
    assert 'class="settings-page-export"' in content
    assert "notes.</p>" not in content
    assert "data-theme-status" not in content
    assert 'data-storage-warning="appearance"' not in content
    assert "obsStorage" not in settings.script
    assert "localStorage" not in settings.script
    assert 'root.dataset.theme = value' in settings.script


def test_dock_buttons_use_left_right_top_bottom_order() -> None:
    artifact = _one_chapter()
    positions = [artifact.index(f'data-dock-direction="{direction}"') for direction in (
        "left",
        "right",
        "top",
        "bottom",
    )]

    assert positions == sorted(positions)


@pytest.mark.dom
@pytest.mark.parametrize("edge", ["left", "right", "top", "bottom"])
def test_native_splitter_anchors_and_neighbor_only_geometry(fake_page, door_artifact, edge):
    """The dock's splitter in the state bars-dock-<edge>, whose steps open three bars, drag the first
    divider 36 px, open a fourth, press a key on the second divider and reset the second and the first:
    the boxes after each step are Chromium's, recorded there."""
    name = f"bars-dock-{edge}"
    horizontal = edge in ("top", "bottom")
    axis, size = ("x", "width") if horizontal else ("y", "height")
    read = f"""() => {{
        const region = document.querySelector("[data-dock-region='{edge}']");
        if (!region) return null;
        const box = (element) => {{ const r = element.getBoundingClientRect(); return {{x: r.x, y: r.y, width: r.width, height: r.height}}; }};
        return {{dividers: [...region.querySelectorAll(':scope > [data-bar-resize]')].map(box),
                 panes: [...region.querySelectorAll(':scope > .dock-bar')].map(box)}};
    }}"""
    after: list = []
    door.open_state(fake_page, name, door_artifact(name), door.load_recording(name),
                    after_step=lambda index: after.append(fake_page.evaluate(read)))
    opened, dragged, added_bar, keyed_step, local, everything = after[3], after[4], after[5], after[6], after[7], after[8]
    initial = [pane[size] for pane in opened["panes"]]
    assert max(initial) - min(initial) < 1
    before = [divider[axis] for divider in opened["dividers"]]
    moved = [divider[axis] for divider in dragged["dividers"]]
    assert moved[0] - before[0] == pytest.approx(36, abs=1)
    assert moved[1] == pytest.approx(before[1], abs=1)
    added = [divider[axis] for divider in added_bar["dividers"]]
    assert added[0] == pytest.approx(moved[0], abs=1)
    tail = [pane[size] for pane in added_bar["panes"][1:]]
    assert max(tail) - min(tail) < 1
    keyed = [divider[axis] for divider in keyed_step["dividers"]]
    assert keyed[0] == pytest.approx(added[0], abs=1)
    assert keyed[1] - added[1] == pytest.approx(16, abs=1)
    assert keyed[2] == pytest.approx(added[2], abs=1)
    reset = [divider[axis] for divider in local["dividers"]]
    assert reset[0] == pytest.approx(keyed[0], abs=1)
    tail = [pane[size] for pane in local["panes"][1:]]
    assert max(tail) - min(tail) < 1
    all_sizes = [pane[size] for pane in everything["panes"]]
    assert max(all_sizes) - min(all_sizes) < 1
