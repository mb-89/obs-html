# obs-html

```sh
git clone https://github.com/<owner>/<repository> obs-html && cd obs-html && uv run obs-components install obs-html-style-generic && uv run obs-html --build-own-spec obs-html-specification.html
```

That line gets obs-html, installs it with its default style and builds its own specification into
`obs-html-specification.html`; it exits non-zero when anything is broken. The
[full documentation](spec/overview.md) is that specification; `<owner>/<repository>` is where you
got obs-html from.

## What it is

obs-html turns an obs Document, built from Obsidian-compatible Markdown notes, into one portable
HTML file or a PDF. The file opens in any browser without a server or the network, and its reader
gets chapters, interactive tables, figures, print and a review interface whose comments come back
with the file. It is for engineers and teams who write their specifications, reports and decisions
in Markdown and must hand them to readers who will not install anything. Two builds of one source
give the same bytes, so an artifact is evidence that can be compared and checked.

## Read on

- [The specification](spec/overview.md): the artifact, its tables, figures, print and PDF.
- [The command line](spec/cli.md) and [configuration](spec/configuration.md).
- [Maintaining obs-html](docs/maintaining.md): the core pin, release, tests and input errors.
- [The agent guide](AGENTS.md) and the [license](LICENSE) (MIT).
