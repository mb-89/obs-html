"""The git door's fake: answers obs-html's provenance queries from the ``.git`` folder in-process.

Reader: whoever adds a git query to obs_html/git_door.py's callers or to the core's source archive
(obs.sources.run_git). test/conftest.py installs ``output`` as obs-html's door and ``run`` as the
core's for the whole suite; test/test_git_door.py proves it answers each query as the real git
does. It knows the three queries render.py asks and the two more the core's ``--embed-source``
asks (its lockfiles and its origin), and answers any other with None.
"""

from __future__ import annotations

import re
import subprocess
import zlib
from fnmatch import fnmatchcase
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


def _tracked(git: Path) -> list[str]:
    """The paths the index holds, in its order, from an index of version 2 or 3."""
    index = git / "index"
    if not index.is_file():
        return []
    data = index.read_bytes()
    version, count = int.from_bytes(data[4:8], "big"), int.from_bytes(data[8:12], "big")
    if data[:4] != b"DIRC" or version not in (2, 3):
        raise AssertionError(f"test/git_fake.py: {index} is a version {version} index; the fake reads versions 2 and 3")
    paths, at = [], 12
    for _ in range(count):
        # 62 bytes of stat data, object name and flags; an extended entry has 2 more.
        extended = version == 3 and int.from_bytes(data[at + 60:at + 62], "big") & 0x4000
        start = at + 62 + (2 if extended else 0)
        end = data.index(b"\0", start)
        paths.append(data[start:end].decode("utf-8"))
        at += (end - at + 8) // 8 * 8
    return list(dict.fromkeys(paths))


def _listed(top: Path, git: Path, directory: Path, specs: tuple[str, ...]) -> str | None:
    """``ls-files -z -- specs`` from ``directory``: the tracked paths below it that a spec matches, a
    wildcard across folders, as git's pathspecs match."""
    below = Path(directory).resolve().relative_to(top).as_posix()
    prefix = "" if below == "." else below + "/"
    found = [path[len(prefix):] for path in _tracked(git) if path.startswith(prefix)]
    found = [path for path in found
             if any(fnmatchcase(path, spec) or path == spec or path.startswith(spec.rstrip("/") + "/") for spec in specs)]
    return "".join(f"{path}\0" for path in found) or None


def _origin(git: Path) -> str | None:
    """The url of the remote origin in the repository's config."""
    config = _common(git) / "config"
    section = re.search(r'^\[remote "origin"\]\s*$(.*?)(?=^\[|\Z)', config.read_text(encoding="utf-8"), re.M | re.S)
    url = section and re.search(r"^\s*url\s*=\s*(.+?)\s*$", section[1], re.M)
    return url[1] if url else None


def output(directory: Path, *arguments: str) -> str | None:
    """What ``git -C directory *arguments`` prints for the known queries, None where git fails or prints nothing."""
    found = _checkout(directory)
    if found is None:
        return None
    top, git = found
    if arguments == ("rev-parse", "--show-toplevel"):
        return top.as_posix()
    if arguments[:3] == ("ls-files", "-z", "--"):
        return _listed(top, git, directory, arguments[3:])
    if arguments == ("remote", "get-url", "origin"):
        return _origin(git)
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


def run(directory: Path, *arguments: str) -> subprocess.CompletedProcess:
    """The core's source-archive door (obs.sources.run_git) answered by ``output``: a listing that
    matches nothing is empty, any other query without an answer fails as git does."""
    command = ["git", "-C", str(directory), *arguments]
    answer = output(directory, *arguments)
    if answer is None and not (arguments[:1] == ("ls-files",) and _checkout(directory)):
        return subprocess.CompletedProcess(command, 128, "", f"fatal: test/git_fake.py: no answer to {' '.join(arguments)}\n")
    return subprocess.CompletedProcess(command, 0, (answer or "") + ("" if arguments[:1] == ("ls-files",) else "\n"), "")
