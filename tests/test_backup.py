"""Backups of a made-up repository on disk. Hand cases d and e were worked out before the code."""

import subprocess
from pathlib import Path

import pytest
from published import DAY_1, DAY_2, OUTCOMES, made_forecasts, published

from goldloan import backup
from goldloan.cli import main

WHO = {
    "GIT_AUTHOR_NAME": "x", "GIT_AUTHOR_EMAIL": "x@example.org", "GIT_COMMITTER_NAME": "x",
    "GIT_COMMITTER_EMAIL": "x@example.org", "GIT_CONFIG_GLOBAL": "/dev/null",
}  # fmt: skip
ALL = ["checksum", "restore", "branches and tag", "contracts", "files", "record"]


class Source:
    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        for name, value in WHO.items():
            monkeypatch.setenv(name, value)
        self.root = root / "source"
        self.root.mkdir()
        self.git("init", "--quiet", "--initial-branch=main")
        (self.root / "code").write_text("code\n")
        self.git("add", "--all")
        self.git("commit", "--quiet", "-m", "code")
        self.git("tag", "session-06-evidence")
        self.git("switch", "--quiet", "--orphan", "tables")
        first = {**published(), "forecasts.csv": made_forecasts(DAY_1).encode()}
        self.commit({**first, "outcomes.csv": OUTCOMES.encode()})
        self.commit(published())

    def git(self, *args: str) -> str:
        done = subprocess.run(
            ["git", *args], cwd=self.root, check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    def commit(self, files: dict[str, bytes]) -> None:
        for name, content in files.items():
            (self.root / name).write_bytes(content)
        self.git("add", "--all")
        self.git("commit", "--quiet", "--allow-empty", "-m", "Daily table")


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Source:
    return Source(tmp_path, monkeypatch)


def save(source: Source, name: str = "one.bundle") -> Path:
    out = source.root.parent / name
    backup.make(out, remote=str(source.root))
    return out


def resign(bundle: Path) -> None:
    """Make the checksum match again, as someone who edits both files would."""
    sums = backup.sums_of(bundle)
    _, *rest = sums.read_text().splitlines()
    sha = subprocess.run(["sha256sum", bundle.name], cwd=bundle.parent, capture_output=True)
    sums.write_text(sha.stdout.decode() + "\n".join(rest) + "\n")


def failure(bundle: Path) -> tuple[str, str]:
    """The one check that failed. Those before it passed, and none came after."""
    checks = backup.restore_check(bundle)
    assert [c.name for c in checks] == ALL[: len(checks)]
    assert not any(c.problem for c in checks[:-1]) and checks[-1].problem, checks
    return checks[-1].name, checks[-1].problem


def test_a_backup_restores(source: Source, capsys: pytest.CaptureFixture[str]) -> None:
    out = source.root.parent / "deep" / "one.bundle"
    assert main(["backup", "--out", str(out), "--remote", str(source.root)]) == 0
    assert main(["restore-check", str(out)]) == 0
    said = capsys.readouterr().out
    assert [line.split(".")[0] for line in said.splitlines() if line.startswith("ok: ")] == [
        f"ok: {name}" for name in ALL
    ]
    assert main(["backup", "--out", str(out), "--remote", str(source.root)]) == 1
    assert "already exists" in capsys.readouterr().err


def test_the_usual_tools_can_read_it(source: Source, tmp_path: Path) -> None:
    out = save(source)
    subprocess.run(["sha256sum", "--check", out.name + ".sha256"], cwd=tmp_path, check=True)
    home = tmp_path / "home"
    subprocess.run(["git", "clone", "--quiet", "--branch=tables", str(out), str(home)], check=True)
    for name, content in published().items():
        assert (home / name).read_bytes() == content
    tag = subprocess.run(
        ["git", "rev-parse", "session-06-evidence"], cwd=home, check=True, capture_output=True
    )
    assert tag.stdout.decode().strip() == source.git("rev-parse", "main")


def test_hand_case_d_one_changed_byte(source: Source, capsys: pytest.CaptureFixture[str]) -> None:
    out = save(source)
    content = bytearray(out.read_bytes())
    content[len(content) // 2] ^= 1
    out.write_bytes(content)
    assert failure(out)[0] == "checksum"
    assert main(["restore-check", str(out)]) == 1
    said = capsys.readouterr().out
    assert "FAILED: checksum" in said and "DO NOT RELY" in said
    resign(out)  # even with a new checksum, git finds the damage
    assert failure(out)[0] == "restore"


def test_hand_case_e_the_last_forecast_is_missing(source: Source) -> None:
    """A whole and valid backup, of a record that lost its last row."""
    rows = published()["forecasts.csv"].splitlines(keepends=True)
    source.commit({"forecasts.csv": b"".join(rows[:-1])})
    name, problem = failure(save(source))
    assert name == "contracts" and str(DAY_2) in problem


def test_a_record_that_was_edited_or_cut_by_a_day(source: Source) -> None:
    """The files still fit their contracts, so only the history shows it."""
    before = published()["forecasts.csv"]
    source.commit({"forecasts.csv": before.replace(b"0.123456", b"0.654321", 1)})
    assert failure(save(source))[0] == "record"
    source.commit({"forecasts.csv": made_forecasts(DAY_1).encode()})
    assert failure(save(source, "two.bundle"))[0] == "record"


def test_a_backup_that_is_not_the_one_listed(source: Source) -> None:
    old = save(source)
    source.commit({"outcomes.csv": published()["outcomes.csv"] + b""})
    source.git("tag", "--force", "session-06-evidence")
    new = save(source, "two.bundle")
    old.write_bytes(new.read_bytes())
    resign(old)
    name, problem = failure(old)
    assert name == "branches and tag" and "tables" in problem and "evidence" in problem


def test_checksums_of_the_files_are_compared(source: Source) -> None:
    out = save(source)
    sums = backup.sums_of(out)
    text = sums.read_text()
    line = next(line for line in text.splitlines() if "forecasts.csv" in line)
    sums.write_text(text.replace(line, "# forecasts.csv " + "0" * 64))
    assert failure(out) == ("files", "Not as listed: forecasts.csv.")


def test_missing_and_broken_files(source: Source, tmp_path: Path) -> None:
    assert failure(tmp_path / "none.bundle")[0] == "checksum"
    out = save(source)
    backup.sums_of(out).write_text("hello\n")
    assert "expected form" in failure(out)[1]
    for content in (b"", b"\xff\xfe"):
        backup.sums_of(out).write_bytes(content)
        assert "cannot be read" in failure(out)[1]
    backup.sums_of(out).unlink()
    assert "missing" in failure(out)[1]


def test_a_backup_needs_all_three_and_only_the_four_files(
    source: Source, capsys: pytest.CaptureFixture[str]
) -> None:
    source.commit({"extra.txt": b"x"})
    with pytest.raises(backup.BackupError, match="exactly the four files"):
        save(source)
    source.git("tag", "--delete", "session-06-evidence")
    out = source.root.parent / "two.bundle"
    assert main(["backup", "--out", str(out), "--remote", str(source.root)]) == 1
    assert "NO BACKUP MADE" in capsys.readouterr().err and not out.exists()
