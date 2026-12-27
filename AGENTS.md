# Agent guide

This repository is obs's HTML adapter, the component `obs-html`. obs's `AGENTS.md` applies here in full:
its public safety policy, authored-prose rule, invariants and commit identity. This file adds only
what is specific to the adapter. [Maintaining obs-html](docs/maintaining.md#core) owns how the adapter depends on a core
release and how its tests reach the core's checkout.

## Commands

Run from this folder:

```powershell
uv run obs-html --help
uv run pytest -n auto --dist loadgroup
```

The spec artifact's reading checks hold the rows of features.md that name them; the module
docstring is their reference: `uv run pytest test/test_parity_browser.py`.
[test/parity/features.md](test/parity/features.md) lists every feature of this adapter and how it
differs from the interim adapter it replaced; its gate, `test/parity/test_parity_table.py`, says
what each status needs.

After `cmp` finds two builds of the same source different, run this to name what changed in a
field report:

```powershell
uv run python test/compare_builds.py BEFORE.html AFTER.html
```

For a change that must leave obs's other pages as they were, run this and quote its output in the
field report; obs's spec fetches its two remote badge images on each side, so a fetch that fails on
one side only shows in that page's report:

```powershell
uv run python test/unchanged_output.py [--base REF] [--head REF] [--keep FOLDER]
```

## Browser tests

A browser test takes its page and its artifact from the shared fixtures, runs on the headless shell unless the named full-Chromium set holds it, adds no init script and reads timings only from the artifact's own performance marks; [test/structure/test_quality.py](test/structure/test_quality.py) refuses one that does not.

What a run of the tests can make again is no source and stays out of Git: recordings of the browser,
pictures, prints, films, traces, reports. A test that compares with a recording has the run make it, or
keeps a small text that a person reads. `.gitignore` names the folders, and
[test/structure/test_windows_parity.py](test/structure/test_windows_parity.py) refuses such a file. An
exception is an extraordinary artifact, with the owner's yes.

## Reader features

A new reader feature, part, table view option or figure kind follows
[Rendering and runtime](spec/architecture.md#rendering-and-runtime) and
[Interactive engineering figures](spec/artifact-ui.md#interactive-engineering-figures).

## Learnings

- A probe waits for the product's own readiness signal before painting and measuring. A fixed
  number of frames alone can sample deferred content before its anchor scroll finishes.
- Tests and test helpers create no symbolic links, hard links or junctions: Windows refuses
  symbolic links without a privilege, and the suite then cannot start. Right: a plain copy, or
  an adapter manifest that names the checkout, as [test/adapter_component.py](test/adapter_component.py)
  installs the adapter. Wrong: link the checkout into a machine folder.
- Removing a committed dependency lock must preserve a recorded browser's exact dependency pin.
  Right: pin Playwright in `pyproject.toml`, so every machine records in one Chromium. Wrong: let a
  fresh dependency resolution silently move the browser.
- Tests compare native diagnostic paths built with `Path`, not slash-joined strings, and fixtures
  must keep the LF bytes prescribed by `.gitattributes`. Right: use a distinct invalid theme
  name when testing capitals; wrong: create a name that aliases an existing theme on Windows.
- A new line-ending policy does not rewrite an existing checkout. Right: verify working bytes
  with `git ls-files --eol` and explicitly format tracked text to LF; wrong: assume adding
  `.gitattributes` or forcing an index checkout already converted every file.
- After LF formatting, refresh the index with `git add --renormalize .` and inspect the staged
  diff. Right: require a clean status before an exact-tree suite; wrong: assume an empty diff
  means the index's cached file state is already refreshed.
- Shared core test helpers are the objects conftest loads, not bare imports. Right: fake the
  shared spec builder's command door on that object; wrong: import another copy or leave that
  builder starting subprocesses.
- Function-scoped fakes do not cover session fixture builds. Right: install the command fake
  where the shared spec is built; wrong: infer there were no session starts from the guard's
  per-test count alone.
- Compressed bytes depend on the host: Windows CPython ships zlib-ng and ZIP entries record the
  creating system. Right: an identity hashes the decoded content, as the browser door's
  artifactDigest does; wrong: hash a gzip or ZIP payload and call the recording stale on another host.
- A script that writes into a checkout starts by changing into that checkout. Right: `cd` into the
  worktree first; wrong: trust the shell's default folder, which here is another worktree.
