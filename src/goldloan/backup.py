"""One file that holds everything git needs to bring the accuracy record back, and its check.

The backup is a git bundle with `main`, `tables` and the evidence tag, with all their history. A
second file beside it lists checksums. That catches damage and lost data. It is not a signature:
someone who can rewrite both files can make them match.
"""

import hashlib
import re
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from goldloan import contracts, record
from goldloan.contracts import FILES, FORECASTS, OUTCOMES

TABLES = "refs/heads/tables"
REFS = ("refs/heads/main", TABLES, "refs/tags/session-06-evidence")


class BackupError(Exception):
    pass


@dataclass(frozen=True)
class Check:
    name: str
    problem: str  # empty if it passed


def sums_of(bundle: Path) -> Path:
    return bundle.with_name(bundle.name + ".sha256")


def make(out: Path, *, remote: str | None = None, repo: Path = Path()) -> list[str]:
    """Back up a remote as it is now, not as this copy last saw it. Returns the list of checksums.

    The remote is the one named origin, unless another is given.
    """
    for path in (out, sums_of(out)):
        if path.exists():
            raise BackupError(f"{path} already exists.")
    url = remote or _git(repo, "remote", "get-url", "origin").decode().strip()
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        copy = Path(temporary)
        _git(copy, "init", "--quiet", "--bare")
        _git(copy, "fetch", "--quiet", "--no-tags", url, *(f"{ref}:{ref}" for ref in REFS))
        _git(copy, "bundle", "create", "--quiet", str(out.resolve()), *REFS)
        found = _contents(copy)
    # sha256sum reads the first line and skips the others.
    lines = [f"{_sha(out.read_bytes())}  {out.name}", *(f"# {k} {v}" for k, v in found.items())]
    sums_of(out).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return lines


def restore_check(bundle: Path) -> list[Check]:
    """Restore into an empty folder and compare. Stops at the first check that fails."""
    done: list[Check] = []

    def passed(name: str, problem: str) -> bool:
        done.append(Check(name, problem))
        return not problem

    listed, problem = _read_sums(bundle)
    if not passed("checksum", problem):
        return done
    with tempfile.TemporaryDirectory() as temporary:
        copy = Path(temporary)
        try:
            _git(copy, "init", "--quiet", "--bare")
            _git(copy, "fetch", "--quiet", str(bundle.resolve()), "refs/*:refs/*")
            _git(copy, "fsck", "--full", "--strict", "--no-dangling")
            found = _contents(copy)
            files = {name: _git(copy, "show", f"{TABLES}:{name}") for name in FILES}
            changed = _changed_record(copy)
        except BackupError as error:
            passed("restore", str(error))
            return done
        passed("restore", "")
    refs = {name for name in found if name.startswith("refs/")}
    wrong = [name for name in REFS if found.get(name) != listed.get(name)]
    if refs != set(REFS):
        wrong.append("other branches or tags")
    if not passed("branches and tag", _named("Not as listed", wrong)):
        return done
    if not passed("contracts", " ".join(contracts.problems(files))):
        return done
    if not passed(
        "files", _named("Not as listed", [n for n in FILES if found[n] != listed.get(n)])
    ):
        return done
    passed("record", changed)
    return done


def _named(text: str, names: Sequence[str]) -> str:
    return f"{text}: {', '.join(names)}." if names else ""


def _read_sums(bundle: Path) -> tuple[dict[str, str], str]:
    """What the list says about the contents, and what is wrong with the bundle itself."""
    if not bundle.is_file():
        return {}, f"{bundle} does not exist."
    try:
        first, *rest = sums_of(bundle).read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return {}, f"{sums_of(bundle).name} is missing or cannot be read."
    sha = re.fullmatch(r"([0-9a-f]{64}) [ *].+", first)
    if sha is None:
        return {}, f"{sums_of(bundle).name} is not in the expected form."
    if sha[1] != _sha(bundle.read_bytes()):
        return {}, f"{bundle.name} is not the file that was backed up."
    pairs = [line.removeprefix("# ").rsplit(" ", 1) for line in rest]
    return {pair[0]: pair[1] for pair in pairs if len(pair) == 2}, ""


def _contents(copy: Path) -> dict[str, str]:
    """Every branch and tag with its commit, and a checksum of each file on `tables`."""
    refs = _git(copy, "for-each-ref", "--format=%(refname) %(objectname)").decode().split()
    names = _git(copy, "ls-tree", "-r", "--name-only", TABLES).decode().splitlines()
    if sorted(names) != sorted(FILES):
        raise BackupError("The tables branch does not hold exactly the four files.")
    return dict(zip(refs[::2], refs[1::2], strict=True)) | {
        name: _sha(_git(copy, "show", f"{TABLES}:{name}")) for name in FILES
    }


def _changed_record(copy: Path) -> str:
    """The record may only have grown, in every commit since the first."""
    commits = _git(copy, "rev-list", "--reverse", "--first-parent", TABLES).decode().split()
    for name in (FORECASTS, OUTCOMES):
        before = ""
        for commit in commits:
            if not _git(copy, "ls-tree", commit, name):
                now = ""  # a failed first run publishes only the status
            else:
                now = _git(copy, "show", f"{commit}:{name}").decode(errors="replace")
            if not record.only_grew(before, now):
                return f"{name} was changed, not only added to, in {commit[:7]}."
            before = now
    return ""


def _git(where: Path, *args: str) -> bytes:
    done = subprocess.run(["git", *args], cwd=where, capture_output=True, check=False)
    if done.returncode:
        # Only the first words: git's own message can hold an address with a token in it.
        raise BackupError(f"git {args[0]} failed.")
    return done.stdout


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
