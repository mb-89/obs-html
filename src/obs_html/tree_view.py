"""The build's check of a tree view: no cycle of parent links (generic-tables.md, Tree view).

Provisional, from SE's UI direction (decision O6, 13 Dec 2026). A table view that sets
``obsHtml.tree: {parent: <property>}`` shows each note under the notes its property links to; the
page places the rows (table.js, treeRows), and the build refuses a cycle, which no tree can show.

Pure: :func:`linked_slugs` reads the notes a field's display HTML links to, as base.js's
``referenceRecords`` reads them in the page, and :func:`parent_cycle` finds the first cycle of a
parent mapping; render.py turns it into the input error at the view's field.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from urllib.parse import unquote

INTERNAL_LINK = re.compile(r'<a\b[^>]*\bhref="#([^"]*)"')
"""An internal link of a field's display HTML (render.py, _field_html), its href after the ``#``."""


def linked_slugs(html: str) -> list[str]:
    """The note slugs ``html`` links to, each once, in their order, as base.js's ``referenceRecords``
    reads them: the href's note, before any ``?`` or ``/`` that names a place in it."""
    slugs: list[str] = []
    for href in INTERNAL_LINK.findall(html):
        slug = unquote(href).split("?", 1)[0].split("/", 1)[0]
        if slug and slug not in slugs:
            slugs.append(slug)
    return slugs


def parent_cycle(parents: Mapping[str, Sequence[str]]) -> list[str] | None:
    """The first cycle of ``parents`` (each note's parents, in their order) met walking the notes in
    their order and each note's parents in theirs, as its notes from where it closes back to that note
    (``[b, d, c, b]``: b's parent is d, d's c, c's b); None where there is none. A parent that is no key
    of ``parents`` ends its line."""
    done: set[str] = set()
    for start in parents:
        if start in done:
            continue
        # A walk without recursion, so a long chain (a trace of many steps) needs no deep stack: each
        # entry is a note on the path and the index of its next parent to follow.
        path: list[str] = [start]
        on_path = {start}
        nexts = [0]
        while path:
            note = path[-1]
            if nexts[-1] == len(parents[note]):
                done.add(note)
                on_path.discard(note)
                path.pop()
                nexts.pop()
                continue
            parent = parents[note][nexts[-1]]
            nexts[-1] += 1
            if parent in on_path:
                return [*path[path.index(parent):], parent]
            if parent in done or parent not in parents:
                continue
            path.append(parent)
            on_path.add(parent)
            nexts.append(0)
    return None
