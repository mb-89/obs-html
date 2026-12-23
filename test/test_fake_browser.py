"""The fake browser keeps its contract: its facade, its stand-ins, its clock, its default answers and its network.

Reader: whoever changes test/browser/fake-browser.cjs, test/browser/fake_page.py or the ``fake_page``
fixture (test/browser/browser-door.md, The fake browser).

Each test opens a small page of its own, written into its temporary folder, in the fake browser,
happy-dom in Node; none starts a Chromium.
"""
import http.server
import threading
import types

import pytest

import network_guard
from browser import fake_page as fake_page_module
from browser.fake_page import NOTE, FakeBrowserUnsupported, FakeTimeoutError, expect
from conftest import FAKE_DEFAULTS_SECTION, fake_defaults

pytestmark = pytest.mark.dom


def _open(tmp_path, fake_page, body: str, head: str = ""):
    page = tmp_path / "page.html"
    page.write_text(f"<!doctype html><html><head>{head}</head><body>{body}</body></html>", encoding="utf-8")
    fake_page.goto(page.as_uri())
    return fake_page


def test_a_method_the_facade_lacks_names_itself_and_the_design_note(tmp_path, fake_page) -> None:
    page = _open(tmp_path, fake_page, "<p>Text</p>")
    for missing in (lambda: page.select_option("p", "x"), lambda: page.locator("p").select_text(),
                    lambda: page.keyboard.insert_paragraph(), lambda: expect(page.locator("p")).to_have_css("a", "b")):
        with pytest.raises(FakeBrowserUnsupported) as refused:
            missing()
        assert NOTE in str(refused.value)
    with pytest.raises(FakeBrowserUnsupported, match="select_option"):
        page.select_option("p", "x")
    # Playwright's own selector engines are no CSS: the refusal says how to write them instead.
    with pytest.raises(FakeBrowserUnsupported, match="text filter") as refused:
        page.locator("text=Text").count()
    assert NOTE in str(refused.value)


def test_a_request_to_anything_but_a_local_server_fails_and_fails_the_test(tmp_path, fake_page) -> None:
    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(b"local answer")

        def do_OPTIONS(self):  # happy-dom asks before every cross-origin request (browser-door.md, As built)
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        page = _open(tmp_path, fake_page, "<p>Text</p>")
        requests: list[str] = []
        page.on("request", lambda request: requests.append(request.url))
        local = f"http://127.0.0.1:{server.server_address[1]}/data"
        assert page.evaluate("url => fetch(url).then(response => response.text())", local) == "local answer"
        assert network_guard.take() == []
        message = page.evaluate("fetch('https://example.org/data').then(() => 'answered', error => error.message)")
        assert "leaves the machine" in message and NOTE in message
        [recorded] = network_guard.take()
        assert "example.org:443" in recorded and "fake page" in recorded
        # Each request reaches the page's request listeners, the refused one too, as Playwright's do.
        assert requests == [local, "https://example.org/data"]
    finally:
        server.shutdown()
        server.server_close()


def test_the_tests_report_lists_the_default_answers_the_fake_gave(tmp_path, fake_page) -> None:
    page = _open(tmp_path, fake_page, '<div id="shown"><span>One</span></div><div id="folded" hidden><b>Two</b></div>')
    assert page.evaluate("""() => [document.querySelector('#shown span').getBoundingClientRect().width,
        document.querySelector('#shown span').offsetHeight, document.querySelector('#folded b').getClientRects().length,
        document.createElement('i').getBoundingClientRect().height]""") == [384, 24, 0, 0]
    report = types.SimpleNamespace(when="call", sections=[])
    fake_defaults(report)
    [(title, listed)] = report.sections
    assert title == f"{FAKE_DEFAULTS_SECTION} (call)"
    assert listed.splitlines() == ["getBoundingClientRect #shown > span:1 -> 384x24 (1x)",
                                   "getBoundingClientRect i:1 -> empty (1x)", "getClientRects #folded > b:1 -> empty (1x)",
                                   "offsetHeight #shown > span:1 -> 24 (1x)"]
    # Each default is listed once, in the phase that gave it.
    fake_defaults(report)
    assert len(report.sections) == 1


def test_the_stand_ins_answer_as_the_design_lists(tmp_path, fake_page) -> None:
    page = _open(tmp_path, fake_page, '<button id="open">Open</button><div id="menu" popover="auto">Menu</div>'
                                      '<select id="choice"></select><canvas id="canvas"></canvas>')
    assert page.evaluate("""async () => {
        const select = document.querySelector('#choice');
        select.append(new Option('First', 'one'));
        const clone = structuredClone({list: [1, {two: 2}], when: new Date(0)});
        const bytes = new TextEncoder().encode('obs '.repeat(50));
        const pack = (data, Stream) => new Response(new Blob([data]).stream().pipeThrough(new Stream('gzip'))).arrayBuffer();
        const round = new TextDecoder().decode(await pack(await pack(bytes, CompressionStream), DecompressionStream));
        const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)).length;
        const printed = [];
        addEventListener('beforeprint', () => printed.push('before'));
        addEventListener('afterprint', () => printed.push('after'));
        print();
        return [select.options[0].value, select.options[0].textContent, clone.constructor === Object,
                Array.isArray(clone.list) && clone.list[1].two, clone.when instanceof Date, round === 'obs '.repeat(50),
                digest, printed, document.querySelector('#canvas').getContext('2d').measureText('four').width,
                bytes instanceof Uint8Array, new DOMException('refused', 'NotAllowedError') instanceof Error];
    }""") == ["one", "First", True, 2, True, True, 32, ["before", "after"], 28, True, True]
    menu = page.locator("#menu")
    assert not menu.is_visible()
    page.evaluate("document.querySelector('#menu').showPopover()")
    assert menu.is_visible() and page.evaluate("document.querySelector('#menu').matches(':popover-open')")
    page.keyboard.press("Escape")
    expect(menu).to_be_hidden()
    page.evaluate("document.querySelector('#menu').showPopover()")
    page.locator("#open").click()  # a pointerdown outside an auto popover closes it
    assert page.evaluate("document.querySelector('#menu').matches(':popover-open')") is False


def test_a_download_link_hands_its_file_to_expect_download(tmp_path, fake_page) -> None:
    page = _open(tmp_path, fake_page, '<a id="data" download="note.txt" href="data:text/plain,two%20words">Data</a>'
                                      '<a id="kept" download href="data:text/plain,kept">Kept</a>')
    with page.expect_download() as made:
        page.evaluate("""() => { const link = document.createElement('a');
            link.href = URL.createObjectURL(new Blob(['made in the page'], {type: 'text/html'}));
            link.download = 'copy.html'; document.body.append(link); link.click(); link.remove(); }""")
    made.value.save_as(tmp_path / "copy.html")
    assert made.value.suggested_filename == "copy.html"
    assert (tmp_path / "copy.html").read_text(encoding="utf-8") == "made in the page"
    with page.expect_download() as clicked:
        page.locator("#data").click()
    clicked.value.save_as(tmp_path / "note.txt")
    assert (clicked.value.suggested_filename, (tmp_path / "note.txt").read_text(encoding="utf-8")) == (
        "note.txt", "two words")
    # A prevented click downloads nothing, and the page stays where it is.
    page.evaluate("document.querySelector('#kept').addEventListener('click', event => event.preventDefault())")
    with pytest.raises(FakeTimeoutError, match="downloaded nothing"):
        with page.expect_download(timeout=1000):
            page.locator("#kept").click()
    assert page.url == (tmp_path / "page.html").as_uri()


def test_the_page_runs_on_its_own_clock_and_a_wait_that_cannot_hold_ends_at_once(tmp_path, fake_page) -> None:
    page = _open(tmp_path, fake_page, "<p>Text</p>")
    # A timer a minute away fires as soon as a wait needs it; no wall time passes for it.
    page.evaluate("window.ticks = 0; window.timer = setInterval(() => { window.ticks += 1; }, 60000)")
    page.wait_for_function("window.ticks === 2", timeout=180_000)
    page.evaluate("clearInterval(window.timer)")
    # With nothing left to run, a wait that cannot hold fails without waiting for its timeout.
    with pytest.raises(FakeTimeoutError, match="nothing left to run"):
        page.wait_for_function("window.never === true")
    with pytest.raises(FakeTimeoutError, match="matched no element"):
        page.locator("#missing").click(timeout=1000)
    # A promise evaluate returns settles as the page's frames run.
    assert page.evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve('two'))))") \
        == "two"


def test_a_posted_message_is_a_task_and_a_task_that_locks_the_page_is_stopped(tmp_path, fake_page) -> None:
    page = _open(tmp_path, fake_page, "<p>Text</p>")
    # A message posted on a channel's port is delivered to the other port as a task, after the script.
    assert page.evaluate("""() => new Promise((resolve) => {
        const order = [];
        const channel = new MessageChannel();
        channel.port1.onmessage = (event) => { order.push(event.data); resolve(order); };
        channel.port2.postMessage("message");
        order.push("script");
    })""") == ["script", "message"]
    # A task whose loop never ends is stopped at the fake's bound; every later wait on the page goes unanswered.
    page.bound_tasks(300)
    page.evaluate("""() => {
        const channel = new MessageChannel();
        channel.port1.onmessage = () => { for (;;) {} };
        channel.port2.postMessage(null);
        requestAnimationFrame(() => { window.after = true; });
    }""")
    with pytest.raises(FakeTimeoutError):
        page.wait_for_function("window.after === true", timeout=60_000)


def test_a_page_that_locks_without_a_bound_ends_its_host_and_says_so(tmp_path, monkeypatch) -> None:
    browser = fake_page_module.FakeBrowser()
    page = _open(tmp_path, browser.new_page(), "<p>Text</p>")
    # The short bound holds for the locked request alone: a host's cold start may take longer.
    with monkeypatch.context() as bounded, \
            pytest.raises(fake_page_module.FakeBrowserError, match="main thread never ended"):
        bounded.setattr(fake_page_module, "REQUEST_BOUND", 1)
        page.evaluate("() => { for (;;) {} }")
    assert _open(tmp_path, browser.new_page(), "<p>Text</p>").evaluate("() => 1 + 1") == 2  # The next page gets a fresh host.
    browser.close()


def test_the_history_api_fires_no_hashchange_and_a_fragment_navigation_fires_popstate_then_hashchange(
        tmp_path, fake_page) -> None:
    page = _open(tmp_path, fake_page, "<p>Text</p>")
    assert page.evaluate("""async () => {
        const fired = [];
        addEventListener("hashchange", () => fired.push("hashchange"));
        addEventListener("popstate", () => fired.push("popstate"));
        history.pushState({}, "", "#pushed");
        history.replaceState({}, "", "#replaced");
        await new Promise((resolve) => requestAnimationFrame(resolve));
        location.hash = "navigated";
        await new Promise((resolve) => requestAnimationFrame(resolve));
        return fired;
    }""") == ["popstate", "hashchange"]


def test_the_overflow_shorthand_computes_its_longhands(tmp_path, fake_page) -> None:
    page = _open(tmp_path, fake_page, '<div class="one"></div><div class="two"></div><div class="three"></div>',
                 "<style>.one { overflow: hidden; } .two { overflow: hidden auto; } "
                 ".three { overflow-x: auto; } div.three { overflow: visible; }</style>")
    assert page.evaluate("""() => ["one", "two", "three"].map((name) => {
        const style = getComputedStyle(document.querySelector(`.${name}`));
        return [style.overflowX, style.overflowY];
    })""") == [["hidden", "hidden"], ["hidden", "auto"], ["visible", "visible"]]


def test_the_cascade_still_applies_every_rule_that_can_match(tmp_path, fake_page) -> None:
    """The host skips a style rule whose subject needs an id, class or tag the element lacks; each
    kind of selector below still applies where it matches, and only there."""
    styles = ("<style>.outer .inner { color: rgb(1, 0, 0); } div.box > span { color: rgb(2, 0, 0); }"
              " #named { color: rgb(3, 0, 0); } :is(.wrap) em { color: rgb(4, 0, 0); }"
              " [data-mark] { color: rgb(5, 0, 0); } p:not(.skip) b, i.alt { color: rgb(6, 0, 0); }</style>")
    page = _open(tmp_path, fake_page, '<div class="outer"><span class="inner">1</span></div><div class="box"><span>2</span>'
                                      '</div><span id="named">3</span><div class="wrap"><em>4</em></div><u data-mark>5</u>'
                                      '<p><b>6</b></p><p class="skip"><b>7</b></p><i class="alt">8</i><span class="inner">9</span>',
                 head=styles)
    colours = page.evaluate("""() => ['.outer .inner', '.box span', '#named', '.wrap em', 'u', 'p:first-of-type b',
        'p.skip b', 'i', 'body > .inner'].map(selector => getComputedStyle(document.querySelector(selector)).color)""")
    assert colours[:6] == [f"rgb({index}, 0, 0)" for index in range(1, 6)] + ["rgb(6, 0, 0)"]
    assert colours[7] == "rgb(6, 0, 0)"
    assert "rgb(6, 0, 0)" != colours[6] and colours[8] != "rgb(1, 0, 0)"


def test_logical_margins_compute_as_their_physical_sides_and_an_svg_style_ends_at_its_end_tag(tmp_path,
                                                                                               fake_page) -> None:
    """Two gaps of happy-dom 21 (browser-door.md, As built by layout-logic-to-fake-browser): it computed
    no length for `margin-block` and its longhands, which the page's runtime reads (pages.js), and it
    read the markup after an SVG `<style>` as that style's text."""
    page = _open(tmp_path, fake_page, '<p>a</p><b>b</b><i>c</i><div id="drawn"></div>',
                 "<style>:root { --space: 1.25rem; } p { margin-block: var(--space); }"
                 " b { display: block; margin-block-start: 0; margin-block-end: 2rem; }"
                 " i { display: block; margin-block: 1rem 3px; padding-inline: 4px 5px; }</style>")
    assert page.evaluate("""() => ["p", "b", "i"].map((tag) => {
        const style = getComputedStyle(document.querySelector(tag));
        return [style.marginBlockStart, style.marginBlockEnd, style.getPropertyValue("margin-block-end"),
                style.marginTop, style.marginBottom];
    })""") == [["20px", "20px", "20px", "20px", "20px"], ["0px", "32px", "32px", "0px", "32px"],
               ["16px", "3px", "3px", "16px", "3px"]]
    assert page.evaluate("""() => {
        const style = getComputedStyle(document.querySelector("i"));
        return [style.paddingInlineStart, style.paddingInlineEnd];
    }""") == ["4px", "5px"]
    page.evaluate("""() => { document.querySelector("#drawn").innerHTML =
        '<svg><style>rect { fill: red; }</style><text>x</text><rect class="one"/></svg><p class="after">after</p>'; }""")
    assert page.locator("#drawn svg text").text_content() == "x"
    assert page.locator("#drawn svg rect.one").count() == 1
    assert page.locator("#drawn > p.after").text_content() == "after"


def test_a_logical_border_computes_as_its_physical_sides(tmp_path, fake_page) -> None:
    """happy-dom 21 dropped `border-inline`, which the figure frame sets (figures.css): each logical
    side takes the whole border, as its physical one (browser-door.md, Logical margins, paddings and borders)."""
    page = _open(tmp_path, fake_page, "<p>a</p>",
                 "<style>:root { --edge: 3px solid rgb(200, 0, 0); }"
                 " p { border-block: 1px dashed rgb(0, 0, 9); border-inline: var(--edge); }</style>")
    assert page.evaluate("""() => {
        const style = getComputedStyle(document.querySelector("p"));
        return [style.borderTopWidth, style.borderTopStyle, style.borderBottomStyle,
                style.borderLeftWidth + " " + style.borderLeftStyle + " " + style.borderLeftColor,
                style.borderRightColor];
    }""") == ["1px", "dashed", "dashed", "3px solid rgb(200, 0, 0)", "rgb(200, 0, 0)"]


def test_a_modal_dialog_is_reported_and_dismissed(tmp_path, fake_page) -> None:
    page = _open(tmp_path, fake_page, "<p>Text</p>")
    dialogs = []
    page.on("dialog", lambda dialog: dialogs.append((dialog.type, dialog.message)))
    assert page.evaluate("() => [alert('One'), confirm('Two'), prompt('Three')]") == [None, False, None]
    assert dialogs == [("alert", "One"), ("confirm", "Two"), ("prompt", "Three")]


def test_a_replayed_phone_state_is_a_touch_device_at_its_scale(tmp_path, fake_page) -> None:
    """A phone's state is recorded on Chromium's emulated phone, which has touch: the fake that replays
    it answers the pointer and hover media as a touch device and has the state's device scale."""
    phone = {"context": {"viewport": [390, 844], "scale": 3, "touch": True, "frame": "top"}, "answers": []}
    asked = """() => [matchMedia('(pointer: coarse)').matches, matchMedia('(hover: none)').matches,
        navigator.maxTouchPoints > 0, devicePixelRatio]"""
    fake_page.replay(phone)
    assert _open(tmp_path, fake_page, "<p>Phone</p>").evaluate(asked) == [True, True, True, 3]
    fake_page.replay(None)
    assert _open(tmp_path, fake_page, "<p>Desktop</p>").evaluate(asked) == [False, False, False, 1]


def test_a_media_change_on_an_open_page_gives_its_computed_styles_anew(tmp_path, fake_page) -> None:
    """happy-dom 21 kept each computed style it gave, so emulating print on an open page left a
    print rule without effect (browser-door.md, As built by layout-logic-to-fake-browser)."""
    page = _open(tmp_path, fake_page, '<p class="line">Line</p>', "<style>@media print { .line { display: none; } }</style>")
    line = page.locator(".line")
    assert line.evaluate("(element) => getComputedStyle(element).display") == "block"
    page.emulate_media(media="print")
    assert line.evaluate("(element) => getComputedStyle(element).display") == "none"
    expect(line).to_be_hidden()
    page.emulate_media(media="screen")
    expect(line).to_be_visible()


def test_inner_text_breaks_around_list_items_and_computed_lengths_and_colours_are_resolved(tmp_path,
                                                                                            fake_page) -> None:
    """Three gaps of happy-dom 21 the pugh files met: its innerText broke the line only before a block
    or flex child, it kept a light-dark() pair as written in `stroke`, and a calc() of pixel lengths
    as written; Chromium breaks around every block-level box and computes both."""
    page = _open(tmp_path, fake_page,
                 '<div id="card"><p><b>Title</b> · 2 wins</p><ul><li>One.</li><li>Two.</li></ul>After</div>'
                 '<svg><polyline id="line" points="0,0 1,1"/></svg><div id="padded"></div>',
                 "<style>:root { --edge: light-dark(#bdbdbd, #5c5c5c); }"
                 " #line { stroke: light-dark(#b8520f, #f2a061); } #padded { padding-right: calc(28px + 0px); }</style>")
    # A paragraph ends in two line breaks, as Chromium's innerText gives it.
    assert page.evaluate("document.getElementById('card').innerText").split("\n") == [
        "Title · 2 wins", "", "One.", "Two.", "After"]
    assert page.evaluate("""() => {
        const probe = document.createElement("span");
        probe.style.color = "#b8520f";
        document.body.append(probe);
        const style = (id) => getComputedStyle(document.getElementById(id));
        return [style("line").stroke === getComputedStyle(probe).color, style("padded").paddingRight,
                getComputedStyle(document.documentElement).getPropertyValue("--edge").trim()];
    }""") == [True, "28px", "light-dark(#bdbdbd, #5c5c5c)"]


def test_the_computed_font_is_written_as_chromium_writes_it(tmp_path, fake_page) -> None:
    """happy-dom 21 joined the font's longhands as written: a rem size and a unitless line height stayed
    so, and a header cell was not bold. The runtime measures text in the computed font (table.js), so
    the recorded text widths are found only by Chromium's writing of it."""
    page = _open(tmp_path, fake_page, '<table><tr><th>H</th><td>D</td></tr></table><p class="s">S</p>',
                 "<style>html { font-size: 16px; } table { font: 0.85rem/1.5 Arial, sans-serif; }"
                 " .s { font-style: italic; font-weight: 600; font-size: 1.25rem; line-height: 30px;"
                 " font-family: Georgia; }</style>")
    assert page.evaluate("""() => ["th", "td", "p.s"].map((selector) => {
        const style = getComputedStyle(document.querySelector(selector));
        return [style.font, style.getPropertyValue("font"), style.fontWeight];
    })""") == [["700 13.6px / 20.4px Arial, sans-serif"] * 2 + ["700"],
               ["13.6px / 20.4px Arial, sans-serif"] * 2 + ["400"],
               ["italic 600 20px / 30px Georgia"] * 2 + ["600"]]
    # The line height alone, as Chromium computes it: pixels, a unitless factor times the font size.
    assert page.evaluate("""() => ["td", "p.s", "body"].map((selector) => {
        const style = getComputedStyle(document.querySelector(selector));
        return [style.lineHeight, style.getPropertyValue("line-height")];
    })""") == [["20.4px"] * 2, ["30px"] * 2, ["normal"] * 2]


def test_a_select_s_layout_answers_are_keyed_as_the_recorder_keys_it(tmp_path, fake_page) -> None:
    """happy-dom 21's children hold a select as the Proxy it wraps the element in, while the select's
    own getBoundingClientRect sees the element itself, so its door key named the next position
    (select:2 for the only select) and no recorded box was found (door-key.js)."""
    page = _open(tmp_path, fake_page, '<span><b>x</b><select></select></span>', "")
    page.evaluate("() => document.querySelector('span select').getBoundingClientRect()")
    keys = [entry["answer"] for entry in page.take_defaults()]
    assert any("span:1 > select:1 -> " in key for key in keys), keys


def test_css_math_a_selector_lists_weight_and_an_inherited_colour_scheme_compute_as_in_chromium(tmp_path,
                                                                                                fake_page) -> None:
    """Four gaps of happy-dom 21 the hot tests' recordings found (browser-door.md, As built by
    hot-tests-record): it kept a calc() with a factor as written, dropped min(), max() and clamp() and a
    padding shorthand that holds one, weighed a selector list by the first selector that matches rather
    than the most specific, and did not inherit color-scheme."""
    fake_page.set_viewport_size({"width": 1200, "height": 800})
    page = _open(tmp_path, fake_page, '<div id="box"><select id="choice"></select></div>',
                 "<style>:root { --gap: clamp(3.75rem, 7vw, 6rem); color-scheme: light dark; }"
                 ' :root[data-theme="system"] { color-scheme: light dark; }'
                 " :root, :root[data-theme] { color-scheme: light; }"
                 " #box { padding: 1rem max(1.5rem, calc(var(--gap) + 1rem)) 6rem max(1.5rem, var(--gap));"
                 " margin-right: calc(0.5 * 16px); margin-left: min(10vw, 2rem); }</style>")
    page.evaluate("() => { document.documentElement.dataset.theme = 'system'; }")
    assert page.evaluate("""() => {
        const style = getComputedStyle(document.getElementById("box"));
        return [style.paddingTop, style.paddingRight, style.paddingBottom, style.paddingLeft, style.marginRight,
                style.marginLeft, getComputedStyle(document.documentElement).colorScheme,
                getComputedStyle(document.getElementById("choice")).colorScheme];
    }""") == ["16px", "100px", "96px", "84px", "8px", "32px", "light", "light"]


def test_a_table_section_lists_its_rows_and_enter_in_a_changed_field_fires_change(tmp_path, fake_page) -> None:
    """Two gaps of happy-dom 21 the moved hot-file tests met (browser-door.md, As built by
    hot-tests-record): a tbody had no rows, which pipe-tables.js walks, and Enter in a text field
    whose value the reader changed fired no change, which Chromium fires."""
    page = _open(tmp_path, fake_page, '<table><tbody><tr><td>a</td></tr><tr><td>b</td></tr></tbody></table>'
                                      '<input id="weight" value="2">')
    assert page.evaluate("() => [...document.querySelector('tbody').rows].map((row) => row.textContent)") == ["a", "b"]
    page.evaluate("""() => { window.changes = [];
        document.getElementById("weight").addEventListener("change", (event) => changes.push(event.target.value)); }""")
    field = page.locator("#weight")
    field.press("Enter")
    field.fill("1")
    field.press("Enter")
    field.press("Enter")
    assert page.evaluate("() => changes") == ["1"]


def test_a_library_script_and_a_drag_run_as_in_chromium(tmp_path, fake_page) -> None:
    """What the equation and decision figures asked of the fake (browser-door.md, As built by
    spawn-free-browser-tests): a script whose strings name `import(` runs as written, and a classic
    script's `this` is its window, as a UMD library such as math.js takes it; a value the page
    returns twice is serialized twice; `padding-inline` computes as its two sides; and the element
    that captured the pointer receives its moves and its release, wherever the pointer is."""
    page = _open(tmp_path, fake_page, '<div id="drag" style="padding-inline: 12px"></div><p id="away"></p>',
                 """<script>var t = "import({a: f(x)=x^2})"; /x/.test(t); this.library = {ok: t.length};</script>""")
    assert page.evaluate("[typeof window.library, window.library && window.library.ok]") == ["object", 21]
    assert page.evaluate("() => { const shared = [1, 2]; return [shared, shared]; }") == [[1, 2], [1, 2]]
    assert page.evaluate("getComputedStyle(document.getElementById('drag')).paddingInline") == "12px"
    page.evaluate("""() => {
        window.heard = [];
        const drag = document.getElementById('drag');
        for (const type of ['pointermove', 'pointerup', 'lostpointercapture']) {
            drag.addEventListener(type, () => heard.push(type));
        }
    }""")
    page.mouse.move(5, 5)
    page.mouse.down()
    page.locator("#drag").evaluate("node => node.setPointerCapture(1)")
    page.mouse.move(900, 700)
    page.mouse.up()
    page.mouse.move(901, 701)
    assert page.evaluate("heard.filter((type, index, all) => all.indexOf(type) === index)") == [
        "pointermove", "pointerup", "lostpointercapture"]
    assert page.evaluate("document.getElementById('drag').hasPointerCapture(1)") is False


def test_a_range_reports_the_boxes_of_the_elements_it_holds_whole(tmp_path, fake_page) -> None:
    """A Range's client rects (browser-door.md, As built by spawn-free-browser-tests): the border box
    of each element it holds whole, and the recorded rects of its text nodes, which a page with no
    recording has none of; its bounding rect is their union."""
    page = _open(tmp_path, fake_page, '<p id="line">a <b>bold</b> word</p>')
    assert page.evaluate("""() => { const range = document.createRange();
        range.selectNodeContents(document.getElementById('line'));
        const box = range.getBoundingClientRect();
        return [range.getClientRects().length, box.width > 0]; }""") == [1, True]


def test_a_resize_keeps_the_open_page_fires_resize_and_answers_media_queries_anew(tmp_path, fake_page) -> None:
    """As Chromium resizes a window: the page is not reloaded, its inner size and media queries follow."""
    page = _open(tmp_path, fake_page, "<p>Text</p>")
    page.evaluate("""() => {
        globalThis.kept = true;
        globalThis.resized = 0;
        addEventListener("resize", () => globalThis.resized++);
    }""")
    page.resize({"width": 900, "height": 700})
    assert page.evaluate("() => [globalThis.kept, globalThis.resized > 0, innerWidth, innerHeight, "
                         "matchMedia('(max-width: 950px)').matches]") == [True, True, 900, 700, True]


def test_a_history_write_fires_no_navigation_events_and_a_fragment_navigation_does(tmp_path, fake_page) -> None:
    """happy-dom 21 fired hashchange for history.pushState and replaceState, and the fake's popstate
    after it, so the runtime opened the chapter it had just opened again and dropped its search marks;
    Chromium fires neither for a history write, and popstate then hashchange for a fragment navigation."""
    page = _open(tmp_path, fake_page, "<p>x</p>")
    assert page.evaluate("""async () => {
        const seen = [];
        addEventListener('hashchange', (event) => seen.push('hashchange ' + new URL(event.newURL).hash));
        addEventListener('popstate', () => seen.push('popstate ' + location.hash));
        history.pushState({}, '', '#one');
        history.replaceState({}, '', '#two');
        const navigated = new Promise((resolve) => addEventListener('hashchange', resolve));
        location.hash = '#three';
        await navigated;
        return seen;
    }""") == ["popstate #three", "hashchange #three"]


@pytest.mark.parametrize(("body", "selector", "change", "after"), [
    ("<ul><li id=a></li><li id=b></li></ul>", "li:last-child", "document.querySelector('ul').append(made)", ["made"]),
    ("<ul><li id=a></li><li id=b></li></ul>", "li:nth-child(2)", "document.querySelector('ul').prepend(made)", ["a"]),
    ("<ul><li id=a></li><li id=b></li></ul>", "li:only-child", "b.remove()", ["a"]),
    ("<ul><li id=a></li><li id=b></li></ul>", "li + li", "document.querySelector('ul').prepend(made)", ["a", "b"]),
    ("<ul id=u><li id=a></li></ul>", "ul:has(.x)", "a.className = 'x'", ["u"]),
    ("<input type=radio name=n id=a><input type=radio name=n id=b checked>", "input:checked", "a.checked = true", ["a"]),
])
def test_a_query_asked_again_after_the_page_changed_answers_for_the_page_as_it_is(
        tmp_path, fake_page, body, selector, change, after) -> None:
    page = _open(tmp_path, fake_page, body)
    asked = "[...document.querySelectorAll(%r)].map((element) => element.id)" % selector
    assert page.evaluate(f"""() => {{
        const [a, b] = ["a", "b"].map((id) => document.getElementById(id));
        const made = Object.assign(document.createElement("li"), {{id: "made"}});
        {asked};
        {change};
        return {asked};
    }}""") == after


def test_an_em_is_the_elements_own_font_size_and_a_rem_the_roots(tmp_path, fake_page) -> None:
    page = _open(tmp_path, fake_page, "<div class=big><p>Text</p></div>", """<style>html {font-size: 20px}
        .big {font-size: 30px} .big p {padding-left: 2em; margin-left: 1rem} .big p {font-size: 0.5em}
        .big {padding-left: 2em}</style>""")
    read = "(name) => getComputedStyle(document.querySelector(name[0]))[name[1]]"
    assert [page.evaluate(read, each) for each in (["p", "marginLeft"], ["p", "fontSize"], [".big", "paddingLeft"])] == [
        "20px", "15px", "60px"]


def test_a_selector_no_browser_reads_is_refused(tmp_path, fake_page) -> None:
    page = _open(tmp_path, fake_page, "<p>Text</p>")
    for call in ("matches('#1a')", "closest('.1a')"):
        assert page.evaluate(f"() => {{ try {{ document.body.{call}; }} catch (error) {{ return true; }} return false; }}")
