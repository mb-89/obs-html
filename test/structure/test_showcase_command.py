"""CI's showcase job runs the README's one command as the README writes it.

Reader: whoever changes the README's first command or the showcase job in .github/workflows/release-tests.yml.

The README opens with one command: a clone of obs-html, then the steps that install it and build its
own specification. The job clones this push's branch instead of the README's placeholder address, so
the check compares everything after the clone, and that both clone into the folder ``obs-html``.
"""
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[2]
CLONE = re.compile(r"git clone (?P<source>.+?) obs-html && (?P<rest>.+)")


def _readme_command() -> str:
    block = re.search(r"```sh\n(.+?)\n```", (ROOT / "README.md").read_text(encoding="utf-8"), re.S)
    assert block, "README.md opens with no ```sh block"
    return block.group(1).strip()


def _showcase_command() -> str:
    workflow = yaml.safe_load((ROOT / ".github" / "workflows" / "release-tests.yml").read_text(encoding="utf-8"))
    runs = [line.strip() for step in workflow["jobs"]["showcase"]["steps"]
            for line in step.get("run", "").splitlines() if line.strip().startswith("git clone ")]
    assert len(runs) == 1, f"the showcase job has {len(runs)} git clone lines, not one"
    return runs[0]


def test_the_showcase_job_runs_the_readme_command() -> None:
    readme, job = CLONE.fullmatch(_readme_command()), CLONE.fullmatch(_showcase_command())
    assert readme and job, "both commands start with `git clone <source> obs-html && `"
    assert job.group("rest") == readme.group("rest"), (
        "the showcase job in .github/workflows/release-tests.yml runs other steps than README.md's first command; "
        f"make them equal:\nREADME: {readme.group('rest')}\njob:    {job.group('rest')}")
