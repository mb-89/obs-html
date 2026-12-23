"""The browser door's recordings of one artifact as one text, each answer written once
(test/browser/browser-door.md, Recording and replay).

Reader: whoever changes how the recordings lie in Git (test/browser/recordings/<artifact>.txt).

The states of one artifact answer nearly alike: what differs between two widths, frames or steps is
little, and written out in full it was 48 MB of the same lines. ``pack`` writes, for each element
key, each different answer with the steps it held at; ``unpack`` gives back every recording, equal to
the one packed. A book has three parts, each after its title in brackets:

    [states]  one JSON line per recording: its fields before the answers and its number of steps. The
              steps of all recordings are numbered through, in this order.
    [sets]    one line per set of step numbers, as ranges: 4-9,12
    [keys]    the keys as a tree, one part a line: its depth, then its text. Below a key stand its
              answers, a line per expectation: its name, then ``<set>:<answer>`` between tabs, the set
              as its line number in [sets]. ``?<name>`` gives the steps that asked the expectation of
              the key, where they are not those it answered at.

An answer is JSON, shorter in four cases: "@<n>" is the key of line <n> among the keys; ["#<n>", ...]
the values of an object whose fields are SHAPES[<n>]; ["#b", ...] a box whose one client rect is its
border box; and a sequence (``*-sequence``) of epochs and values is ["~", epoch, value, ...], or
["=", value] where it has one value at the step's start.
"""
from __future__ import annotations

import itertools
import json
import re
from collections import Counter, defaultdict

SHAPES = [
    ("clientWidth", "clientHeight", "scrollWidth", "scrollHeight", "offsetWidth", "offsetHeight", "offsetLeft",
     "offsetTop", "clientLeft", "clientTop", "scrollTop", "scrollLeft"),
    ("clientWidth", "clientHeight", "scrollWidth", "scrollHeight", "clientLeft", "clientTop", "scrollTop", "scrollLeft"),
    ("top", "scrollTop"),
    ("content", "border"),
]
SEQUENCE = "-sequence"
# A string of an answer at least this long is written once, among the keys.
LONG = 8
# A key's parts: the path below an element with an id, and the property a size or style read names.
PARTS = re.compile(r"(?= > )|(?=\|)")


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _ranges(numbers: list[int]) -> str:
    runs = []
    for _, run in itertools.groupby(enumerate(numbers), lambda pair: pair[1] - pair[0]):
        found = [number for _, number in run]
        runs.append(str(found[0]) if len(found) == 1 else f"{found[0]}-{found[-1]}")
    return ",".join(runs)


def _numbers(ranges: str) -> list[int]:
    found = []
    for run in ranges.split(","):
        first, _, last = run.partition("-")
        found += range(int(first), int(last or first) + 1)
    return found


def _strings(value):
    """The long strings of an answer, but for an object's field names."""
    if isinstance(value, str):
        if len(value) >= LONG:
            yield value
    elif isinstance(value, (list, dict)):
        for each in value.values() if isinstance(value, dict) else value:
            yield from _strings(each)


def _box(value) -> bool:
    """Whether the value is a box in whole 64ths of a pixel, as Chromium lays boxes out."""
    return isinstance(value, list) and len(value) == 4 and all(
        isinstance(number, (int, float)) and not isinstance(number, bool) and number * 64 == int(number * 64)
        for number in value)


def _short(value, line: dict[str, int], sequence: bool = False):
    if sequence and all(isinstance(pair, list) and len(pair) == 2 and isinstance(pair[0], str) for pair in value):
        if len(value) == 1 and value[0][0] == "":
            return ["=", _short(value[0][1], line)]
        return ["~", *(_short(each, line) for pair in value for each in pair)]
    if isinstance(value, str):
        return f"@{line[value]}" if len(value) >= LONG and value in line else value
    if isinstance(value, list):
        if len(value) == 1 and _box(value[0]):
            return ["#r", *(int(number * 64) for number in value[0])]
        return [_short(each, line) for each in value]
    if isinstance(value, dict):
        if value.keys() == {"border", "rects"} and value["rects"] == [value["border"]]:
            return ["#b", *value["border"]]
        if tuple(value) in SHAPES:
            return [f"#{SHAPES.index(tuple(value))}", *(_short(each, line) for each in value.values())]
        return {name: _short(each, line) for name, each in value.items()}
    return value


def _full(value, keys: list[str], sequence: bool = False):
    if sequence and value[:1] == ["="]:
        return [["", _full(value[1], keys)]]
    if sequence and value[:1] == ["~"]:
        return [[_full(epoch, keys), _full(each, keys)] for epoch, each in zip(value[1::2], value[2::2])]
    if isinstance(value, str):
        return keys[int(value[1:])] if value.startswith("@") else value
    if isinstance(value, list):
        if value and isinstance(value[0], str) and value[0].startswith("#"):
            if value[0] == "#r":
                return [[number // 64 if number % 64 == 0 else number / 64 for number in value[1:]]]
            if value[0] == "#b":
                return {"border": value[1:], "rects": [value[1:]]}
            return dict(zip(SHAPES[int(value[0][1:])], (_full(each, keys) for each in value[1:])))
        return [_full(each, keys) for each in value]
    if isinstance(value, dict):
        return {name: _full(each, keys) for name, each in value.items()}
    return value


def _facts(recordings: list[dict]):
    """Each (key, expectation, answer, step number) of the recordings: an expectation asked of keys
    answers each by key, any other answers under the key "", as do the names of what a step asked."""
    number = 0
    for recording in recordings:
        for index, answer in enumerate(recording["answers"]):
            assert answer["step"] == index, f"{recording['state']}: the answers are not one a step"
            for name, value in answer.items():
                if name == "asked":
                    yield "", "?", sorted(value), number
                    for kind, keys in value.items():
                        assert keys == sorted(set(keys)), f"{recording['state']}: {kind} lists its keys unsorted"
                        for key in keys:
                            yield key, f"?{kind}", None, number
                elif isinstance(value, dict) and value and "" not in value:
                    for key, each in value.items():
                        yield key, name, each, number
                elif name != "step":
                    yield "", name, value, number
            number += 1


def pack(recordings: list[dict]) -> str:
    facts = list(_facts(recordings))
    # The tree's lines: every key and long string, and each part above one.
    paths = {("",)}
    for key, _, value, _ in facts:
        for text in (key, *_strings(value)):
            parts = PARTS.split(text)
            paths |= {tuple(parts[:depth]) for depth in range(1, len(parts) + 1)}
    tree = sorted(paths)
    line = {"".join(path): number for number, path in enumerate(tree)}
    at = defaultdict(lambda: defaultdict(list))
    for key, name, value, number in facts:
        kept = "" if name.startswith("?") and name != "?" else _json(_short(value, line, name.endswith(SEQUENCE) and key != ""))
        at[key, name][kept].append(number)
    answered = {pair: sorted(itertools.chain(*held.values())) for pair, held in at.items()}
    entries = defaultdict(list)
    kinds = {kind for recording in recordings for answer in recording["answers"] for kind in answer.get("asked", {})}
    for key, name in list(at):
        if key and name in kinds and (key, f"?{name}") not in at:
            entries[key].append((f"?{name}", []))
    for (key, name), held in at.items():
        if name.startswith("?") and name != "?" and answered.get((key, name[1:])) == answered[key, name]:
            continue
        entries[key].append((name, sorted((_ranges(numbers), kept) for kept, numbers in held.items())))
    counts = Counter(ranges for each in entries.values() for _, held in each for ranges, _ in held)
    sets = {ranges: number for number, ranges in enumerate(sorted(counts, key=lambda each: (-counts[each], each)))}

    lines = ["[states]", *(_json({**recording, "answers": len(recording["answers"])}) for recording in recordings)]
    lines += ["[sets]", *sets, "[keys]"]
    for path in tree:
        lines.append(f"{len(path)} {_json(path[-1])[1:-1]}")
        lines += ["\t".join([name, *(f"{sets[ranges]}:{kept}" for ranges, kept in held)])
                  for name, held in sorted(entries["".join(path)])]
    return "\n".join(lines) + "\n"


def heads(lines) -> dict[str, dict]:
    """Each recording's fields before its answers, by state, from a book's lines: what staleness reads."""
    rows = itertools.takewhile(lambda each: each.rstrip("\n") != "[sets]", lines)
    return {fields["state"]: fields for fields in (json.loads(row) for row in rows if row.startswith("{"))}


def unpack(text: str) -> dict[str, dict]:
    """The book's recordings, by state."""
    lines = text.split("\n")
    recordings = heads(lines)
    answers = []
    for recording in recordings.values():
        recording["answers"] = [{"step": step} for step in range(recording["answers"])]
        answers += recording["answers"]
    first, second = lines.index("[sets]"), lines.index("[keys]")
    sets = [_numbers(line) for line in lines[first + 1:second]]

    keys, entries, path = [], [], []
    for line in lines[second + 1:-1]:
        if line[0].isdigit():
            depth, _, part = line.partition(" ")
            path[int(depth) - 1:] = [json.loads(f'"{part}"')]
            keys.append("".join(path))
        else:
            name, *held = line.split("\t")
            entries.append((keys[-1], name, [each.partition(":")[::2] for each in held]))
    asked = [defaultdict(list) for _ in answers]
    for key, name, held in entries:
        if name == "?":
            for number, kept in held:
                for step in sets[int(number)]:
                    answers[step]["asked"] = {kind: [] for kind in _full(json.loads(kept), keys)}
    listed = {(key, name[1:]) for key, name, _ in entries if name.startswith("?")}
    for key, name, held in entries:
        if name == "?":
            continue
        if name.startswith("?"):
            for number, _ in held:
                for step in sets[int(number)]:
                    asked[step][name[1:]].append(key)
            continue
        for number, kept in held:
            value = json.loads(kept)
            for step in sets[int(number)]:
                full = _full(value, keys, name.endswith(SEQUENCE) and key != "")
                if key == "":
                    answers[step][name] = full
                    continue
                answers[step].setdefault(name, {})[key] = full
                if (key, name) not in listed and name in answers[step].get("asked", {}):
                    asked[step][name].append(key)
    for answer, found in zip(answers, asked):
        for kind, names in found.items():
            answer["asked"][kind] = sorted(names)
    return recordings
