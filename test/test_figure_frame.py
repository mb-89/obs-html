"""The one figure frame: every figure kind is framed alike (figures.py, artifact-ui.md One figure
frame). The fixture Document has one figure of each kind (fixtures/build_documents.py, figures).

Reader: whoever changes the frame or adds a figure kind.
"""
import json
import re
from html import unescape
from pathlib import Path

import pytest

import library_fakes
from conftest import ROOT
from obs_html.artifact_data import decode_artifact_data
from obs_html.config import load_config
from obs_html.errors import InputError
from obs_html.figures import FIGURE_KINDS
from obs_html.render import render


FIGURES = ROOT / "test" / "fixtures" / "documents" / "figures.json"
KINDS = ("image", "svg", "sankey", "plot", "mermaid", "plantuml", "equations", "pugh", "timeline")
FIGURE = re.compile(r'<figure class="obs-figure figure-(\w+)" data-artifact-figure data-figure-kind="\1"'
                    r' id="([^"]+)"[^>]*>(.*?)</figure>', re.S)


def _gallery() -> str:
    document = json.loads(FIGURES.read_text(encoding="utf-8"))
    data = decode_artifact_data(render(document, load_config()))
    return next(note for note in data["notes"] if note["slug"] == "gallery")["html"]


def test_every_kind_has_the_one_frame_with_its_caption_last_and_numbered() -> None:
    figures = FIGURE.findall(_gallery())

    assert [kind for kind, _, _ in figures] == list(KINDS)
    assert set(FIGURE_KINDS) == set(KINDS)
    for index, (kind, anchor, inner) in enumerate(figures, start=1):
        assert anchor == f"gallery--block-{kind}-figure"
        assert inner.count("<figcaption>") == 1 and inner.endswith("</figcaption>"), kind
        caption = inner[inner.index("<figcaption>"):]
        assert caption.startswith(f'<figcaption><span class="figure-number">Figure 1.{index}:</span> '
                                  f"The {kind} figure, see "), kind
        assert 'data-chapter-link="gallery"' in caption or "gallery" in caption


def scrolling_figures() -> dict:
    """The figures Document in the scrolling layout, in which the frame's checks read it, the artifact
    of the browser door's state figures-scrolling-desktop (test/browser/expectations.yaml)."""
    document = json.loads(FIGURES.read_text(encoding="utf-8"))
    document["manifest"]["metadata"].setdefault("obsHtml", {})["layout"] = "scrolling"
    return document


def scrolling_figures_real() -> str:
    """The artifact of ``scrolling_figures`` with the real libraries, whose legend Plotly lays out and
    draws: the browser door's state figures-legend-real (test/browser/expectations.yaml). It is
    built in the current folder, as the door builds every state's artifact."""
    import os

    from obs_html import build_time

    with library_fakes.real():
        return render(scrolling_figures(), load_config(), built=build_time.instant(os.environ), target_root=Path.cwd())


FRAME = """() => [...document.querySelectorAll('.obs-figure')].map(figure => {
    const style = getComputedStyle(figure);
    const caption = figure.querySelector(':scope > figcaption');
    const body = caption.previousElementSibling;  // The kind's body comes before its caption.
    return {
        kind: figure.dataset.figureKind,
        tag: figure.tagName,
        captions: figure.querySelectorAll('figcaption').length,
        captionBelow: caption.getBoundingClientRect().top >= body.getBoundingClientRect().bottom - 1,
        captionAlign: getComputedStyle(caption).textAlign,
        expand: figure.querySelectorAll(':scope > .figure-expand').length,
        frame: [style.borderTopStyle, style.borderTopWidth, style.borderBottomStyle, style.paddingTop,
                style.width],
        left: style.borderLeftWidth + ' ' + style.borderLeftStyle + ' ' + style.borderLeftColor,
    };
})"""


# The browser door's state the frame's checks open: the figures Document in the scrolling layout at
# 1200 by 1000, its gallery opened (test/browser/expectations.yaml), with the library doors' fakes;
# the boxes of each figure's caption and body are Chromium's, from its recording.
STATE = "figures-scrolling-desktop"


def _open(fake_page, door_artifact):
    from browser import door

    errors: list[str] = []
    fake_page.on("pageerror", lambda error: errors.append(str(error)))
    door.open_recorded(fake_page, STATE, door_artifact(STATE))
    fake_page.wait_for_selector(".obs-figure[data-figure-kind='plot'].figure-plot-ready")
    fake_page.wait_for_selector(".obs-figure[data-figure-kind='equations'].figure-plot-ready")
    return fake_page, errors


@pytest.mark.dom
def test_every_kind_shows_the_same_frame_caption_position_and_expand_button(fake_page, door_artifact) -> None:
    page, errors = _open(fake_page, door_artifact)

    frames = page.evaluate(FRAME)

    assert [frame["kind"] for frame in frames] == list(KINDS)
    assert {frame["tag"] for frame in frames} == {"FIGURE"}
    assert [frame["captions"] for frame in frames] == [1] * len(KINDS)
    assert all(frame["captionBelow"] for frame in frames), frames
    assert {frame["captionAlign"] for frame in frames} == {"center"}
    assert [frame["expand"] for frame in frames] == [1] * len(KINDS)
    assert len({json.dumps(frame["frame"]) for frame in frames}) == 1, frames
    assert errors == []


@pytest.mark.dom
def test_a_border_token_set_once_frames_every_kind(fake_page, door_artifact) -> None:
    page, errors = _open(fake_page, door_artifact)

    page.evaluate("document.documentElement.style.setProperty("
                  "'--figure-frame-border-inline', '3px solid rgb(200, 0, 0)')")
    frames = page.evaluate(FRAME)

    assert [frame["left"] for frame in frames] == ["3px solid rgb(200, 0, 0)"] * len(KINDS)
    assert errors == []


@pytest.mark.dom
def test_only_kinds_with_options_show_the_tables_options_menu_whose_changes_stay_in_the_view(
    door_artifact, fake_page,
) -> None:
    from browser import door

    page, errors = fake_page, []
    page.on("pageerror", lambda error: errors.append(str(error)))
    door.open_recorded(page, STATE, door_artifact(STATE))
    page.evaluate("obsArtifact.activateChapter('gallery')")
    page.wait_for_selector(".obs-figure[data-figure-kind='plot'].figure-plot-ready")
    page.wait_for_selector(".obs-figure[data-figure-kind='equations'].figure-plot-ready")
    menus = page.evaluate("""() => [...document.querySelectorAll('.obs-figure')].map(figure => [
        figure.dataset.figureKind,
        figure.querySelectorAll(':scope > .figure-expand').length,
        figure.querySelectorAll(':scope > .options-menu-toggle').length])""")
    stored = page.evaluate("JSON.stringify(Object.entries(localStorage).sort())")

    plot = page.locator(".obs-figure[data-figure-kind='plot']")
    legend = plot.locator(".options-menu button", has_text="Legend")
    plot.locator(":scope > .options-menu-toggle").click()
    legend.click()
    page.wait_for_function("!document.querySelector(\".obs-figure[data-figure-kind='plot'] g.legend\")")

    assert menus == [[kind, 1, int(FIGURE_KINDS[kind].options != ())] for kind in KINDS]
    assert [kind for kind in KINDS if FIGURE_KINDS[kind].options] == ["plot", "equations", "pugh"]
    assert legend.count() == 1 and legend.get_attribute("aria-pressed") == "false"
    assert page.evaluate("JSON.stringify(Object.entries(localStorage).sort())") == stored  # Nothing is saved.
    assert errors == []


def test_tables_and_figures_build_their_options_menu_from_one_component() -> None:
    package = ROOT / "src" / "obs_html"
    for script in ("table.js", "figures.js"):
        assert "globalThis.obsOptionsMenu({" in (package / script).read_text(encoding="utf-8"), script


def test_an_equation_figure_is_framed_with_its_live_body_and_spec() -> None:
    """The core's equations kind (capability equation-figures) renders in the one frame: a live
    body whose spec is the Document's body, which equations.js plots."""
    [(kind, anchor, inner)] = [figure for figure in FIGURE.findall(_gallery()) if figure[0] == "equations"]
    document = json.loads(FIGURES.read_text(encoding="utf-8"))
    [body] = [item["children"][0]["attrs"] for chapter in document["chapters"] for item in chapter["content"]
              if item["type"] == "figures" and item["attrs"]["kind"] == "equations"]
    spec = re.search(r'data-figure-spec="([^"]+)"', _gallery().split(f'id="{anchor}"')[1]).group(1)

    assert inner.startswith('<div class="figure-live" aria-label="Interactive figure"></div>')
    assert json.loads(unescape(spec)) == {"kind": "equations", "alt": "The equations figure, see Gallery.", **body}


PLOT = ".obs-figure[data-figure-kind='plot'] .js-plotly-plot"
# The plot's legend box and its chart's box, as [left, top, right, bottom] each.
LEGEND_AND_CHART = f"""() => {{
    const chart = document.querySelector("{PLOT}");
    const box = element => {{ const r = element.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; }};
    return [box(chart.querySelector("g.legend")), box(chart)];
}}"""
LEGEND_INSIDE = f"""() => {{
    const chart = document.querySelector("{PLOT}");
    const legend = chart.querySelector("g.legend").getBoundingClientRect(), bounds = chart.getBoundingClientRect();
    return legend.left >= bounds.left - 1 && legend.right <= bounds.right + 1
        && legend.top >= bounds.top - 1 && legend.bottom <= bounds.bottom + 1;
}}"""


LEGEND_STATE = "figures-legend-real"
"""The browser door's state of the real Plotly build: the legend laid out past the plot's right side
(step 3), the viewport resized to 900 by 900 (step 5), the legend laid out past its
left side (step 7); its recording holds the chart's and the legend's boxes Chromium laid out."""
LEGEND_WAITS = {4: LEGEND_INSIDE, 6: f"() => document.querySelector(\"{PLOT}\")._fullLayout.width < 900", 8: LEGEND_INSIDE}
"""What the test waits for after the state's steps: the legend inside after each relayout, the chart
narrower than 900 px after the resize."""


@pytest.mark.dom
def test_a_legend_laid_out_past_the_plot_is_moved_back_inside_again_after_a_resize(fake_page, door_artifact) -> None:
    from browser import door

    page, errors = fake_page, []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def after_step(index: int) -> None:
        if index in LEGEND_WAITS:
            page.wait_for_function(LEGEND_WAITS[index], timeout=3000)

    door.open_state(page, LEGEND_STATE, door_artifact(LEGEND_STATE), door.load_recording(LEGEND_STATE),
                    after_step=after_step)

    assert errors == [], page.evaluate(LEGEND_AND_CHART)


# Resolves, with the afterplot count so far, once the test's relayout is drawn and four frames have
# passed: the correction runs at most once per frame, so a correction that loops counts one more
# afterplot in each of them.
FRAMES_LATER = """async () => {
    await globalThis.legendRelayout;
    for (let frame = 0; frame < 4; frame++) await new Promise(requestAnimationFrame);
    return globalThis.legendRelayouts;
}"""


@pytest.mark.dom
def test_a_legend_whose_box_never_moves_leaves_the_page_answering(fake_page, door_artifact) -> None:
    """On the plotting library door's fake, whose afterplot the door's on() hands to figures.js: the
    correction under test is figures.js's."""
    page, errors = _open(fake_page, door_artifact)
    page.locator(PLOT).scroll_into_view_if_needed()
    # The legend's box reads the same, out of the chart's bounds, whatever the correction does:
    # every relayout re-runs the correction, which must notice that it changed nothing.
    page.evaluate(f"""() => {{
        const chart = document.querySelector("{PLOT}");
        const bounds = chart.getBoundingClientRect();
        SVGGElement.prototype.getBoundingClientRect = function () {{
            return new DOMRect(bounds.left - 400, bounds.top - 300, 100, 60);
        }};
        globalThis.legendRelayouts = 0;
        obsPlotly.on(chart, "afterplot", () => globalThis.legendRelayouts++);
        globalThis.legendRelayout = obsPlotly.relayout(chart, {{"legend.x": 0.5}});
    }}""")

    # A correction that loops never lets the fake page's clock settle: the wait then ends at its
    # timeout, which fails the test.
    settled = page.evaluate(FRAMES_LATER)
    page.evaluate(FRAMES_LATER)

    assert settled <= 3 and page.evaluate("legendRelayouts") == settled, settled
    assert errors == []


@pytest.mark.dom
def test_no_button_of_a_figure_is_printed(fake_page, door_artifact) -> None:
    page, _errors = _open(fake_page, door_artifact)
    shown = "() => [...document.querySelectorAll('.obs-figure button')].map(button => getComputedStyle(button).display)"
    assert set(page.evaluate(shown)) - {"none"}
    page.emulate_media(media="print")
    assert set(page.evaluate(shown)) == {"none"}
