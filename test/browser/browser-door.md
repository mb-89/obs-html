# The browser door

Reader: whoever writes, moves or reviews a browser test of this adapter, or works one of the
packages below.

The browser is an outside thing, like the network or GitHub, and gets one door with a fake held to
its contract, as the [library doors](../../spec/architecture.md#library-doors) already have (obs's
`spec/design_input/quality.md`, Testing boundaries). One real Chromium serves only the hot tests:
they check what obs-html expects of the browser and record the browser's answers. Every other page
test runs against a fake browser, happy-dom in Node, which answers what it cannot compute from
those recordings.

The person's requirement, word for word: "We start one browser instance, run hot tests against
them, and if the browser behaves as expected, then everything else can run against mocks."

This note is the design. [test_browser_door.py](../structure/test_browser_door.py) holds its
classification to the tests as they are: every browser test file has one row, with its class, its
package and its reason. Once its package has landed, a row's package reads ``moved by `<package>` ``
(``added by `<package>` `` for a file written on the fake browser), and the file's tests take
`fake_page` and no real browser.

## What a browser test asks today

Counted on 22 Nov 2026 at main `547285c`, by pytest's collection: 52 test files drive a real
Chromium, with 487 collected tests. 51 take a page from `test/conftest.py`'s pools (or
`pdf_browser`), and one, the chapter sweep, starts its own sweep child. The work issue counted 79
files with a wider text search. The other matches of that search are not browser tests: the
helpers they import (`browser/viewer.py`, `chapter_sweep.py`, `serving.py`), the measurement tools
under `test/measure/`, and the tests of the DOM tier, which ran in Node over linkedom then and run
on the fake browser since `dom-tier-on-fake-browser` (below).

The runtime asks the browser for layout far more often than the tests do. In `src/obs_html`'s
scripts: 49 calls of `getBoundingClientRect`, 7 of `getClientRects`, 37 reads of `clientWidth` and
`clientHeight`, 14 of `scrollWidth` and `scrollHeight`, 32 of `getComputedStyle`, 12 uses of
`ResizeObserver`, 23 of `requestAnimationFrame` and one canvas text measurement (`table.js`). A
fake that answers 0 to all of them would send the runtime down other branches than the real
browser does. So the recordings serve the runtime, not only the tests.

## Classification

`logic` files test obs-html's own work: the DOM it builds, its state, its events and the payloads
it hands over. They move to the fake browser. `hot` files test the browser's own work: layout,
painted colour, scrolling, printing, what a sandbox enforces, real paint timing and the real
libraries. They stay in the one real Chromium and record. A file's class is where most of its
tests go. The reason names each test that goes the other way.

| File | Class | Package | Reason |
|---|---|---|---|
| `test_answers_browser.py` | logic | moved by `more-logic-to-fake-browser` | The answers' sink and the served page's post are payload and routing logic; no test measures the page. |
| `test_appearance_browser.py` | logic | moved by `spawn-free-browser-tests` | Each appearance's painted colours, opaque and readable, in each system scheme and in print, from the fake's cascade, which the states `appearance-light` and `appearance-dark` hold to Chromium's painted colours (their reads). |
| `test_artifact_browser.py` | logic | moved by `spawn-free-browser-tests` | The print book, a centred title page, figures, Base tables, a bar that follows the pointer and gutters clear of the arrow, from recorded states (`fixture-scrolling-desktop`, `fixture-print-book`, `fixture-title-page` with its text rects, `fixture-bar-*`, `fixture-review-scrolling` and `fixture-review-paged`). |
| `test_attachment_editions.py` | logic | moved by `viewer-logic-to-fake-browser` | The editions' download offers and their bytes. The undecided-downloads help comes from the viewer frame's recorded refusals and address. |
| `test_attachment_replacement_browser.py` | logic | moved by `more-logic-to-fake-browser` | The trusted extension's one transaction over records; no layout. |
| `test_bars.py` | logic | moved by `layout-logic-to-fake-browser` | Bar discovery and the dock's order are DOM. Except `test_native_splitter_anchors_and_neighbor_only_geometry`, which measures the splitter's geometry and stays hot. |
| `test_bless_browser.py` | logic | moved by `spawn-free-browser-tests` | Verdicts, drafts in session storage, Send's payload, the answered deck, screens' walk and the swipe are runtime state, from the recorded states `bless-deck-desktop`, `bless-deck-phone` and `bless-plain-phone`; the band's and the pill's fits, the screens on a phone and their print read Chromium's boxes from `bless-band-phone`, `bless-notices-phone-360` and `-390`, `bless-pill-text-desktop`, `bless-screens-phone-360` and `-390`, `bless-nested-phone` and `bless-pill-<width>`, whose steps take the reader's actions, and the pill's font size, set in container query units, from the fake's cascade at the band's recorded box. |
| `test_browser_contract.py` | hot | recorded by `spawn-free-browser-tests` | The browser door's one contract test: every state's recorded answers and the fake's print of the fixture held to the one Chromium. |
| `test_browser_door.py` | logic | added by `browser-door-recorder` | The conformance check: the fake's computed answers held to the recordings, and the fake answering a recorded box, text width and refusal. |
| `test_callouts_embeds_attachments.py` | logic | moved by `hot-tests-record` | Its painted tones and a bottom line that leads its page in every layout read Chromium's cascade and boxes from the recorded states `callout-tones-desktop`, `bottom-lines-desktop`, `bottom-lines-scrolling` and `bottom-lines-narrow`; the preview is DOM. |
| `test_cards_counts_quantities_browser.py` | logic | moved by `fake-browser-door` | Counts and drill-downs over the selection chain: pure runtime logic. |
| `test_chapter_sweep_browser.py` | logic | moved by `spawn-free-browser-tests` | Every chapter of every fixture opens and is scrolled at both viewports with and without reduced motion with no page error, and a locked page fails its sweep naming its chapter while the next sweep runs in a fresh page: the runtime's own work, on the fake's pages. The locked page's test sets a bound; the fake stops a task that runs past it, as a hang monitor does, and every later wait on that page goes unanswered; its scroller has the door's default size, so each chapter is one scroll step. |
| `test_columns_browser.py` | logic | moved by `spawn-free-browser-tests` | Side by side at the weights, stacked when narrow or in review, in every layout and in the print book, from the recorded boxes of `columns-desktop`, `columns-narrow`, `columns-review`, `columns-print` and the three layout states; comments and search on the fake. |
| `test_comments_browser.py` | logic | moved by `spawn-free-browser-tests` | The resolved model, review items, selections, resolve state and painted quotes are DOM and runtime state; selections are made with the fake's Selection API, not by dragging the mouse. The fixtures whose paged chapter holds an image figure open on the fake's paper default. What lies inside the chapter's scroll box after a card's click and a scroll is the state `comments-fields-cards`, the core-built fields Document in the scrolling layout, whose recording holds the scroll box's boxes and scroll positions at each step. |
| `test_document_number_browser.py` | logic | moved by `more-logic-to-fake-browser` | The running footer's text and the copied comments: DOM and clipboard on a top-level page. |
| `test_empty_groups_browser.py` | logic | moved by `fake-browser-door` | Group order, muted empty groups, zero counts and the table's row pages are runtime logic; the muted tone is a computed style the fake's cascade gives. |
| `test_equation_figures_browser.py` | logic | moved by `spawn-free-browser-tests` | It embeds the real math.js and Plotly (structure/test_quality.py's real-library set), which the fake runs: the curves, zoom, menu and print are runtime logic, and the parallel plots' drags read the recorded boxes of `equations-sweeps`. |
| `test_fake_browser.py` | logic | added by `fake-browser-door` | The fake browser's own contract: the facade's refusals, the stand-ins, the page's clock, the default answers in the report and the blocked network. |
| `test_feature_layout_browser.py` | logic | moved by `spawn-free-browser-tests` | The card group's covered controls apply the covered-control sweep's rule to recorded hit tests (states `features-cover-*`: each control of a check's kind scrolled to the centre, and what lies on top there), the headings' left edges read recorded boxes and text rects (`features-edges-*`), and the Home chooser's close is DOM. |
| `test_features_browser.py` | logic | moved by `spawn-free-browser-tests` | What each canary says about a refusing host, and a host's stand-in placed before the artifact's first script, from the viewer frame's recorded refusals, address, windows and permissions policy. |
| `test_figure_frame.py` | logic | moved by `hot-tests-record` | One frame and caption position for every kind, a border token, a legend correction that converges and the options menu read the recorded state `figures-scrolling-desktop`; a legend moved back inside after a resize reads the boxes real Plotly laid out, recorded in the state `figures-legend-real`, whose steps relayout the legend and resize the viewport to 900 by 900 in place. |
| `test_figure_links.py` | logic | moved by `layout-logic-to-fake-browser` | A link inside a figure shows its hover card and navigates: the card's place comes from recorded boxes, its content and the navigation are runtime logic. |
| `test_file_offers_browser.py` | logic | moved by `viewer-logic-to-fake-browser` | Every offer saves through the host's save path, or is hidden with its warning: runtime logic against the viewer frame's recorded refusals, at 1100 and 390 px. |
| `test_images_from_assets.py` | logic | moved by `viewer-logic-to-fake-browser` | An image renders from its asset's bytes and a failed one shows its label. The decoded size is the recorded state `remote-images-viewer-frame`'s. |
| `test_library_doors_browser.py` | logic | moved by `spawn-free-browser-tests` | The library doors' contract suite: it runs each door against the real library and against its fake, both on the fake browser. The plotting door's pages are the states `library-door-plotting-real` and `library-door-plotting-fake`, whose recordings answer its chart host's box and size; the maths and PDF doors compute without layout. |
| `test_limited_host_browser.py` | logic | moved by `viewer-logic-to-fake-browser` | The banner's text in a sandbox without storage or scripts: logic against the recorded refusals, and a fake page that runs no script. |
| `test_live_connector_browser.py` | logic | moved by `viewer-logic-to-fake-browser` | A live table's line for each answer of the viewer's connector: runtime logic in the viewer frame. |
| `test_live_rows_browser.py` | logic | moved by `viewer-logic-to-fake-browser` | A read's rows, groups, inert text, the refresh key and print's rows follow from the runtime; print is the print events, not print layout. |
| `test_live_source_browser.py` | logic | moved by `more-logic-to-fake-browser` | A live source's rows, groups and its one logged error: runtime logic on a top-level page. |
| `test_live_web_browser.py` | logic | moved by `spawn-free-browser-tests` | The web route's requests, kept results and rate limits over a served page and in the viewer. The fake page's routes answer each request through the test's handler, and the fake holds the answer to the browser's rules: CORS and the headers it exposes, the request's redirect mode, credentials and referrer policy, and a served page's Content Security Policy (its sandbox and `connect-src`). |
| `test_local_themes_browser.py` | logic | moved by `spawn-free-browser-tests` | A theme's colours in each appearance, a themed page that prints light, the guided card window's theme and the theme's type rules, from the fake's cascade of the recorded states `local-theme-light`, `local-theme-dark`, `local-theme-print`, `local-theme-default-light`, `local-theme-default-dark` and `local-theme-guided-card`. |
| `test_notice_center_browser.py` | logic | moved by `spawn-free-browser-tests` | Icons, counts, lists, the changed-HTML and filter entries and the passing line's text, replacement and print are runtime state, from the recorded preview, artifact-change and sent-deck states; where the line is placed on the screen, its boxes are Chromium's, from `sent-line-phone`, `sent-line-desktop` and `sent-line-overlay-phone`, whose steps send a verdict or open the figure overlay. |
| `test_parity_browser.py` | logic | moved by `spawn-free-browser-tests` | The feature fixture's covered-control sweep is a probe, a state per frame, width, view and chapter (`coverage-features-<frame>-<width>-<view>-<chapter>`): the test reads the faults Chromium named. The reading walk and the checks of the sweep's own script run on the fake from recorded states: `reading-walk-<frame>` takes each pointer click, key and fill as a step, and the four other `coverage-*` states each arrangement and each check of `control-coverage.js`. Within those steps (`within: hits`) the recording answers Chromium's boxes, client rects, sizes, visibility, scroll offsets and hit tests in the order the page asked them and by the element last scrolled into view, so what lies over what is Chromium's answer; the sweep's states record with scrollbars that take no room. |
| `test_property_editors_browser.py` | logic | moved by `more-logic-to-fake-browser` | Canonical edits that survive a reviewed copy: runtime state and the copy's markup. |
| `test_pugh_figures_browser.py` | logic | moved by `spawn-free-browser-tests` | The decision engine's verdicts, weights, marks, vetoes, tabs and the printed verdict are runtime logic; the phone-width rows and the wide table's held criteria read the recorded boxes of `pugh-figures-phone` and `pugh-figures-900`. |
| `test_pugh_phone_browser.py` | logic | moved by `spawn-free-browser-tests` | Rows over columns, nothing scrolls sideways or covers a key, both tabs fit and one line per row read the recorded boxes, text rects and hit tests of the `pugh-phone-*` states at 360, 390, 1100 and 1200 px. |
| `test_pugh_solutions_browser.py` | logic | moved by `spawn-free-browser-tests` | Sections, the options list, hover-card content, the chart's question and the print's sections are runtime logic; the hover card over the matrix and each row's one centre line read the recorded boxes and text rects of `pugh-solutions-card-*` and `pugh-solutions-rows-*`. |
| `test_reader_text.py` | logic | moved by `fake-browser-door` | The reader-facing text names no kind, and damaged data says so: text in the DOM. |
| `test_reading_shell_browser.py` | logic | moved by `spawn-free-browser-tests` | The title page, the contents walk, shown sections, the top band's boxes (`reading-shell-band-*`) and a whole note's self-link, from the heading's recorded text rects and the scroll positions within its steps (`reading-shell-self-link`, `within: true`), each opened from its recorded state as a top-level page. |
| `test_references_browser.py` | logic | moved by `more-logic-to-fake-browser` | The hover card's reference link and glossary definition: its content. |
| `test_register_passing_browser.py` | logic | moved by `fake-browser-door` | Passing rows fold into one count line that follows the filters, search and print: runtime logic; the tones are computed styles the fake's cascade gives. |
| `test_sandboxed_preview_browser.py` | logic | moved by `spawn-free-browser-tests` | What a scripts-only sandboxed srcdoc frame refuses is replayed from the recorded viewer frame `preview-viewer-frame`; the same-origin preview frame refuses none of it and opens as the page itself. Whether the previous arrow covers Home or the chapter chooser is Chromium's hit test, recorded at each chapter in `preview-viewer-chapters-pages` and `preview-viewer-chapters-continuous` (a state's `hits`). |
| `test_selection_rule_set_browser.py` | logic | moved by `fake-browser-door` | Drill-downs, filters, distinct counts and facet pills select through the one rule set: runtime logic. |
| `test_shipped_features_browser.py` | logic | moved by `fake-browser-door` | An artifact carries only the runtime its Document uses and opens without errors: the page's scripts and DOM. |
| `test_source_files_browser.py` | logic | moved by `viewer-logic-to-fake-browser` | The source file row's link, the new page it opens and a saved copy's row: DOM and window opening, partly in the viewer frame. |
| `test_startup_browser.py` | logic | moved by `spawn-free-browser-tests` | The startup's order, shown before interactive and painted before the next step, from the artifact's own marks on the fake's clock in the recorded viewer frame. Its second is real paint time, which `test/first_chapter.py` measures in Chromium outside the suite. |
| `test_structural_nodes.py` | logic | moved by `viewer-logic-to-fake-browser` | Its one browser test counts the notice center's warnings per unknown node type on a top-level page. |
| `test_table_detail_fields_browser.py` | logic | moved by `fake-browser-door` | The fields an opened row shows and what the filter box finds: runtime logic. |
| `test_table_headers_browser.py` | logic | moved by `spawn-free-browser-tests` | Headers sort on click, shift-click, Enter and a tap, and show no card: events and DOM. The phone test opens `table-headers-phone`, a touch device, whose coarse pointer the fake answers from the recording's context. |
| `test_table_rows_one_line_browser.py` | logic | moved by `spawn-free-browser-tests` | One line per row at 390 px, cut cells, opened rows, a sort, grouping, page and parent, search and comments that open a cut row, the print book's full cells and the option off, from recorded states (`table-rows-collapsed-*`, `-open-close`, `-reflow`, `-search`, `-comments`, `-print`, `-off`); door-key.js names a table row by its row key, detail owner or node id, and the sizes read within a step are recorded in order (`size-sequence`). |
| `test_theme_choice_browser.py` | logic | moved by `layout-logic-to-fake-browser` | The offered themes, restyling, re-measured sheets and columns, session-only choice, a saved copy, the guided card's window, the selects' widths (states `theme-choice-settings-phone` and `-desktop`) and the printed theme (state `theme-choice-text-dark`) are runtime logic and recorded boxes; a re-measure shows as the texts measured again in the theme's fonts, from recorded text widths per font, and the blocks measured again. |
| `test_timeline_figure_browser.py` | logic | moved by `layout-logic-to-fake-browser` | Rows in order, the drill-down, the filter and print's rows are runtime logic; a phone's width with every row open reads the recorded states `timeline-phone-light` and `timeline-phone-dark`; the anchor row centred on opening, each row's height of at least 2.4rem and a block link's landing read the state `timeline-anchor`, whose recording holds the box the runtime reads before it scrolls and where the link scrolled. |

That makes 35 logic files with 299 collected tests and 17 hot files with 188. Of the named
exceptions, 37 collected tests of logic files stay on the real browser and 19 of hot files move to
the fake. Once every package has landed, 206 of the 487 run in the one real Chromium, and a landing
runs them only when a recording is stale (below). `more-logic-to-fake-browser` added the 37th, the
table headers' phone tap. `layout-logic-to-fake-browser` took `test_pdf_inspect.py` out of the table, as it reads the
recorded PDF and drives no browser. `viewer-logic-to-fake-browser` left on the real browser the
comments' marks of what is on screen after a scroll and its 9 collected tests of paged figure
fixtures, and `test_live_web_browser.py`'s 14 (their rows).
`browser-door-recorder` added two files: `test_browser_door.py`, logic, with 5 tests, and
`test_door_recordings_browser.py`, hot, with one test per top-level state; `spawn-free-browser-tests`
replaced it by the generator `test/browser/record.py`.
`hot-tests-record` moved the 12 named tests of hot files to the fake, 13 collected.

## The fake browser

**Picked: happy-dom 21.0.4** (published 20 Oct 2026). It runs in Node, as the DOM tier did, and
the probe below shows it gives most of the answers the runtime needs on its own.

The probe ran the three candidates on 22 Nov 2026: happy-dom 21.0.4, jsdom 31.0.1 and linkedom
0.18.12, the version the DOM tier pinned then.

| Answer | happy-dom | jsdom | linkedom |
|---|---|---|---|
| `getComputedStyle` from the page's stylesheets, `var()` resolved | yes | yes | throws |
| media rules in the cascade, and `matchMedia` | yes | `matchMedia` throws | throws |
| `ResizeObserver`, `IntersectionObserver`, `scrollIntoView`, `setPointerCapture`, `Element.animate` | yes | none | none |
| focus, a checkbox's click, a summary's click, `dialog.showModal` | yes | all but `showModal` | none |
| `localStorage` and `sessionStorage` | yes | throws in a page without a URL | none |
| `navigator.clipboard` and `crypto.subtle` | yes | none | `crypto.subtle` only |
| layout: boxes, client and scroll sizes | 0 | 0 | 0 or none |

happy-dom also has `PointerEvent`, `TouchEvent`, the `Selection` API and `window.open`; the probe
asked those of happy-dom alone. It lacks the Popover API and CSS highlights.

Run on the feature fixture built with the library fakes, happy-dom ran the artifact's own runtime
to its `obs-startup ready` mark in about 0.4 s, with no error. It needed three stand-ins: the
compression streams and `structuredClone` taken from Node, the `Option` constructor, and a canvas
text measure. Not picked: jsdom, which lacks the observers, `matchMedia`, `scrollIntoView`, the
clipboard and `dialog.showModal` that the runtime calls; and linkedom, which has no computed style, focus or
form behaviour. The DOM tier stood those in by hand, with every element 384 by 24 pixels
(`artifact-harness.cjs`), until it moved to the fake browser.

**What happy-dom cannot give, and the recordings supply:**

- every layout answer: an element's box and client rects, its client, scroll and offset sizes,
  the window's inner size, and the entries a `ResizeObserver` reports (happy-dom answers 0);
- where an element ends up after `scrollIntoView`, with its scroll margin and the sticky band;
- text widths: happy-dom has no canvas context, and `table.js` sizes columns by `measureText` in
  the theme's font;
- a decoded image's natural size;
- print layout: page breaks and the printed PDF, which `test_pdf_inspect.py` reads;
- what the viewer's scripts-only sandboxed frame refuses (storage, separate windows, modal
  dialogs, downloads, the clipboard, printing): happy-dom enforces no sandbox;
- `document.fonts`: happy-dom has none, so its ready state is recorded.

**What the fake's stand-ins add without a recording:** the `Option` constructor; the Popover API
(`showPopover`, `hidePopover`, `:popover-open` and light dismiss), which happy-dom 21 lacks;
`window.print`, which fires `beforeprint`, applies print media and fires `afterprint`; and Node's
compression streams, `structuredClone` and `crypto`; and `MessageChannel`, whose posted message is a
task of the page's clock. On a page with a bound (`FakePage.bound_tasks`), a task that runs past it is stopped, as a browser's
hang monitor stops a locked page: the page is then locked and every later wait on it goes
unanswered, so a test that bounds a step sees it time out (`test_fake_browser.py` holds both). `history.pushState` and `replaceState` fire no `hashchange`, as in Chromium; happy-dom fires one a task later, which the fake stops. The `overflow` shorthand sets `overflow-x` and `overflow-y`, which happy-dom left unset. happy-dom's classes, and so their prototypes, are shared by every window of the host: a stand-in on a prototype is installed once over happy-dom's own and answers from the page of the element it is called on, for a stand-in that wrapped the one before it kept every earlier window alive. The host runs with a bounded old space (`fake_page.py`, `HOST_HEAP_MB`), so V8 collects before a long run's garbage grows to gigabytes. Each other stand-in is held to an expectation
below, so its behaviour is checked against the recorded Chromium, not just written down.

The probe also found that happy-dom kept a media rule's colour after a viewport change. So the fake
opens a page at its state's viewport instead of resizing it, and a test that resizes stays hot
unless a recording covers each size.

**How a test drives it.** The fake is a Node process per test worker that hosts happy-dom, as the
page pool hosts Chromium. A `fake_page` fixture in `test/conftest.py` hands each test a Page-like
facade:

- `goto`, `evaluate`, `wait_for_function`, `keyboard.press`, `mouse` at a recorded box,
  `set_viewport_size` (it reopens the page), `resize` (it resizes the open page in place, firing `resize`) and `emulate_media`;
- `locator` with CSS selectors and `click`, `fill`, `press`, `text_content`, `get_attribute`,
  `count` and `is_visible`, where visible means a computed display and visibility that are not
  hidden and a box that is not empty.

Playwright's text and role selectors do not exist there: a test that moves rewrites them as CSS
and a text filter. A method the facade lacks fails, naming the method and this note. The fake
blocks the network as `network_guard.py` does, through happy-dom's fetch interceptor, and lets
through only the local servers a test starts.

**As built** (`fake-browser-door`): the host is [fake-browser.cjs](fake-browser.cjs), the facade
[fake_page.py](fake_page.py) with its `expect`, and `fake_page` in `test/conftest.py` hands a test
one page; the moved files carry the `dom` mark instead of `browser`. Four things the design above
did not name were needed:

- **The page's clock.** A page's timers, animation frames and idle callbacks run on a virtual
  clock. A wait runs the page until its condition holds, moving the clock to the next task only
  when the page has nothing else to do, and fails once nothing is left to run or the clock passes
  the timeout; between two requests one frame passes. Work the page awaits outside happy-dom, its
  compression streams and digests, keeps it busy until it ends. No wait reads wall time.
- **`light-dark()`.** happy-dom 21 drops a colour it cannot parse, so every colour the stylesheets
  give through `light-dark()` computed empty. The fake resolves it by the root's computed
  `color-scheme` and the device's preference, light in print; the colours it gives are hex, where
  Chromium gives `rgb()`, so a test compares two computed colours, never a colour with a literal.
- **Scoped selectors.** A locator inside another matches within the outer element's subtree only,
  as Playwright's do, so an ancestor outside it never satisfies a descendant selector.
- **User-agent rules.** happy-dom 21 has no rule for `[hidden]` or a closed popover; the fake adds
  Chromium's, display `none` at the user-agent level, so an author's display still wins.

happy-dom's cascade matches every style rule against every element it computes, which made a page
of 266 rows several times slower than Chromium; the host skips a rule whose subject needs an id,
class or tag the element lacks. The fake is still slower than the headless shell on large tables:
`test_register_passing_browser.py` took 38 s alone where Chromium took 13 s, mostly in the
runtime's own `getComputedStyle` calls.

happy-dom also asks a preflight `OPTIONS` before every cross-origin request, where Chromium asks
only before one that is not simple: a local server a test starts for a file page answers it. And
`print()` fires `beforeprint` and `afterprint` with no print media in between, since nothing is
laid out for print; `emulate_media` gives print media.

The fake does each piece of work once, since the suite opens some 1000 pages. A style is computed once
for all elements with one parent style and one set of declarations; a rule is tried only on an element
that has the id, class, attribute or tag its selector needs, and an ancestor its compounds need; a query
and an element's key are kept until the document changes; and a node's cache maps are made when first
used. None of these changes an answer: the conformance check holds each state to Chromium's.

A page whose main thread locks ends the host after `REQUEST_BOUND` seconds, and the test fails naming the
loop; the next test gets a fresh host. A test whose subject is such a page bounds its tasks
(`FakePage.bound_tasks`), so it does not spin that long.

The default answers are listed in each test's report, in the section "fake browser: default
answers", as `<call> <element key> -> <answer> (<times>x)`; the key is
[door-key.js](door-key.js)'s, which the recorder and the replay share.

**As built** (`browser-door-recorder`): replay, below, and the stand-ins its conformance check
required, each found where the fake answered otherwise than the recorded Chromium:

- **`popstate`.** Chromium fires `popstate` and then `hashchange` on a fragment navigation;
  happy-dom fires only `hashchange`, and the runtime opens a chapter on `popstate`. The fake fires
  `popstate` just before it.
  `history.pushState` and `replaceState` fire neither in Chromium, where happy-dom 21 fired
  `hashchange` for them too: the fake stops that `hashchange`, so the runtime does not open a chapter
  a second time (which rendered it anew and dropped a search hit's marks).
- **Focus.** `focus()` on an element that cannot take focus (a plain `span`, a hidden or disabled
  control) does nothing, and a dialog that opens focuses its first focusable descendant and gives
  focus back to the element that had it as it closes; while a modal dialog is open, the document
  outside it is inert, so `focus()` there does nothing; happy-dom focused anything and moved no
  focus for a dialog.
- **Initial values.** happy-dom leaves a computed property that no rule sets empty; the fake gives
  the initial value of each the runtime reads (padding, margin and border widths `0px`, visibility
  and overflow `visible`, a transparent background).
- **The window's own properties.** A getter that throws, defined on happy-dom's window object, reads
  as `undefined` inside the page; the viewer frame's refusals are defined on the page's own global.

**As built** (`more-logic-to-fake-browser`): three things the moved files asked of the fake, each
held by `test_fake_browser.py`:

- **`TextEncoder`.** happy-dom's is Node's, whose bytes are Node's `Uint8Array`, so the runtime's
  `bytes instanceof Uint8Array` refused them. The stand-in hands them over as the page's own.
- **Requests.** `on("request")` hears each request the page makes through happy-dom's fetch, as
  Playwright's does. happy-dom's CORS preflight passes the same interceptor, where Playwright
  reports none, so no `OPTIONS` request is reported.
- **A classic script's `this`.** happy-dom 21 ran a script as a function called without `this`, so a
  UMD bundle (math.js, pdf-lib) set no global; and its dynamic-import rewrite could not parse
  math.js. A script's `this` is its window, and a script that rewrite cannot parse runs as written.
- **A used width and height.** An `auto` computed width or height is, as in Chromium, the recorded
  border box's less its paddings and borders; with no recorded box it stays as happy-dom computes it.
- **Keyboard scrolling and user activation.** `PageDown` and `PageUp` scroll the focused element's
  nearest scroller (else the document) by seven eighths of its client height, and a pointer press or
  a key marks `navigator.userActivation` as active, as in Chromium.
- **Scroll events.** Setting a scroll position that changes it fires the element's `scroll` event a
  frame later, once a frame (happy-dom 21 fires none). After `scrollIntoView`, each ancestor with a
  recorded scroll position at the step reached takes it, as Chromium scrolled every box between.
- **Routes.** `route(glob, handler)` sends each matching request to the test's handler while the
  call that made it runs: the host writes the request on its channel, the facade (`fake_page.py`,
  `FakeBrowser.call`) calls the handler with a `Route` and writes back its `fulfill`, `abort` or
  `continue_`. A handler must not call the page, whose call is still running. The fake holds a
  fulfilled answer to the browser's rules: a redirect follows the request's redirect mode
  (`error` fails, `follow` asks the route again); a cross-origin CORS answer needs its
  `Access-Control-Allow-Origin`, and the page reads only the safelisted and exposed headers; the
  headers the handler sees are the page's own with `Origin`, `Referer` as the referrer policy allows
  and the context's cookies (`context.add_cookies`) as the credentials mode allows. A routed `goto`
  serves the handler's answer as the document, whose `Content-Security-Policy` header holds: a
  `sandbox` without `allow-same-origin` gives an opaque origin whose storage throws, and
  `connect-src` (else `default-src`) refuses a request with a `securitypolicyviolation` event before
  it reaches a route. A manual redirect, `fallback` and `continue_` with overrides are refused.
- **The hit test.** At the centre of an element a state's `hits` name, `elementFromPoint` answers
  the element Chromium found on top there (the expectation `hit`); any other point walks the boxes
  in reverse document order, which knows no stacking order.
- **Downloads.** A click on a link with a `download` attribute that no listener prevented downloads
  its blob: or data: URL instead of navigating, and `expect_download` hands the file over, with its
  `suggested_filename` and `save_as`.

**As built** (`dom-tier-on-fake-browser`): the DOM tier runs on the fake browser and linkedom is
gone. [artifact-harness.cjs](artifact-harness.cjs) loads the fake's host as a module in its own
Node process, so its steps drive the page's runtime directly, and opens a rendered artifact as a file
page: the page starts its own scripts as a reader's browser does, on the page's clock, until its
ready mark. Given a state's recording, the page answers its layout calls from it, from the step the
harness has reached (`reach`), as `fake_page` does; otherwise it gets the door's defaults.
[artifact-ui.cjs](artifact-ui.cjs), the interim adapter's contracts, opens its artifact through the
harness. What changed for them:

- **The runtime without its bars.** The contracts are those of the runtime alone: every mode holds
  back the page's storage and bar scripts (`hold`), and a mode that tests a bar runs it itself, after
  its own stand-ins (a storage that refuses, a clipboard), named in stacks as its file.
- **Stand-ins only for the case under test.** Selections are made with the fake's Selection API, a
  saved copy is parsed with the page's `DOMParser`, and the page's own `structuredClone`, `Node`,
  `CSS` and `Blob` serve; a stand-in a contract still sets (a refusing storage, a clipboard, a
  failing save, an image that never decodes) is defined on the page's own global, as the fake's
  refusals are.
- **Time on the page's clock.** A chapter's tables, page numbers and review rails come a few frames
  after it opens, as in a browser: a contract awaits the chapter's ready promise or the page's own
  condition (`wait`, `until`) on the page's clock, where linkedom's stand-ins ran every frame at
  once. `runTimers` runs the timers and frames the page has asked for.
- **A separate window.** The fake's `window.open` gives a window, as a top-level Chromium does, so
  the floating window opens there; the contract that reads it in the page refuses the window
  first.

**As built** (`layout-logic-to-fake-browser`): the nine files of package 5 that still drive a
browser run their logic tests on the fake browser, 66 collected tests, from recordings of the 27
states they open; their named exceptions, 35 collected tests, carry the `hot` mark and keep their
real fixtures. `test_pdf_inspect.py` left the table: it reads the fixture's printed PDF,
`recordings/fixture-print.pdf`, which the recorder (`record.py print`) prints at the
door's build instant, so two recordings are equal, and it drives no browser. What it took:

- **A state of a test's own page.** A state's artifact is a function of the test module that
  returns the Document or the artifact's HTML, built in a fresh folder. A logic test opens its state
  with `door.open_recorded` (its artifact from `door_artifact`, its context, its
  recording, its steps up to the one it needs); a served copy or a variant of the same page (other
  settings, a saved copy) opens at its own address and replays the same recording, since keys, not
  the page, select an answer.
- **Hot exceptions in a moved row.** A logic file's row says moved once every test of it but those
  with the `hot` mark takes the fake browser ([test_browser_door.py](../structure/test_browser_door.py)).
- **No layout in a logic test.** A box, size, fit or page break a moved test measured is asserted
  by a hot test of its file that opens the same page, or dropped; a re-measure after a theme choice
  is asserted as the texts the runtime measures again in the theme's fonts. The viewer frame's
  tests whose subject is not the sandbox open the artifact as a top-level page, and the moved tests
  run at their state's viewport.

What the moved files asked of the fake, each held by `test_fake_browser.py`:

- **Logical margins, paddings and borders.** happy-dom 21 computed no length for `margin-block` and
  its longhands, which `pages.js` reads, and dropped `border-inline`, which the figure frame sets; in
  the horizontal, left-to-right writing mode of every page, a logical side is set and read as its
  physical one, a border's whole value on each side.
- **An SVG `<style>`.** happy-dom 21 read the markup after an inline SVG's `<style>` as its text and
  lost it; the end tag closes it in any case.
- **Computed values as Chromium writes them.** A whole `light-dark()` pair in any property is the
  used scheme's colour, a `calc()` of pixel lengths is its length, and `font` is written with
  pixel sizes and line height and a numeric weight, the font `table.js` measures in; `line-height`
  is in pixels where it is a number or a length, and `th` is bold. A custom property keeps what it
  was given, as in Chromium.
  `inherit` in an inherited property takes the parent's value over the element's earlier rules, and a
  font size in CSS math or container query units (`cqw`, `cqh`, `cqi`, `cqb`, `cqmin`, `cqmax`) is
  computed against the content box of the nearest size container, from its recorded box, else the
  viewport.
- **`innerText`** breaks the line around every block-level child, a list item among them.
- **A media change on an open page** gives its computed styles anew, so a print rule takes effect.
- **A phone's state** is a touch device at its scale: `(pointer: coarse)` and `(hover: none)` match
  and `devicePixelRatio` is 3. Playwright's `on("dialog")` hears an alert, a confirm or a prompt,
  which the fake dismisses as Playwright does.

**As built** (`hot-tests-record`): the fourteen hot files record. A hot test names, as its `hot`
mark's arguments, the recordings of the pages it visits: a state of
[expectations.yaml](expectations.yaml) or `fixture-print`, the printed PDF. The 35 hot exceptions of
`layout-logic-to-fake-browser` name theirs too. [test_browser_door.py](../structure/test_browser_door.py)
holds every hot test to a recording, but those its RECORDS_NOTHING names with why: paint
timing, the page pool, the recorder itself, the library doors' pages, which hold no artifact, and the
chapter sweep's child. A hot row's Package reads ``recorded by `hot-tests-record` `` once every test of
its file but the hot ones takes the fake browser. The 18 states it added are the pages these files
visit at their own viewports. The 12 tests the rows name as moving to the fake run on `fake_page` from
those states, 13 collected: a phone deck test ran at 360 and 390 px and runs at its state's 390. What it took:

- **A state's own reads.** A state's `reads` (`<selector>|<property>`) are cascade reads of the
  elements its selectors find, after each step, beside the runtime's own: the appearance and
  local-theme states read the painted colours of the root, the body, a heading and a paragraph, and
  the callout tones' state reads each tone's border, fill and title. So the conformance check holds
  the fake's cascade to the colours the hot tests check.
- **Two scrolling states.** The fake cannot lay out the paged view of the fixture Document or the
  figures Document on the door's defaults: `pages.js` measures a sheet it creates and removes while
  it paginates, which no recording taken after a step holds. Their states,
  `fixture-scrolling-desktop` and `figures-scrolling-desktop`, open the same Documents in the
  scrolling layout, in which the figures' checks read them anyway.
- **Rounds.** Where the fake cannot take every step of a state on the door's defaults, the recorder
  lists it again on the recording it just took, up to three rounds (door.py, ROUNDS).

What the recordings found of happy-dom 21, each held by `test_fake_browser.py`:

- **CSS math.** It kept a `calc()` with a factor as written and dropped `min()`, `max()` and
  `clamp()`, and with them the reader's padding `max(1.5rem, var(--chapter-nav-width))`; the fake
  computes them in px, rem, vw and vh, and sets a padding or margin shorthand that holds one side by side.
- **A selector list's weight.** It weighed a rule by the first selector of its list that matches,
  so `@media print { :root, :root[data-theme] { color-scheme: light } }` lost to `:root[data-theme="system"]`;
  the fake weighs it by the most specific, as Chromium does.
- **color-scheme** is inherited, as a form control's computed scheme shows.

**As built** (batch-e of `spawn-free-browser-tests`): what the moved checks of the appearance, theme
choice, reading shell, table rows, features, feature layout and artifact files asked of the door:

- **Named keys.** [door-key.js](door-key.js) names a table row by its `data-row-key`, detail owner or
  pipe table node id (`tr@…`) and a paper sheet by its chapter and its place among that chapter's
  sheets (`section@sheet=<chapter>:<n>`, before any id), so a sort, an opened row or a book whose
  sheets get their ids only once laid out keeps the keys the fake asked while it worked. Where a
  recording holds no key for a named row, the fake finds it by the row's name wherever it stands
  (the paged reader's measuring sheet). A `<select>` is found among its siblings by a mark it
  carries, since happy-dom wraps it in a Proxy.
- **Sizes within a step.** A state with `within: true` records each client and scroll size an
  element answered within a step, in order (`size-sequence`), where one differs from its size after
  the step; the fake answers them in that order, the last of them until the step ends, then the size
  after it, so a cut the runtime measures before the step's own work opens the row is measured as in
  Chromium.
- **History writes.** `history.pushState` and `replaceState` fire no `hashchange` (or the fake's
  `popstate`), as in Chromium.
- **Steps.** `media` gives the page print or screen media; `lineHeight` computes in pixels.

**As built** (`viewer-logic-to-fake-browser`): the viewer frame and what the moved files asked of
the fake, each held by `test_fake_browser.py` or the conformance check:

- **The viewer frame.** `open_fake_viewer` (`viewer.py`) opens an artifact as the recorded viewer
  frame at 1100 or 390 px. It replays the frame's own answers of the state at that width (its
  refusals, `document.fonts` and the window's size; `door.frame_answers`), not its artifact's
  boxes, whose keys another artifact does not share. Besides the refusals, the frame's address is
  the recorded `about:srcdoc`, so the runtime takes no web route there; its top and parent are a
  stand-in for the host page and its frame element is null, so the canaries that read the sandbox
  flags cannot decide; and `document.featurePolicy` answers `clipboard-write` as recorded, so the
  clipboard canary decides as in Chromium.
- **`innerText`.** happy-dom 21 joined table cells with nothing, dropped a `<br>` and collapsed no
  white space. The fake follows the rendered text collection steps: a cell ends in a tab, a row in a
  line break, a block in one and a paragraph in two, and a hidden or closed part gives nothing; it
  replaces the block-break stand-in above. Its answers were checked against the one Chromium on a
  page of each case.
- **Table display.** happy-dom's display parser dropped every table value but `table` and
  `table-row`, so a cell's computed display was empty; it takes them, and `pre` keeps its white
  space.
- **Stand-ins.** A `DOMException` is the page's `Error`; `CSS.highlights` and `Highlight` hold the
  ranges the comments paint; a link with target `_blank` opens a popup that `expect_popup` hands
  over; `select_option`, `set_input_files` and `set_java_script_enabled` act as Playwright's.
- **The cascade's cache.** happy-dom keeps a computed style only through a `WeakRef`, so the
  garbage collector dropped it between reads; the fake holds it until happy-dom invalidates it.

**As built** (`spawn-free-browser-tests`, the decision and equation figures): the hot tests of
`test_pugh_figures_browser.py`, `test_pugh_solutions_browser.py`, `test_pugh_phone_browser.py` and
`test_equation_figures_browser.py` run on `fake_page` from states of their own, the phone deck's at
360, 390 and 1200 px on an emulated phone and the equations fixture's built with the real math.js
and Plotly (`equations-sweeps`). A state's steps may also click or tap an element, scroll one into
view or its content, wait for an element the page draws later, or press a key (door.py, run_step),
so the recording holds the boxes after a reader's action. What the moved files asked of the fake,
each held by `test_fake_browser.py`:

- **Scripts as Chromium runs them.** happy-dom 21 rewrites each `import(` it finds in a script's
  text by scanning it, and its scan of minified math.js lost a string's end, so the script no
  longer parsed; where the rewritten script does not parse, it runs as written. A classic script's
  `this` is its window, so a UMD library sets its global there.
- **A value returned twice** is serialized twice, as two Plotly traces that share their x values;
  only a value that holds itself is refused.
- **Logical shorthands.** `padding-inline` and `margin-inline`, `-block` compute as their two sides,
  or one where they are equal. `transform` is `none` where no rule sets it.
- **A width or height that is no length** (a percentage, auto) is layout: it resolves to
  Chromium's recorded answer, else to the recorded box less its paddings and borders, as Plotly
  reads its chart's width.
- **Pointer capture.** The element that captured the pointer receives its moves and its release
  wherever the pointer is, then loses the capture, so a dragged axis label can pass another axis.

Every hot test of these files moved. Two read the lines of a text through a `Range`: a state's `ranges` (selectors) record the client rects of each text node inside the elements they find, keyed
`<element key>|text:<n>` (the text-rects expectation), and the fake's `Range.getClientRects` and
`getBoundingClientRect` answer from them, with the border boxes of the elements the range holds whole.
Whether a key is covered once scrolled into view reads a scroll step with `hit: true`, which records
the key's box after the scroll and the element Chromium's hit test finds at its centre (the hit
expectation); the fake's `elementFromPoint` answers a recorded point with it.

## The browser door's expectations

An expectation is one thing obs-html relies on the browser for. They live in
[expectations.yaml](expectations.yaml), in the form of the fakes decision of 22 Nov (kern#8,
`expectations-pooled-by-name`): each holds its **name**, its id; the **given** precondition, the
context a state must have for it to be asked there (`frame: top`, `frame: viewer`, and `step: last`
for one asked only after a state's last step); and the minimal **answer** the runtime relies on.
It names no engine: the one Chromium and the fake answer the same expectation. Each also has its
**statement**, a sentence, its **probe**, a page function that asks it, and its **kind**:
**supplied** (the fake answers from the recording) or **computed** (happy-dom or a stand-in
answers, and the conformance check holds that answer to the recording). An expectation states only
what would break its reader if it changed: `cascade` records each property the runtime read of each
element, not every property of it.

| Name | obs-html expects | Kind | Runtime callers |
|---|---|---|---|
| `box` | An element's border box and client rects, in viewport pixels. | supplied | `pages.js`, `table.js`, `figures.js`, `hover-card.js`, `options-menu.js`, `pugh-figure.js`, `timeline-figure.js`, `bars/comments.js` |
| `sizes` | An element's client, scroll and offset sizes, its offsets and its scroll position; the window's inner size. | supplied | `pages.js`, `table.js`, `pipe-tables.js`, `artifact.js`, `equations.js` |
| `resize` | A `ResizeObserver` reports an observed element's content and border box once after it is observed. | supplied | `figures.js`, `table.js`, `pipe-tables.js`, `pugh-figure.js`, `equations.js` |
| `scroll-into-view` | After `scrollIntoView`, the element's top and the document's scroll position. | supplied | `artifact.js`, `bars/search.js`, `bars/comments.js` |
| `text-width` | A canvas 2D context measures a text's width in a font. | supplied | `table.js` |
| `image-size` | An image of an asset decodes to its natural width and height. | supplied | the image tests (`test_images_from_assets.py`) |
| `fonts` | `document.fonts.ready` resolves, and the font set's status is loaded, before the first chapter is painted. | supplied | `pages.js`, `table.js` |
| `viewer-frame` | In a scripts-only sandboxed srcdoc frame, storage, cookies and history throw, `window.open` returns `null`, modal dialogs and print return at once and fire nothing, and the clipboard refuses; the frame's address is `about:srcdoc`, its top and parent are another window, it sees no frame element, and its permissions policy denies `clipboard-write`. | supplied | the canaries, `capabilities.js`, `storage.js`, `tables.js` |
| `cascade` | Each computed value the runtime reads of an element, such as its `display`, `visibility`, `font`, `lineHeight`, `paddingLeft`, side borders, overflow and `--hover-card-gap`. | computed | `pages.js`, `table.js`, `figures.js`, `hover-card.js`, `pugh-figure.js`, `artifact.js`, `bars/comments.js` |
| `media` | `matchMedia` matches each query the runtime asks and each media rule of the stylesheets at the state's context. | computed | `notices.js`, the stylesheets |
| `events` | A click on a button, a checkbox, its label and a summary fires its events in order and toggles the checkbox and the details. | computed | every control |
| `focus` | `focus()` moves `activeElement` to a focusable element and not to a disabled or plain one, and a modal dialog takes focus and gives it back when it closes. | computed | `artifact.js`, `bars/search.js`, `guided-card.js`, `notices.js` |
| `popover` | `showPopover` opens a popover and `:popover-open` matches it, an `auto` popover closes when another opens and a `manual` one stays, and `hidePopover` and `togglePopover` close and open it. | computed (stand-in) | `filter-fields.js`, `hover-card.js`, `options-menu.js` |
| `frames` | `requestAnimationFrame` callbacks run once each, in order, a nested one in a later frame, and a cancelled one never. | computed | `artifact.js`, `pages.js`, `figures.js`, `artifact-data.js` |
| `storage` | `localStorage` and `sessionStorage` keep a value of the page's origin. | computed | `storage.js`, `bless.js`, `tables.js` |
| `print` | `window.print()` fires `beforeprint` first. The fixture's printed PDF is a supplied answer that `test/browser/record.py` records, and the contract test holds the fake's print to Chromium's. | computed | `pages.js`, `figures.js`, `hover-card.js` |

A probe asks only what a page function can: the light dismiss of a popover on Escape or a
pointerdown outside it, Tab's order and Enter or Space on a button need trusted input, which a page
function cannot give, so they are no probe's answer. The one Chromium fires `beforeprint` on a
page's first `print()` only and never `afterprint`: the `print` probe runs once, after a state's
last step, and ends the print with an `afterprint` of its own, so the runtime leaves its print
preparation.

The page pool's own tests, which crashed and stopped a real browser to show its reuse, crash and
hang handling, went with `spawn-free-browser-tests`: the pool serves the one contract test alone.

## Recording and replay

**A state** is what a recording is taken in: a fixture artifact, a context (viewport, device scale,
touch, colour scheme, reduced motion, screen or print media, top-level page or viewer frame) and
the steps that lead there (open the page, open a chapter). Step 0 is always the opened page. The
states are those the hot tests visit, plus one per fixture and context that the logic tests open:
desktop 1280 by 720, the viewer frame 1100 by 700, and a phone 390 by 844.
[expectations.yaml](expectations.yaml) holds them; `browser-door-recorder` recorded two,
`features-desktop`, the feature fixture opening `figures` and then `prose`, and
`preview-viewer-frame`, the preview of `test_sandboxed_preview_browser.py` in the viewer frame;
`layout-logic-to-fake-browser` added those of the files it moved (below), `hot-tests-record` those
the hot files visit, and `viewer-logic-to-fake-browser` two more viewer-frame states:
`preview-viewer-phone`, the same preview at 390 by 700, and `remote-images-viewer-frame`, the
remote images of `test_images_from_assets.py`. A state's artifact is a
Document file or a function of a test module that returns the Document or the artifact's HTML. A
phone's state has the scale and touch of `test/conftest.py`'s `PHONE_CONTEXT`, 3 and true, and is
recorded by `record.py`.

**An element's key** is the same in both engines: the id of its nearest ancestor that has one,
then its tag and position among its siblings of that tag below it. `test/browser/door-key.js`
computes it and finds the element a key names; both the recorder and the fake load it. It counts
siblings by a mark set on the element, not by identity: happy-dom can hand out a select element as
a proxy of the child its parent lists.

**Within a step.** A page function that scrolls and hit-tests many times in one step, as the
covered-control sweep's check does, reads what no answer after the step holds. A state with
`within: true` records each box `getBoundingClientRect` answered within each step in order
(`box-sequence`) and where a `scrollIntoView` left its scrollers (`scrolled`); with
`within: hits` also each client-rects, `checkVisibility`, client, offset and scroll size and
scroll-offset answer and every `elementFromPoint` by its point (`rects-sequence`,
`visible-sequence`, `sizes-sequence`, `scroll-sequence`, `hit-sequence`), each unrounded and with
its scroll epoch, the key of the element the step last scrolled into view. The fake answers a key
with the next answer of the page's current epoch, else the last of an epoch it has been at, so a
page that asks a key more or less often than Chromium did between two scrolls still gets
Chromium's answer for where it then stood; an element Chromium's step never asked
`checkVisibility` of is not shown, and once the step ended (`end_step`) the step's answers after
it answer again. Such a state names `unasked: [cascade]`, whose reads other states hold the fake
to, and an entry the fake would answer alike from the ones before it goes. Listed again on the recording just taken, the fake's page goes down Chromium's path.

**Recording.** [record.py](record.py) is the recorder, a generator and no test. A test run calls it before
its first test (`test/conftest.py`, `record_states`): a run of the whole suite has every state recorded whose
recording is missing or stale, a run of named tests only the missing ones. By hand, `uv run python
test/browser/record.py` records every stale state, `--all` every state, or the states it names (`print` is
the fixture's print). It records states side by side, one Chromium and one fake browser for each core, and
one digest of all inputs tells it that nothing changed. The recordings hold no source: Git ignores
`test/browser/recordings`, and a run makes them again.

[door.py](door.py) records a state. First the fake runs it on the door's defaults and lists, by step, each
key and call the runtime asked, the stylesheets' media rules and every image, whose decoded size a test
reads where the runtime does not. Then the one Chromium opens the state and takes each step. Its answers can
send the runtime down other branches, so the fake runs the state again on them, and where the page then asks
more, Chromium records it again, until it asks no more. Where a recording from before has the same steps,
Chromium starts with the keys that one asked, and mostly opens the state once; no answer of it is kept. The door awaits
`obsArtifact.whenChapterReady()` and then two animation frames before running any probe, so
deferred content and its anchor scroll cannot split the measurements. A failed chapter load
refuses the recording. A recording as `door.load_recording` gives it:

```yaml
state: features-desktop
artifact: test/fixtures/documents/features.json
context: {viewport: [1280, 720], scale: 1, touch: false, scheme: light, motion: no-preference, media: screen, frame: top}
steps:
- open: page
- {open: chapter, id: figures}
stepsDigest: sha256:…
artifactDigest: sha256:…
chromium: <version> (Playwright <version>)
answers:
- step: 0
  asked:
    box: ['#overview > div:1']
    cascade: ['html:1|fontSize']
  box:
    '#overview > div:1': {border: [0, 64, 1265, 316.52], rects: [[0, 64, 1265, 316.52]]}
  cascade:
    html:1|fontSize: 16px
```

**One file a state.** A recording lies in `test/browser/recordings/<state>.json`, 15 MB for all states. The
steps are not written: `stepsDigest` holds the recording to those of `expectations.yaml`. All states take a
4-core machine some 4 minutes, and less where the recordings from before name the keys to ask.

`sharedSheets`, where a state has it, lists the chapters of each sheet that short chapters share. The
paged reader tries them on a measuring sheet it removes within the step, which no answer after the
step holds, so the fake reads from this list which of them fit together; without it none do.

`artifactDigest` is the SHA-256 of the artifact the state opens, with its data island decoded and
its source archive listed by member name and member SHA-256, built with the library fakes and
the build time fixed by `SOURCE_DATE_EPOCH`. It is built from its own folder, outside this
checkout: a build records the commit and version of the repository it runs in as its target
(spec/artifact-ui.md, Generation provenance), which made every commit change every digest. Built
so, two builds were byte-identical across a commit on 22 Nov 2026. The island and the archive are
decoded, and a Mermaid drawing's lengths are left out, which the build machine's fonts give. The
island and the archive are decoded because the same bytes compress to others under another zlib (Windows' Python ships
zlib-ng, Linux's zlib), and a ZIP member records the platform that wrote it, so a raw digest named
the host, not the page. The page still records
obs-html's own version, which the door fixes for a state's artifact, so a version bump alone stales nothing.

**Replay.** The fake opens a state with its recording. A step counts as reached as it begins, and
from then on the fake answers every supplied call for a key from the latest step reached that
recorded it: boxes and client rects, sizes and offsets, the window's inner size, the observers'
entries, text widths by font and text, decoded image sizes, `document.fonts` and where
`scrollIntoView` scrolls the document. It keeps no call order but one: in a state that names
`within: true`, within a step after the opened page, the recorder logs in Chromium each box `getBoundingClientRect` answered, by key in the
order the page asked, and the scrollers each `scrollIntoView` moved (door.py, `take_step`). Where a
key's logged boxes differ from its box after the step, as a box the runtime reads before it scrolls
does, the recording holds them as `box-sequence`, and the fake answers that key's calls in that order
before it answers the step's box; it sets the scroll positions of `scrolled` on a `scrollIntoView`
of that element. An observed element whose recorded resize answer a newly reached step changes is
reported again a frame later. Otherwise a recorded scroll position is not replayed: the runtime sets
its own. The contract test holds `box-sequence` and `scrolled` to Chromium as it holds the answers. A state opens with no storage kept from the page's earlier openings, as the recorder's new context opens it. The hit test (`elementFromPoint`) paints an element inside a positioned element with a z-index, its outermost one, at that z-index above the others, and an element with no recorded box lies inside its nearest ancestor with one: a state that records the boxes of a band's controls and of the page's outer elements answers which control a point reaches without recording every element. A client or scroll size the page read within such a step, where one differs from the size
after it, is recorded in the order read (`size-sequence`), so a cut a row loses within the
step it opens in is still measured as Chromium measured it.

A key with no recorded answer gets the door's default: an empty box for an element whose computed
display is `none` or that is not in the document, else a box of 384 by 24 pixels at the viewport's
origin, the size linkedom's DOM tier gave every element. The fake lists
each default it gave in the test's report. In a viewer-frame state each call the recording lists
under `viewer-frame` is applied as it says: it throws, returns its value (`null` for
`window.open`) or rejects, and fires the events recorded with it.

**Conformance.** [test_browser_door.py](../test_browser_door.py) runs without a browser in every
landing. For each state, it opens the state in the fake with its recording and, after each step,
asks every computed expectation with the keys the recording lists, and compares with the recorded
Chromium answer, naming the state, the step, the key and both answers where they differ; where the
state's artifact no longer builds to the recording's digest, it says that too. This is the proof
that the fake answers like the browser for what obs-html relies on. A state with `within: hits`,
the sweep script's checks and the reading walk, takes seconds to replay and its own test
replays it in every landing, so its conformance runs with the hot tests.

### Probes

A layout check reads its answer in Chromium, not on the fake. Its page function is a module constant of
the test that asserts on it, named by a `probe` step (`{probe: <name>, script: 'test/<module>.py::<NAME>'}`,
or a script file, with `arg`). Where the check needs the real mouse and keyboard, the name is a Python function of
that module, which gets the page and `arg` (`test_neighbour_blocks_browser.py`). The recorder runs it in Chromium after the steps before it and the
recording keeps its answer. The test reads `door.probed(<state>)[<name>]` and asserts on it, opening
no page. A probe that breaks is recorded as broken, with its error, and fails the tests that read it, not the
recording of the other states. A state whose tests read only its probes says `replay: false`: its recording holds the
probes' answers and Chromium's page errors (`door.page_errors`), no answers for the fake, and the
conformance check skips it. Where a test asks only what a page function answers of a page nobody
changed, a probe is the way: the feature fixture's covered-control sweep replayed 34 MB of layout to
work out again the faults Chromium had already named. The recording's `probeDigest` makes a changed probe stale its recording, as
a changed artifact does, and the contract test holds each probe's answer to Chromium. One state
serves one page and width: its tests' fresh starts are `reload` steps, an appearance a reader
chooses is a `select` step, so a page at a width is recorded once.

## When hot tests run

The browser door has one contract test, `test_browser_contract.py`, the one test that starts a real
browser; its cases are every state and the fixture's print. Every other test runs on the fake. The
recorder, `test/browser/record.py`, is a generator, not a test.

- **Stale recordings.** A recording is stale when its `artifactDigest`
  differs from its state's artifact as the tree builds it, its steps, its probes or the recorder changed (`door.py`, `recorder_digest`), or its `chromium`
  names another Playwright than the pinned one. A run of the whole suite records it again before the first
  test, and `test/test_hot_recordings.py` proves that none is stale then.
- **When the browser or its door changes.** CI's job `hot` runs the contract test on a landing that changes
  `test/browser` or the exact Playwright pin in `pyproject.toml`. It opens every state in Chromium a second
  time and names each answer that is not the recorded one, so a state whose answers vary from run to run shows.
- **What a change moves.** `answers_changed.py` compares two folders of recordings and names each answer that differs.
  CI's job `moved` runs it for each branch against main's answers of the last green night, which that nightly run keeps
  in GitHub's cache (a merge by the flow starts no run that could), and writes the result into the summary of the run, with
  the commit and the runner image of both sides. It judges nothing, for a wanted change moves answers too; where it could
  not compare, it says NOT COMPARED and why. Without main's answers it records those of the commit below.
- **Nightly.** CI records every state of main anew, and `moved` compares it with main's answers of the green night before
  and then keeps the new ones, so a drift of the installed browser or its fonts shows there.

Only the contract test starts a real browser: a pool's launch in any other test fails it, naming
the test (`refuse_browser_start` in `test/conftest.py`). SE's spawn guard does not see that start,
since Playwright's driver makes it outside the test's own calls. A run without `-m hot` skips the
contract test (`hot_runs`). Its cases share one xdist group, so one worker starts the one full
Chromium, the browser the PDF path finds and the one a reader opens; its phone is a context of the
same instance.

## Packages

In order. Each is a work issue of its own, sized small to medium. Its title is the name given, and
it updates the Package column of the rows it moves.

1. **`fake-browser-door`**: the fake browser. happy-dom 21.0.4 pinned in
   `test/browser/package.json` and its lockfile, the Node host, the `fake_page` facade, the
   stand-ins and the door's default answers. It moves the first logic files that need no
   recording, those of tables and counts on a top-level page: `test_cards_counts_quantities_browser.py`,
   `test_empty_groups_browser.py`, `test_reader_text.py`, `test_register_passing_browser.py`,
   `test_selection_rule_set_browser.py`, `test_shipped_features_browser.py` and
   `test_table_detail_fields_browser.py`. A file moves only where each of its tests passes on the
   default answers and asserts no layout.
2. **`more-logic-to-fake-browser`**: the other logic files that need no recording:
   `test_answers_browser.py`, `test_attachment_replacement_browser.py`,
   `test_document_number_browser.py`, `test_live_source_browser.py`,
   `test_property_editors_browser.py`, `test_references_browser.py` and
   `test_table_headers_browser.py`.
3. **`browser-door-recorder`**: the expectations (`test/browser/expectations.yaml`), `door-key.js`,
   the `hot` mark, the recorder on the one Chromium, the recordings' format, replay
   in the fake, and the conformance check `test/test_browser_door.py`. It records the viewer frame
   from `test_sandboxed_preview_browser.py` and marks the hot tests that need no change
   (`test_page_pool_browser.py`, `test_startup_browser.py`).
4. **`viewer-logic-to-fake-browser`**: the logic files that open the viewer frame or need a
   recorded refusal or decode: `test_attachment_editions.py`, `test_comments_browser.py`,
   `test_features_browser.py`, `test_file_offers_browser.py`, `test_images_from_assets.py`,
   `test_limited_host_browser.py`, `test_live_connector_browser.py`, `test_live_rows_browser.py`,
   `test_live_web_browser.py`, `test_source_files_browser.py` and `test_structural_nodes.py`.
5. **`layout-logic-to-fake-browser`**: the logic files that need recorded layout, with the states
   they open. Their hot tests move into the hot set: `test_bars.py`, `test_bless_browser.py`,
   `test_figure_links.py`, `test_notice_center_browser.py`, `test_pdf_inspect.py`,
   `test_pugh_figures_browser.py`, `test_pugh_solutions_browser.py`,
   `test_reading_shell_browser.py`, `test_theme_choice_browser.py` and
   `test_timeline_figure_browser.py`.
6. **`hot-tests-record`**: the hot files become hot tests that record, and their logic tests move
   to the fake: `test_appearance_browser.py`, `test_artifact_browser.py`,
   `test_callouts_embeds_attachments.py`, `test_chapter_sweep_browser.py`,
   `test_columns_browser.py`, `test_equation_figures_browser.py`,
   `test_feature_layout_browser.py`, `test_figure_frame.py`, `test_library_doors_browser.py`,
   `test_local_themes_browser.py`, `test_parity_browser.py`, `test_pdf.py`,
   `test_pugh_phone_browser.py` and `test_table_rows_one_line_browser.py`.
7. **`hot-tests-on-change`**: the run rules above. The staleness check in the landing, CI's job
   `hot` and its nightly run, `structure/test_quality.py` refusing a real-browser fixture outside
   the hot set, the pools reduced to the one instance, and docs/maintaining.md's Browser tests.
8. **`dom-tier-on-fake-browser`**: the DOM tier (`artifact-harness.cjs`, `artifact-ui.cjs` and the
   tests that run them) moves from linkedom to the fake browser and its recordings, and linkedom
   and its constant geometry go.
9. **`spawn-free-browser-tests`**: one contract test starts the real browser
   (`test_browser_contract.py`); every other test's assertions run on the fake, the PDF path's
   among them (`test/browser/fake_pdf.py`), and the recorder is a generator,
   `test/browser/record.py`.
