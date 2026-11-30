# obs-html: Upgrading

One section per breaking release, headed `## obs-html <major>.<minor>` below 1.0 and
`## obs-html <major>` from 1.0 on, each change with its steps and its check, in the shape of SE's
upgrade guides (SE's `docs/upgrading.md` "How the guide is kept"). A minor whose consumers must act
may add its own section. The landing that makes a breaking change adds it to the next breaking
release's section. `<obs>` is obs's placed clone, `<machine>` obs's machine folder, as SE's guide
defines them.

## obs-html 0.2

obs-html's sections stand here until it keeps its own guide. A machine holds one installed
obs-html, `uv run --project <obs> obs-components install obs-html`; move it after obs 10.2.

### The adapter is named `obs-html`

- **Change:** `adapter.json` names the adapter `obs-html` (0.1 called it `html`).
- **Steps:** as [obs 10](https://github.com/mb-89/SE/blob/main/docs/upgrading.md#obs-10).
- **Check:** `grep -c '"name": *"obs-html"' <machine>/components/obs-html/adapter.json` prints `1`.

## obs-html 0.3

### Comment cards in document order

- **Change:** the Comments bar sorts its cards by where each target sits in the Document, and each
  card shows its target's path; nothing else changes.
- **Steps:** update tests that read the cards' order or text.
- **Check:** the project's suite passes.

## obs-html 0.4

### The front matter chevron is gone

- **Change:** front matter shows as a metadata card in the Comments bar; the page drops
  `[data-frontmatter-toggle]`, `[data-frontmatter-panel]`, `[data-frontmatter-body]`,
  `[data-frontmatter-field]` and the classes `.frontmatter-toggle`, `.frontmatter-panel` and
  `.comment-target`.
- **Steps:** rewrite CSS snippets, styles and browser tests that target them.
- **Check:** `git grep -nE 'data-frontmatter-(toggle|panel|body|field)|\.frontmatter-(toggle|panel)|\.comment-target'`
  prints nothing.

## obs-html 0.5

### The default style is the component `obs-html-style-generic`

- **Change:** obs-html builds no style in; its default style is the required component
  `obs-html-style-generic`, and a build without `--style` or `obs.style` fails where it is not
  installed, naming `obs-components install obs-html-style-generic`.
- **Steps:** on obs 10.2 or later, `uv run --project <obs> obs-components install obs-html` on
  every machine and runner; code that checks the adapter is installed also checks its requirements
  (`obs.components.requirements`).
- **Check:** `test -f <machine>/components/obs-html-style-generic/style.css`.
