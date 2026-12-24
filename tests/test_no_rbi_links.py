"""The RBI's terms ask for permission before linking to its pages, so its address stays in facts/.

See docs/decisions/07-no-rbi-links.md. GitHub can turn a bare address into a link by itself, so any
mention counts, with or without https.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
ADDRESS = re.compile(r"rbi\.org\.in", re.IGNORECASE)


def is_covered(name: str) -> bool:
    return name.lower().endswith(".md") or name.startswith(".github/") or name == "NOTICE"


def covered(root: Path) -> list[str]:
    """Every such file that is, or could be, committed."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root, check=True, capture_output=True, text=True,
    ).stdout.split("\0")  # fmt: skip
    return sorted({name for name in listed if is_covered(name) and (root / name).is_file()})


def addresses(root: Path) -> list[str]:
    return [
        f"{name}:{number}"
        for name in covered(root)
        for number, line in enumerate((root / name).read_text("utf-8").splitlines(), start=1)
        if ADDRESS.search(line)
    ]


def test_no_published_text_has_an_rbi_address() -> None:
    names = covered(ROOT)
    assert {"NOTICE", "README.md", "docs/build-plan.md", ".github/workflows/ci.yml"} <= set(names)
    found = addresses(ROOT)
    assert not found, f"RBI address in {', '.join(found)}. Give the document title and paragraph."


@pytest.mark.parametrize("name", ["docs/deep/Page.MD", ".github/ISSUE_TEMPLATE/any.yml", "NOTICE"])
@pytest.mark.parametrize("address", ["https://www.rbi.org.in/x", "RBIdocs.RBI.org.IN"])
def test_a_planted_address_is_found(tmp_path: Path, name: str, address: str) -> None:
    subprocess.run(["git", "init", "--quiet"], cwd=tmp_path, check=True)
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"One line\nSee {address}\n", encoding="utf-8")
    assert addresses(tmp_path) == [f"{name}:2"]
