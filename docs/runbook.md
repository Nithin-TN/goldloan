# Runbook: what to do when a workflow is red

GitHub emails the person who last changed a workflow's schedule. Start in the **Actions** tab: open the
red run, then the red step. "A visitor" means someone looking at the published files today, and a user
of the website once there is one.

| Red workflow | What it means | What a visitor sees | Urgent? |
| --- | --- | --- | --- |
| [Daily table](#daily-table) | Today's table was not published | Yesterday's odds, with their date | Today: a missed day is never filled in |
| [Watch the daily table](#watch-the-daily-table) | No good table for over two days | Old odds; none after seven days | Yes |
| [Main is quiet](#main-is-quiet) | No commit on `main` for 45 days | Nothing yet | Within two weeks |
| [Weekly backup](#weekly-backup) | No good backup this week | Nothing | This week |
| [Dependency audit](#dependency-audit) | A dependency has a known vulnerability | Nothing | Read it today |
| [Check sources](#check-sources) | A quote is no longer on its page | A rule that may be out of date | This week |
| [CI](#ci) | A change broke a check | Nothing: it cannot be merged | No |

## Daily table

1. Open [`status.json`](https://github.com/Nithin-TN/goldloan/blob/tables/status.json). If
   `last_run.date` is today, `reason` says what went wrong. If it is older, read the run's log.
2. The job is planned for 16:57, 18:13 and 21:13 in India. GitHub can start it hours late: on 24 December
   2026 it was 5 and 6½ hours late. Unless this was the last of the three, wait for the next. If midnight
   in Warsaw is near, start one by hand.
3. By the reason:
   - **nbp.pl is down or refused:** run it again later: Actions, Daily table, Run workflow. If it
     answers 403 or 429, stop and do not try to get around it.
   - **A price cannot be used, or prices are too old:** nothing to repair. The checks did their job.
     Look again the next day.
   - **The table failed its check, or does not fit its contract:** a fault in our code. Find the last
     change to `main` and revert it with a pull request.
   - **The status did not fit its contract:** also our code. The short status was published instead.
   - **`NOT PUSHED`** in the log: the publishing step refused the files. Never push to `tables` by hand.
     "The branch changed during the run" goes away with a new run. "Was changed" or "got shorter" means
     the record is at risk: stop, and run `restore-check` on the last backup.
4. The job's day is the day in Warsaw, where nbp.pl publishes. It ends at 4:30 in the morning in India, or
   3:30 in summer. **A run by hand before then counts for the day before**, and can still add that day's
   forecast. After it, a missed day stays missed. `status.json` lists it. Never fill it in.

## Watch the daily table

- **"The last good table is from ..., N days ago":** the daily job failed for days, or never started.
  Open Actions, Daily table. If it says the workflow is disabled, click **Enable workflow**. If there are
  no runs, start one by hand. Otherwise follow the steps above.
- **"The tables branch is missing or empty":** do not run the daily job, because it would start a new
  record. [Restore from a backup](#restoring-from-a-backup) first.
- **"status.json" or "table.json" is missing or has a fault:** compare the last commits on `tables`. The
  next good run of the daily job replaces both files.

What this cannot catch: if GitHub stops every schedule, this one stops too. Session 17 adds a check from
outside GitHub. Until then, look at the date in `status.json` now and then.

## Main is quiet

GitHub turns off scheduled workflows in a public repository "when no repository activity has occurred in
60 days" ([docs](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows)).
**Not verified:** whether the daily commit to `tables` counts as activity. The docs do not say.

Merge a real, small change, such as Dependabot's pull request. If the schedules are already off, open each
workflow in the Actions tab and click **Enable workflow**.

## Weekly backup

- **The backup step is red:** `main`, `tables` or the tag `session-06-evidence` could not be read, or
  `tables` does not hold exactly the four files. See which in the log.
- **The restore step is red:** the first line that starts with `FAILED` names the check.
  - `contracts`: a published file does not fit. See `docs/contracts.md`.
  - `record`: an old line was changed or lost. Do not delete older backups. Compare with them.
  - `checksum`, `restore`, `branches and tag` or `files`: the backup itself is damaged. Run it again.

The backup is kept for 90 days as a file of the workflow run, so **it is still on GitHub**. If the account
or the repository is lost, so is the backup. Until session 12 adds an automatic copy elsewhere, keep one by
hand, once a month:

1. Actions, Weekly backup, the latest green run, **Artifacts**, `goldloan-backup`.
2. Unzip it and run `uv run goldloan restore-check goldloan-DATE.bundle`.
3. Keep both files somewhere that is not GitHub.

### Restoring from a backup

```bash
sha256sum --check goldloan-DATE.bundle.sha256
uv run goldloan restore-check goldloan-DATE.bundle   # every line must say ok
git clone --branch main goldloan-DATE.bundle restored
cd restored
git push ADDRESS origin/tables:refs/heads/tables     # only if the branch is gone
git push ADDRESS session-06-evidence                 # only if the tag is gone
git push ADDRESS main                                # only into a new, empty repository
```

ADDRESS is the repository on GitHub. Never add `--force`. Forecasts made after the backup are lost: they
stay missing.

## Dependency audit

1. Read the advisory in the log. Does it reach us? The daily job installs only the packages under
   `dependencies` in `pyproject.toml`.
2. If there is a fixed version, merge Dependabot's pull request, or run
   `uv lock --upgrade-package NAME`. CI compares known odds, so a change in the numbers shows.
3. If there is no fix and it does not reach us, add `--ignore-until-fixed ID` to `audit.yml` with the reason.
4. If the log shows a network error instead, run it again.

**Ignored now:** [GHSA-rr9w-vmjp-9cg9](https://github.com/python-pillow/Pillow/security/advisories/GHSA-rr9w-vmjp-9cg9),
a crash in Pillow 13.0.0 and older. We confirmed the crash on 23 December 2026. Only the chart script needs
Pillow, and it never calls that code. The fix is merged but not released. The database gives a last bad
version, not a fixed one, so the audit may stay green after the fix is out. Dependabot will still offer the
new version. Remove the line from `audit.yml` when Pillow is updated.

## Check sources

The log names each quote that is no longer in its paragraph.

1. Open the address in `facts/documents.yaml`. If the site was down, run it again.
2. If only the page moved or was laid out differently, correct the address or the paragraph.
3. If the rule changed, keep the old version and add a new one, as `CLAUDE.md` says under "Facts".

Never change a quote only to make the check pass.

## CI

Read the first red step. Run the same command on your machine; they are in `CONTRIBUTING.md`.

- **`goldloan questions check` failed:** a rule was renamed, ended or changed lender, and a question still
  points at it. Fix the label in `evaluation/`, then run `goldloan questions gaps` and `checklist`.
- **Coverage fell below the floor:** add tests for the lines listed. Do not lower the floor.
- **A schema file differs:** run `uv run python scripts/write_contracts.py`, and read `docs/contracts.md`
  on when the format number must go up.
- **`test_workflows.py`:** a workflow became unsafe for strangers' pull requests. Fix the workflow, not the
  test.
