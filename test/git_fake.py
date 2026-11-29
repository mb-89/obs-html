"""The git door's fake: answers obs-html's provenance queries from the ``.git`` folder in-process.

Reader: whoever adds a git query to obs_html/git_door.py's callers. test/conftest.py installs
``output`` as the door for the whole suite; test/test_git_door.py proves it answers each query as
the real git does. It knows the three queries render.py asks and answers any other with None.
"""

from __future__ import annotations

import zlib
from pathlib import Path


def _checkout(directory: Path) -> tuple[Path, Path] | None:
    """The checkout's top folder and its git folder (a worktree's ``.git`` file followed), else None."""
    try:
        start = Path(directory).resolve()
    except OSError:
        return None
    for folder in (start, *start.parents):
        marker = folder / ".git"
        if marker.is_dir():
            return folder, marker
        if marker.is_file():
            text = marker.read_text(encoding="utf-8").strip()
            if text.startswith("gitdir:"):
                return folder, (folder / text.removeprefix("gitdir:").strip()).resolve()
    return None


def _common(git: Path) -> Path:
    shared = git / "commondir"
    return (git / shared.read_text(encoding="utf-8").strip()).resolve() if shared.is_file() else git


def _refs(common: Path) -> dict[str, str]:
    """Every ref to its commit: packed refs first, loose refs over them, peeled tags to their commit."""
    refs: dict[str, str] = {}
    packed = common / "packed-refs"
    if packed.is_file():
        last = None
        for line in packed.read_text(encoding="utf-8").splitlines():
            if line.startswith("^") and last:
                refs[last] = line[1:].strip()
            elif line and not line.startswith("#"):
                commit, last = line.split(" ", 1)
                refs[last] = commit
    folder = common / "refs"
    if folder.is_dir():
        for path in folder.rglob("*"):
            if path.is_file():
                refs[path.relative_to(common).as_posix()] = _peeled(common, path.read_text(encoding="utf-8").strip())
    return refs


def _peeled(common: Path, name: str) -> str:
    """An annotated tag's loose object to the commit it names; any other object as it is."""
    loose = common / "objects" / name[:2] / name[2:]
    if not loose.is_file():
        return name
    data = zlib.decompress(loose.read_bytes())
    if not data.startswith(b"tag "):
        return name
    body = data.split(b"\0", 1)[1].decode("utf-8")
    return _peeled(common, body.splitlines()[0].removeprefix("object ").strip())


def _head(git: Path) -> str | None:
    head = (git / "HEAD").read_text(encoding="utf-8").strip()
    if not head.startswith("ref:"):
        return head or None
    return _refs(_common(git)).get(head.removeprefix("ref:").strip())


def output(directory: Path, *arguments: str) -> str | None:
    """What ``git -C directory *arguments`` prints for render.py's queries, None where git fails."""
    found = _checkout(directory)
    if found is None:
        return None
    top, git = found
    if arguments == ("rev-parse", "--show-toplevel"):
        return top.as_posix()
    commit = _head(git)
    if commit is None:
        return None
    if arguments == ("rev-parse", "HEAD"):
        return commit
    if arguments == ("describe", "--tags", "--always"):
        tags = sorted(ref.removeprefix("refs/tags/") for ref, target in _refs(_common(git)).items()
                      if ref.startswith("refs/tags/") and target == commit)
        return tags[0] if tags else commit[:7]
    return None
