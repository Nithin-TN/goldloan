"""The workflow's own rules, and its publishing script run against a git repository on disk."""

import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

PATH = Path(".github/workflows/daily.yml")
TEXT = PATH.read_text()
FLOW: dict[Any, Any] = yaml.safe_load(TEXT)
CALCULATE, PUBLISH = FLOW["jobs"]["calculate"], FLOW["jobs"]["publish"]
FILES = ("forecasts.csv", "outcomes.csv", "status.json", "table.json")


def script(job: dict[str, Any], name: str) -> str:
    (found,) = [s["run"] for s in job["steps"] if s.get("name", "").startswith(name)]
    return found


# What it may do


def test_when_it_runs() -> None:
    on = FLOW[True]  # YAML reads the key "on" as true
    assert set(on) == {"schedule", "workflow_dispatch"} and len(on["schedule"]) == 3
    assert FLOW["concurrency"] == {"group": "daily-table", "cancel-in-progress": False}


def test_permissions_and_secrets() -> None:
    assert FLOW["permissions"] == {}
    assert CALCULATE["permissions"] == {"contents": "read"}
    assert PUBLISH["permissions"] == {"contents": "write"}
    assert set(FLOW["jobs"]) == {"calculate", "publish"}
    assert "secrets." not in TEXT


def test_every_action_is_pinned_and_the_writer_runs_no_project_code() -> None:
    uses = re.findall(r"uses: (\S+)", TEXT)
    assert len(uses) == 3
    assert all(re.fullmatch(r"actions/[a-z-]+@[0-9a-f]{40}", one) for one in uses)
    (only,) = [s["uses"] for s in PUBLISH["steps"] if "uses" in s]
    assert only.startswith("actions/download-artifact@")
    runs = " ".join(s.get("run", "") for s in PUBLISH["steps"])
    assert not re.search(r"\b(uv|pip|pipx|python3?|goldloan|curl|wget)\b", runs)
    assert "--force" not in runs and " -f " not in runs.replace("[ -f ", "")


def test_no_expression_is_pasted_into_a_script() -> None:
    for job in (CALCULATE, PUBLISH):
        assert not any("${{" in step.get("run", "") for step in job["steps"])


# The publishing script


class Remote:
    def __init__(self, root: Path) -> None:
        self.root, self.count = root, 0
        self.url = root / "remote.git"
        self.env = {
            **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
            "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
        }  # fmt: skip
        self.git("init", "--quiet", "--bare", "--initial-branch=main", str(self.url))

    def git(self, *args: str) -> str:
        done = subprocess.run(
            ["git", *args], check=True, capture_output=True, text=True, env=self.env, cwd=self.root
        )
        return done.stdout.strip()

    def tip(self) -> str:
        return self.git("ls-remote", str(self.url), "refs/heads/tables").split("\t")[0] or "none"

    def show(self, name: str) -> str:
        return self.git("--git-dir", str(self.url), "show", f"tables:{name}")

    def publish(self, files: dict[str, str], *, good: bool = True, base: str | None = None) -> str:
        """Run the workflow's script as it stands. The error text, or nothing if it worked."""
        self.count += 1
        work = self.root / f"job{self.count}"
        (work / "new").mkdir(parents=True)
        for name, text in files.items():
            (work / "new" / name).write_text(text)
        env = self.env | {
            "TOKEN": "not-a-token", "REMOTE": str(self.url), "GOOD": "yes" if good else "no",
            "BASE": base or self.tip(),
        }  # fmt: skip
        done = subprocess.run(
            ["bash", "-e", "-c", script(PUBLISH, "Check the files")],
            cwd=work, env=env, capture_output=True, text=True,
        )  # fmt: skip
        assert "not-a-token" not in done.stdout + done.stderr
        return done.stderr or "failed" if done.returncode else ""


def files(day: int = 1, **changes: str) -> dict[str, str]:
    made = {
        "table_json": f"table {day}\n",
        "status_json": f"status {day}\n",
        "forecasts_csv": "head\n" + "".join(f"forecast {n}\n" for n in range(1, day + 1)),
        "outcomes_csv": "head\n",
    } | changes
    return {name.replace("_", "."): text for name, text in made.items()}


@pytest.fixture
def remote(tmp_path: Path) -> Remote:
    return Remote(tmp_path)


def test_the_first_and_the_second_day(remote: Remote) -> None:
    assert remote.publish(files(1)) == ""
    assert remote.publish(files(2)) == ""
    assert remote.show("table.json") == "table 2" and "forecast 2" in remote.show("forecasts.csv")
    tree = remote.git("--git-dir", str(remote.url), "ls-tree", "-r", "--name-only", "tables")
    assert tuple(tree.splitlines()) == FILES
    assert remote.git("--git-dir", str(remote.url), "rev-list", "--count", "tables") == "2"
    assert (
        remote.git("--git-dir", str(remote.url), "branch", "--format=%(refname:short)") == "tables"
    )
    tip = remote.tip()
    assert remote.publish(files(2)) == "" and remote.tip() == tip  # nothing changed


def test_a_bad_run_changes_only_the_status(remote: Remote) -> None:
    assert remote.publish(files(1)) == ""
    assert remote.publish({"status.json": "failed\n"}, good=False) == ""
    assert remote.show("status.json") == "failed"
    assert remote.show("table.json") == "table 1" and "forecast 1" in remote.show("forecasts.csv")


def test_what_it_refuses(remote: Remote) -> None:
    assert remote.publish(files(2)) == ""
    tip = remote.tip()
    edited = "head\nforecast 9\nforecast 2\nforecast 3\n"
    cases: list[tuple[dict[str, str], bool, str | None, str]] = [
        (files(3, forecasts_csv=edited), True, None, "was changed"),
        (files(1), True, None, "got shorter"),
        (files(3, outcomes_csv="tail\nmore\n"), True, None, "outcomes.csv was changed"),
        (files(3) | {"extra.txt": "x"}, True, None, "unexpected files"),
        ({"table.json": "x", "status.json": "x"}, True, None, "unexpected files"),
        (files(3), False, None, "unexpected files"),
        ({"table.json": "x"}, False, None, "unexpected files"),
        (files(3), True, "0" * 40, "changed during the run"),
        (files(3), True, "none", "changed during the run"),
    ]  # fmt: skip
    for new, good, base, why in cases:
        assert why in remote.publish(new, good=good, base=base), why
        assert remote.tip() == tip


def test_a_push_that_loses_a_race_is_refused(remote: Remote) -> None:
    """Another writer gets in after the last look at the branch. The push is not forced."""
    assert remote.publish(files(1)) == ""
    hook = remote.url / "hooks" / "pre-receive"
    hook.write_text(
        "#!/bin/sh\nunset GIT_QUARANTINE_PATH\n"
        "new=$(git commit-tree -p tables -m other 'tables^{tree}')\n"
        "git update-ref refs/heads/tables $new\n"
    )
    hook.chmod(0o755)
    remote.env |= {
        "GIT_AUTHOR_NAME": "x", "GIT_AUTHOR_EMAIL": "x@x",
        "GIT_COMMITTER_NAME": "x", "GIT_COMMITTER_EMAIL": "x@x",
    }  # fmt: skip
    assert remote.publish(files(2)) != ""
    assert remote.show("table.json") == "table 1"


def test_reading_the_last_files(remote: Remote, tmp_path: Path) -> None:
    for count, expected in ((0, "none"), (1, "tip")):
        if count:
            assert remote.publish(files(1)) == ""
        work = tmp_path / f"read{count}"
        work.mkdir()
        output = work / "output"
        env = remote.env | {
            "TOKEN": "t", "REMOTE": str(remote.url), "GITHUB_OUTPUT": str(output)
        }  # fmt: skip
        read = script(CALCULATE, "Get the last")
        subprocess.run(["bash", "-e", "-c", read], cwd=work, env=env, check=True)
        assert output.read_text() == f"base={remote.tip() if expected == 'tip' else 'none'}\n"
        assert (work / "state" / "table.json").exists() is bool(count)
