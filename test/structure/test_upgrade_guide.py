"""obs-html's upgrade guide holds every breaking release's section, in the shape of SE's guides."""

from pathlib import Path

GUIDE = Path(__file__).resolve().parents[2] / "docs" / "upgrading.md"

# The sections SE's docs/upgrading.md held on 30 Nov 2026, with their changes.
SECTIONS = {
    "## obs-html 0.2": ["### The adapter is named `obs-html`"],
    "## obs-html 0.3": ["### Comment cards in document order"],
    "## obs-html 0.4": ["### The front matter chevron is gone"],
    "## obs-html 0.5": ["### The default style is the component `obs-html-style-generic`"],
}


def test_guide_holds_every_section_in_order() -> None:
    lines = GUIDE.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "# obs-html: Upgrading"
    headings = [line for line in lines if line.startswith("## ")]
    assert headings == list(SECTIONS)
    for section, changes in SECTIONS.items():
        start = lines.index(section)
        later = [i for i, line in enumerate(lines) if line.startswith("## ") and i > start]
        body = lines[start : later[0] if later else len(lines)]
        assert [line for line in body if line.startswith("### ")] == changes
        for marker in ("- **Change:**", "- **Steps:**", "- **Check:**"):
            assert sum(line.startswith(marker) for line in body) == len(changes), (section, marker)
