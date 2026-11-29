# se:template se/python-module 1.0.0
"""Prove a release of obs-html before its tag (docs/maintaining.md "Release").

The release kind is the version step from the last tag to the version se.toml carries: major where
the major number rises, or the minor number below 1.0.0; minor or patch otherwise. Against the last
tag, a non-major release is refused when it removes a public name, changes a public signature or
newly requires a component, and every release is refused when it removes a name the last tag did
not mark deprecated. With --se, SE's suite then runs against the candidate in SE's checkout
(`scripts/se_modules.py candidate obs-html <candidate>`), and a failure refuses a non-major release.

The public surface is each top-level function and class, not named with a leading underscore, of
the modules directly in src/obs_html, read from their source without importing them. A name is
marked deprecated where its docstring starts with "Deprecated".

    uv run python scripts/release_check.py [--base TAG] [--se SE_CHECKOUT]
"""

from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

PACKAGE = "src/obs_html"
ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Name:
    """One public name: its signature as written and whether its docstring marks it deprecated."""

    signature: str
    deprecated: bool


@dataclass(frozen=True)
class Release:
    """What a release offers: its version, its public names and the components it requires."""

    version: tuple[int, int, int]
    names: Mapping[str, Name]
    components: frozenset[str]


def parse_version(text: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", text)
    if match is None:
        raise ValueError(f"not a version: {text!r}")
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def is_major(old: tuple[int, int, int], new: tuple[int, int, int]) -> bool:
    """A major step, where a minor step below 1.0.0 counts as one (semantic versioning's 0.y rule)."""
    if new[0] != old[0]:
        return new[0] > old[0]
    return new[0] == 0 and new[1] > old[1]


def _signature(node: ast.AST) -> str:
    if isinstance(node, ast.ClassDef):
        init = next((item for item in node.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                     and item.name == "__init__"), None)
        bases = ", ".join(ast.unparse(base) for base in node.bases)
        return f"class({bases})" + (f" __init__({ast.unparse(init.args)})" if init else "")
    assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return f"({ast.unparse(node.args)}){returns}"


def surface(sources: Mapping[str, str]) -> dict[str, Name]:
    """The public names of modules given as {module name: source}."""
    names: dict[str, Name] = {}
    for module, source in sources.items():
        if module.startswith("_"):
            continue
        for node in ast.parse(source).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not node.name.startswith("_"):
                docstring = ast.get_docstring(node) or ""
                names[f"{module}.{node.name}"] = Name(_signature(node), docstring.lstrip().startswith("Deprecated"))
    return names


def release(se_toml: str, sources: Mapping[str, str]) -> Release:
    config = tomllib.loads(se_toml)
    return Release(parse_version(config["project"]["version"]), surface(sources),
                   frozenset(config.get("components", {})))


def judge(old: Release, new: Release) -> list[str]:
    """Each reason the step from old to new is refused; none where it may be tagged."""
    major = is_major(old.version, new.version)
    refusals: list[str] = []
    for name, before in sorted(old.names.items()):
        after = new.names.get(name)
        if after is None:
            if not before.deprecated:
                refusals.append(f"{name} is removed, but the last release did not mark it deprecated")
            elif not major:
                refusals.append(f"{name} is removed in a release that is not major")
        elif after.signature != before.signature and not major:
            refusals.append(f"{name} changes its signature from {before.signature} to {after.signature} "
                            "in a release that is not major")
    for component in sorted(new.components - old.components):
        if not major:
            refusals.append(f"the component {component} is newly required in a release that is not major")
    return refusals


def judge_consumers(old: Release, new: Release, run: Callable[[], int]) -> list[str]:
    """Runs SE's suite against the candidate; its failure refuses a release that is not major."""
    if run() == 0:
        return []
    if is_major(old.version, new.version):
        print("SE's suite fails against the candidate; the release is major, so it is tagged and SE adapts")
        return []
    return ["SE's suite fails against the candidate in a release that is not major"]


# The door: git and the consumer's checkout. Everything above reads only what it is given.

def _git(*arguments: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *arguments], capture_output=True, text=True, check=True).stdout


def _at(ref: str) -> Release:
    files = _git("ls-tree", "--name-only", f"{ref}:{PACKAGE}").split()
    sources = {name[:-3]: _git("show", f"{ref}:{PACKAGE}/{name}") for name in files if name.endswith(".py")}
    return release(_git("show", f"{ref}:se.toml"), sources)


def _last_tag() -> str | None:
    tags = [tag for tag in _git("tag", "--list", "v*.*.*", "--merged", "HEAD").split()
            if re.fullmatch(r"v\d+\.\d+\.\d+", tag)]
    return max(tags, key=lambda tag: parse_version(tag[1:]), default=None)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", help="the last release's tag (default: the newest v<version> HEAD carries)")
    parser.add_argument("--se", type=Path, help="SE's checkout, to run its suite against the candidate")
    arguments = parser.parse_args(argv)
    new = _at("HEAD")
    candidate = "v{}.{}.{}".format(*new.version)
    if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "-q", "--verify", f"refs/tags/{candidate}"],
                      capture_output=True).returncode == 0:
        print(f"Nothing to prove: {candidate} is tagged already")
        return 0
    base = arguments.base or _last_tag()
    if base is None:
        print("Nothing to prove: no earlier release")
        return 0
    old = _at(base)
    refusals = judge(old, new)
    if not refusals and arguments.se is not None:
        head = _git("rev-parse", "HEAD").strip()
        refusals = judge_consumers(old, new, lambda: subprocess.run(
            ["uv", "run", "python", "scripts/se_modules.py", "candidate", "obs-html", head],
            cwd=arguments.se).returncode)
    for refusal in refusals:
        print(f"::error::Release {candidate} refused against {base}: {refusal}")
    if not refusals:
        print(f"Release {candidate} proved against {base}")
    return 1 if refusals else 0


if __name__ == "__main__":
    sys.exit(main())
