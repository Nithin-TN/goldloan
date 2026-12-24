"""Rules for every workflow, so that a stranger's pull request can never reach a write or a key.

GitHub itself gives a pull request from a fork a read-only token and no secrets, but only for the
`pull_request` trigger. So the other triggers that run on a stranger's action are not allowed.
"""

import re
from pathlib import Path
from typing import Any, cast

import pytest
import yaml

FOLDER = Path(__file__).parent.parent / ".github"
WORKFLOWS = sorted((FOLDER / "workflows").iterdir())
TEXTS = {path.name: path.read_text(encoding="utf-8") for path in WORKFLOWS}
ALLOWED = {"push", "pull_request", "schedule", "workflow_dispatch"}
READ_ONLY: tuple[dict[str, str], ...] = ({}, {"contents": "read"})
MAY_WRITE = {("daily.yml", "publish")}
PINNED = re.compile(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}")


def faults(name: str, text: str) -> list[str]:
    flow = cast(dict[Any, Any], yaml.safe_load(text))
    on = flow[True]  # YAML reads the key "on" as true
    triggers = {on} if isinstance(on, str) else set(cast(list[str], list(on)))
    found = [f"trigger {one}" for one in sorted(triggers - ALLOWED)]
    if flow.get("permissions") not in READ_ONLY:
        found.append("permissions of the workflow")
    jobs = cast(dict[str, dict[str, Any]], flow["jobs"])
    for job, content in jobs.items():
        rights = content.get("permissions", {})
        if rights not in READ_ONLY and (
            (name, job) not in MAY_WRITE or triggers & {"push", "pull_request"}
        ):
            found.append(f"permissions of {job}")
        steps = cast(list[dict[str, Any]], content.get("steps", []))
        for used in [content.get("uses"), *(step.get("uses") for step in steps)]:
            if used is not None and not PINNED.fullmatch(used):
                found.append(f"not pinned: {used}")
        for step in steps:
            if str(step.get("uses", "")).startswith("actions/checkout@") and (
                step.get("with", {}).get("persist-credentials") is not False
            ):
                found.append(f"{job} leaves its token in the checkout")
    # Parsed first, so a comment may use the word.
    if re.search(r"\bsecrets\b", yaml.safe_dump(flow)):
        found.append("secrets")
    return found


@pytest.mark.parametrize("name", TEXTS)
def test_the_workflow_is_safe(name: str) -> None:
    assert faults(name, TEXTS[name]) == []


CHECKOUT = "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"


@pytest.mark.parametrize(
    ("old", "new", "found"),
    [
        (CHECKOUT, "actions/checkout@v7", "not pinned: actions/checkout@v7"),
        (CHECKOUT, CHECKOUT[:-1], "not pinned"),
        ("  pull_request:", "  pull_request_target:", "trigger pull_request_target"),
        ("  pull_request:", "  workflow_run:", "trigger workflow_run"),
        ("contents: read", "contents: write", "permissions of the workflow"),
        ("permissions:\n  contents: read\n", "", "permissions of the workflow"),
        ("    timeout", "    permissions: write-all\n    timeout", "permissions of check"),
        ("uv run pytest --cov", "echo ${{ secrets.KEY }}", "secrets"),
        ("persist-credentials: false", "fetch-depth: 1", "leaves its token"),
    ],
)
def test_each_mistake_is_noticed(old: str, new: str, found: str) -> None:
    text = TEXTS["ci.yml"]
    assert old in text
    assert found in " ".join(faults("ci.yml", text.replace(old, new)))


def test_only_the_daily_job_may_write_and_never_for_a_push() -> None:
    text = TEXTS["daily.yml"]
    assert faults("other.yml", text) == ["permissions of publish"]
    assert faults("daily.yml", text.replace("  workflow_dispatch:", "  pull_request:")) == [
        "permissions of publish"
    ]


def test_ci_runs_every_test_and_measures_coverage() -> None:
    flow = yaml.safe_load(TEXTS["ci.yml"])
    assert list(flow["jobs"]) == ["check"]  # the ruleset on GitHub requires this name
    assert "uv run pytest --cov" in [step.get("run") for step in flow["jobs"]["check"]["steps"]]


def test_every_workflow_uses_the_same_uv() -> None:
    assert len(set(re.findall(r"uv==[\d.]+", " ".join(TEXTS.values())))) == 1


def test_the_watch_runs_after_the_retry() -> None:
    def minutes(name: str) -> list[int]:
        crons = re.findall(r'cron: "(\d+) (\d+) ', TEXTS[name])
        return [60 * int(hour) + int(minute) for minute, hour in crons]

    assert minutes("watch.yml")[0] - max(minutes("daily.yml")) >= 60


def test_dependabot_covers_both_kinds_weekly() -> None:
    config = yaml.safe_load((FOLDER / "dependabot.yml").read_text())
    kinds = {one["package-ecosystem"]: one for one in config["updates"]}
    assert set(kinds) == {"uv", "github-actions"}
    assert all(k["schedule"]["interval"] == "weekly" and k["groups"] for k in kinds.values())
