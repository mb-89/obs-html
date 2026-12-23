# Maintaining obs-html

Reader: whoever changes obs-html, runs its tests or releases it.

This page holds what obs-html's README held before the README became its one-page landing page
(work issue 75), as it stood.

## Core

This adapter is the component `obs-html` of obs (obs's `spec/design_input/components.md`), in a
repository of its own whose name it carries; from 5 to 22 Nov 2026 it was the folder `adapters/html`
of obs, whose history this repository continues. It depends on one core release, the tag of obs that
`[tool.uv.sources]` in `pyproject.toml` names: the adapter reads the core's schemas, its Document
contract, as the `obs` package's data and imports no core module. Its tests read the core's checkout
at that tag beside this repository, `../obs` (or the folder `OBS_CORE_ROOT` names), and install this
checkout as the component `obs-html` of a machine folder of their own. With that checkout set up
(`uv run python test/suite.py --setup` in it), the tests run from here and test only the adapter:

```sh
git clone -c core.autocrlf=input --branch <the pinned tag> <obs's address> ../obs
uv run pytest -n auto --dist loadgroup
```

The options run the tests side by side, one worker for each core, and keep a module's tests on one
worker, so what they share is built once.

Moving the pin is one change of that tag, made with `uv lock`. CI does the same
(`.github/workflows/test.yml`).

This page and the specification name a note of the core as obs's `<path>` and its section, a
note of that checkout; no link of theirs leaves this repository (`test/structure/test_links.py`).

## Work on obs-html

A person says "let's continue working on obs-html" to a session of the agent `dispatcher`, started in the
Claude app. It looks at the issues, starts the sessions that work them, and names what waits for the
person's yes. Nothing starts before that sentence, and no design or output goes in without that yes
(`se.yaml`, `by_rule`).

- `.flow/flow.html` is the flow's tool, the same file as in SE; `node .flow/flow.html help` lists its
  commands. A new version replaces the file.
- `.mcp.json` gives the tool to the sessions, and `.claude/agents/` starts the three roles.
- `.github/workflows/flow-merge.yml` merges an output that has its yes and then starts the release
  (`after_merge`). `flow-runner.yml` works one issue on API credits; no session starts it while
  `.flow/setup.json` says `"sign_in": false`, but the flow merges only where the file is there. Both run
  only when started. The flow's other two workflows are left out: one acts by itself on each change of an
  issue, the other starts paid runs on a clock.
- The flow finds its issues by labels, which this repository needs once: `node .flow/flow.html setup --write`,
  with a token in `GH_TOKEN`, makes them. It also writes the two workflows left out here, rules in
  `.claude/settings.json` and a draft into the checkout: remove those before you commit.

`se.yaml` holds the settings of the flow and of `RUNME.cmd`, which starts obs-html. `se.toml` stays beside it
while the release workflow and the core's component command read it.

## Release

A release is the tag `v<version>` on main, at the version `se.toml` holds. Nobody tags by hand:
each landing bumps that version, and on each push to main
`.github/workflows/release-tag.yml` runs se's release workflow (its copy,
`.github/workflows/release.yml`), which tags every version main carried without a tag. obs's
`obs-components install obs-html` finds it among the repositories of the owner that carry the topic
`component`.

Before the tag, the workflow's `prove` job runs `scripts/release_check.py`, which refuses a release
that removes a public name the last tag did not mark deprecated, and one that is not major yet
removes a name, changes a signature or newly requires a component. It then runs SE's suite against
the candidate and refuses a release that is not major where that suite fails. A release is major
where the major number rises, or the minor number below 1.0.0. The script's docstring defines the
public surface.

The landing that makes a breaking change adds its section to [docs/upgrading.md](upgrading.md),
headed `## obs-html <major>.<minor>` below 1.0, with each change's steps and check; SE's upgrade
guide links that guide rather than copying it.

## Branch cleanup

`.github/workflows/clean-branches.yml` deletes spent branches, as no session can delete one itself.
This repository owns it; se does not regenerate it.

- When a pull request closes, merged or not, it deletes that pull request's head branch.
- A run by hand (Actions, clean-branches, Run workflow) deletes every branch whose newest pull
  request is closed and whose work issue, the issue that pull request's description names, is
  closed. A landing branch's work issue is the one its work pull request names. The run's summary
  lists each branch it deleted and each it kept, with why. Its dry run lists the same and deletes
  nothing.
- It never deletes `main`, the default branch, a cloud session's `ccr-` or `claude/` branch, a fork's
  branch, a branch an open pull request heads or one that moved since its pull request's head; the
  workflow's header owns these guards.

To switch it off, disable it (Actions, clean-branches, the menu's Disable workflow), or delete the
file.

## Windows

obs-html passes its suite on Windows as on Linux: CI's job `windows` runs it there.
`.gitattributes` gives every text file LF on both, and CRLF to `*.cmd` and `*.bat`, which Windows'
command shell needs, but for `RUNME.cmd`, which `sh` reads too. `test/structure/test_windows_parity.py` holds those lines, the committed line
endings and the file names on either system. The core has no such file for its notes, so the clone command under
[Core](#core) sets `core.autocrlf=input`, which keeps their LF. A Mermaid drawing's lengths come from
the build machine's fonts, so the tests compare it without them (`test/browser/door.py`,
`without_font_measures`). A test compares paths as `pathlib` paths, never as
text joined with `/`.

## Adapter

obs finds this folder as the adapter component `obs-html` (obs's
`spec/design_input/components.md`), so `obs-document --adapter obs-html` builds with it, and
`adapter.json` declares that name, the contract version, the `obs-html` command and the capability
identifiers it renders. `uv run obs-html --help` is the command reference. Run the focused
contract check with:

```powershell
uv run pytest test/test_adapter_manifest.py
```

`uv run obs-html-inspect --help` is the reference of the PDF inspection tools, which read a
generated PDF without a viewer so print output can be verified automatically:

```powershell
uv run pytest test/test_pdf_inspect.py
```

The adapter's own features are documented as capability notes in
[spec/capabilities](../spec/capabilities), for example the trusted extension
[attachment replacement](../spec/capabilities/attachment-replacement.md).

The artifact runtime's DOM tests run in Node on the fake browser, happy-dom, which the complete
test run installs from `test/browser/package-lock.json`; then `uv run pytest -m dom`
runs that tier alone. The tier holds the runtime's DOM contracts and the logic tests behind the
`fake_page` fixture ([the browser door](../test/browser/browser-door.md)).

The artifact verification harness, `test/browser/artifact-harness.cjs`, opens a rendered artifact in the
fake browser and drives it step by step (data, chapter, table, page mode, print and presentation
geometry, and a recorded state's boxes); its header comment is its reference.

## Default style

Reader: whoever installs obs-html, builds without a declared style, or writes a style.

obs-html builds no style in. Its default style is the style component
[`obs-html-style-generic`](https://github.com/mb-89/obs-html-style-generic), an ordinary component
in a repository of its own, which `se.toml` requires (`[components.obs-html-style-generic]`), so
`obs-components install obs-html` installs it too, as obs's component command installs a
component's required components. A build with neither `--style` nor `obs.style` applies it from
obs's machine folder, as it applies any declared style component, and fails naming
`obs-components install obs-html-style-generic` where it is not installed
([spec/configuration.md](../spec/configuration.md), Default style). The tests fetch its release once
into a cache and install it from there into their machine folder through the core's install code
(`test/style_component.py`), so no test reaches the network.

## Input errors

Reader: whoever changes what obs-html refuses, or reads one of its error messages.

obs-html trusts a contract-valid Document: the core validates every input contract (Base
definitions, note profiles, quantities, count queries, cards) while it builds
the Document and validates the Document before it calls an adapter
(obs's `spec/design_input/input-model.md`, "Chapter content"), so the
adapter does not check them again. It refuses a Document of another schema version and what it
cannot render, such as a Base filter outside the subset it evaluates.

Every error it raises takes the core's message form, `<source>: <field path>: <what is wrong>.
<remedy>.`. The source is where to look:

- a note, by its vault-relative path, for what the note's author wrote: the `obsHtml` keys of the
  manifest (`profile.schema.json`, named by the Document's `manifest.path`) and of Base
  properties, a fence such as `property-editor.field` or `base.views[0].filters`, a figure's
  descriptor (`figure.data...`), a frontmatter field;
- `Document of <manifest path>`, with the node's path in the Document (for example
  `chapters[0].content[3].attrs.kind`), for what the current core never writes: the remedy is to
  rebuild the Document with `obs-document`;
- a file: the settings file of `--config` (`cfg.schema.json`), a style module's `assets.json`,
  a returned artifact's comment island (`script#obs-comments...`), a PDF or raster
  `obs-html-inspect` reads;
- a command, `obs-html` or `obs-html-inspect`, for its arguments, and `obs-html artifact` for what
  the finished artifact would expose of the build machine.

One formatter, `src/obs_html/errors.py`, writes them; it follows the core's rule without importing
the core, and `test/test_errors.py` fails on a raise that does not go through it. A test matches
an error by its source and field path, never by its wording.

## Images and attachments

Reader: whoever puts images in a Document for obs-html or changes how it renders them.

An image renders from the bytes of its Document asset
(obs's `spec/design_input/architecture.md`, "Asset bytes") as a `data:` URL, whatever
its origin, a vault file or a remote image the build fetched; the artifact never reads the vault
and never loads an image URL, so it shows every image without the network. An image whose asset
has no bytes, a remote image the build could not fetch, shows its alt text as a visible label in
its place (its URL as text where it has none); the core's build warning names the remedy. Any other
attachment renders as provenance text: its label and its vault-relative path. Whether a referenced
file exists and stays inside the vault is the core's input check, not the adapter's.

## Command fences

Reader: whoever renders a Document with command fences or reads captured command output in one.

obs-html never runs a command. The core runs command fences while it builds the Document
(`obs-document --execute-commands`), replaces the build machine's paths in their captured output
and puts it into the node; obs-html renders that output as preformatted text. The core's
capability note `spec/capabilities/command-fences.md` owns the rules.

Every build then checks the finished artifact, the HTML and the decoded artifact data, for the home
folder and the user name as a path component, and fails naming where it found one and the remedy,
before anything is written. A hit in captured output is an obs defect; a hit in authored content
is fixed in the source.

## Registers

Reader: whoever embeds a `.base` file in a note built with obs-html, or changes how obs-html shows one.

A register renders from its `registers` node alone (obs's
`spec/capabilities/registers.md`, "Document node"): each view shows
the rows the core selected for it, and obs-html evaluates no selection of its own. A view's
`obs.members` only labels those rows as `obsHtml.label`; the core sends them in member order,
which obs-html keeps ([generic-tables](../spec/generic-tables.md)). A `documentMetadata` view also shows
obs-html's generation rows (`timestamp`, `generator`, `target`) that its filter selects, since the
core has none. A query the reader edits in the table's Query view narrows the register's rows.
Members need the core's rows, so a `base` fence whose view declares them fails the build; the
remedy is to move the Base into a `.base` file and embed it.

## Browser tests

Reader: whoever writes a test that opens a page.

The browser is an outside thing with one door. One contract test,
`test/test_browser_contract.py`, starts the one real Chromium and holds the recorded answers to it;
every other page test runs on a fake browser that answers from those recordings. The design is
[test/browser/browser-door.md](../test/browser/browser-door.md).

- A browser start outside the contract test is refused (`test/conftest.py`, `refuse_browser_start`).
- `uv run pytest` starts no browser. It fails when a recording is stale, its `artifactDigest` not
  the one its state's artifact builds to, its steps changed, or its `chromium` taken with another Playwright than the
  local `uv.lock` resolves from `pyproject.toml`'s exact pin, naming each stale state with the
  remedy `uv run python test/browser/record.py`. The digest leaves out obs-html's version, so a
  version bump alone stales nothing.
- CI's job `hot` runs the contract test (`uv run pytest -m hot`) on a landing that changes
  `test/browser` or `pyproject.toml`, and nightly against main, and fails naming each answer
  Chromium gives that is not the committed one.

The recordings of all 241 states take 1 MB in a checkout and 0.15 MB in a clone
(`test/browser/book.py`); a test keeps them below 2 MB.

Dependency locks (`se.lock` and `uv.lock`) are ignored local caches, not source files. CI resolves
Python dependencies afresh, excluding third-party releases less than seven days old. Playwright
remains pinned exactly in `pyproject.toml`: moving it requires regenerating the hot recordings.
The suite's setup command honors `OBS_CORE_ROOT`, just as its tests do, so an isolated pinned core
checkout is used for both setup and validation.
