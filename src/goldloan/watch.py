"""Notice when nothing happens: no good table for days, or a main branch that has gone quiet.

It only reads. "Today" is passed in. It reads the last good table, not the last run, so a job
that fails every day and one that never starts are both noticed. If GitHub stops every schedule,
this stops too.
"""

from datetime import date
from pathlib import Path

from goldloan import contracts
from goldloan.contracts import FILES, STATUS, TABLE, Status

OLDEST = 2  # days; a last good table older than this is a fault
QUIET_AFTER = 45  # days without a commit on main; GitHub may stop schedules after 60


def tables(state: Path, today: date) -> list[str]:
    """What is wrong with the published files in this folder."""
    if not any((state / name).exists() for name in FILES):
        return ["The tables branch is missing or empty."]
    for name in (STATUS, TABLE):
        if not (state / name).is_file():
            return [f"{name} is missing."]
    files = {name: (state / name).read_bytes() for name in (STATUS, TABLE)}
    if wrong := contracts.problems({STATUS: files[STATUS]}):
        return wrong
    good = Status.model_validate_json(files[STATUS]).last_good
    if good is None:
        return ["There has never been a good table."]
    if wrong := contracts.problems(files):
        return wrong
    age = (today - good.forecast_date).days
    if age < 0:
        return [f"The last good table is from {good.forecast_date}, which is after today, {today}."]
    if age > OLDEST:
        return [f"The last good table is from {good.forecast_date}, {age} days ago."]
    return []


def main_branch(last_commit: date, today: date) -> list[str]:
    quiet = (today - last_commit).days
    if quiet < QUIET_AFTER:
        return []
    return [
        f"The last commit on main is {quiet} days old. GitHub can turn off scheduled workflows"
        " after 60 days without activity, and does not say whether the daily table counts."
        " Merge a small change, such as a dependency update."
    ]
