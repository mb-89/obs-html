---
obs: {bless: pending}
---
# Where decisions are kept elsewhere

A decision is read again long after it was made.

## What others do

| Solution | What it does | What we can learn |
| --- | --- | --- |
| [Architecture decision records](https://adr.github.io/) | One short file per decision with its status. | One decision fits one page. |
| [Python Enhancement Proposals](https://peps.python.org/) | One document per proposal, accepted by a named team. | The answer stays with the proposal. |

## How a verdict travels

```mermaid
flowchart LR
  reader --> artifact --> record
```

```pugh
title: Where the verdict is kept
criteria:
  - {key: readable, label: Readable with its decision, weight: 2, better: higher, kind: judged}
candidates:
  - {key: page, label: The answered page, short: Page, what: The page keeps its answer., marks: {readable: 1}}
  - {key: chat, label: The chat, short: Chat, what: A chat message keeps it., marks: {readable: 0}}
datum: {prefer: [chat]}
```
