# Session log

## Fix: daily runs that start late (2026-12-25)

**What happened.** On 24 December GitHub started both scheduled runs late, at 19:15 and 20:52 UTC, 6½ and 5 hours
after their time. It was the 25th in India and the 24th in Warsaw. The job used India's date, asked nbp.pl for a
range ending on the 25th, and got a 400. The same code with the same range worked at 02:03 UTC, when the 25th had
begun in Warsaw. No forecast was lost: nbp.pl had no gold price for the 24th.

**Done**

- The job's day is Warsaw's, from `price_store.publishing_day`, with summer time. The daily job, both watch
  commands, `goldloan prices fetch` and the commit message on `tables` use it. This replaces "today is the date in
  India" from session 7.
- A third scheduled try at 11:27 UTC. The rule that lets a later try run was already right, and now has a test.
- `tzdata` is a dependency on Windows only. Linux installs the same packages as before. Without zone data there is
  a message and nothing is done: no other date is used, and no status is written, because a status needs a date.
- The runbook says when a day counts as missed: from midnight in Warsaw, 4:30 in India or 3:30 in summer.

**Checked**

- Hand cases a to f, through the real command with a set clock and a made-up nbp.pl that refuses later days.
- Three deliberate mistakes, all caught: India's date, a fixed hour, and an early try that blocks the next.
- The odds for a made-up market are the same to the byte. The files on `tables` fit their contracts.

**Known limits**

- If all three tries start after midnight in Warsaw, the day is missed. The last has 7 hours 17 minutes to spare
  in winter and 6 hours 17 minutes in summer.
- On a weekday with no new price, all three tries fetch from nbp.pl, not two.
- After midnight in India a late run's table shows the day before by India's calendar.
- Not tried on a Windows computer: only which packages it would install.

## Session 9A: borrower questions, labels and gaps (2026-12-24)

**Done**

- `country` and `kind` on all 47 documents: 35 law, 7 guidance, 4 report, 1 lender-policy. A fact takes both
  from its document. A report or a lender's page cannot be `verified`, and the search says it is not a rule.
- One search index per country. In a shared index another country's words would change the order of ours, even
  with a filter. India's results are the same as before.
- `evaluation/questions-tuning.yaml`: 104 drafted questions. 62 answerable, 21 with a gap, 8 for the
  calculator or the odds, 5 to ask back first, 8 out of scope. 10 are web traps. `evaluation/gaps.yaml`: 24 gaps.
- `goldloan questions check` (in CI), and `gaps`, `baseline` and `checklist`, which make the pages in `docs/`.
- `docs/decisions/08-fair-questions.md`. In the plan: session 9 split, the fallback order in session 16, and a
  small comparison with other assistants at the end of session 10.

**The starting point: 0 of 62.** Today's search finds nothing for any of the 104 questions, because every word
must match. A test with a one-word question shows that the scoring does see a right answer.

**Decisions, approved by the user**

- Each part of a question says `now` or `at-loan`, and its facts are checked against that date only. A March
  2025 loan's limit has one part of each. The first plan would have let an ended rule pass as today's answer.
- One exception: `older-loans-transition` is allowed for a loan dated on or before that version's last day.
- An unknown lender needs a fact that holds for all seven types. An unknown loan date allows only `now`.
- Unverified facts count only on a part marked `not_settled`. One question has it, `ol-06`.
- The three customs reprints are `law`, and their facts stay `reported`.

**Found on the way**

- Most gaps are in documents we already cite, such as late fees (NBFC conduct directions, paragraph 30) and
  charges for paying early (33 and 34). Paragraphs for each lender are in `docs/knowledge-gaps.md`.
- Popular pages give 7, 14 or 30 days as RBI minimums. The RBI's text gives no number for either notice.

**Measured**

- 706 tests, from 635. None removed. Coverage with branches: 97.3 per cent.
- Still 57 rules and 347 citations. The four files of rules are the same to the byte, and
  `facts/documents.yaml` differs only by the two fields and a comment.
- 2,912 searches with the old and the new code gave the same results in the same order.
- The daily job on a made-up market for two days: all four files are the same to the byte. No new package.
- Six deliberate mistakes in copies, all caught. The third, filtering by country after the search, got past the
  first version of its test. The test now has rules whose order does change in a shared index.

**Corrected after the user read all 104 labels**

- `ol-02` and `ol-06` no longer accept the June 2025 circular's withdrawal: it was gone before those loans.
- `de-04` no longer accepts the rule on other compensation: the son asks about the daily fine.
- The same check on every part with several facts removed two more: `gold-purity-adjustment` from `bo-09`, and
  `ltv-maintained-through-tenor` from `mc-06`.
- Five unclear questions now have an `ask_back`, one short question to ask first. They are counted apart.

**Least sure**

- `label_checked` is `no` for all 104. The user's checklist starts with the 4 least certain.
- For older loans, today's conduct rules (notice, return of gold) are labelled as the answer. The RBI does not
  say how those rules treat loans made before them.
- The web pages were read on 24 December 2026 and can change.

**Next:** session 9B: facts for the gaps, then the locked questions, which stay outside this repository. It needs
the 40 real questions from people first.

## Session 8b: no links to the RBI's pages (2026-12-24)

**Why.** The terms on the RBI's website ask for permission before anyone links to its inner pages. Quoting
exactly, with the RBI named as the source, is allowed. The repository was already public by then.

**Done**

- No Markdown file, nothing in `.github` and not `NOTICE` has an RBI address. `test_no_rbi_links.py` keeps it so.
- The checklist names each document's entry in `facts/documents.yaml`, and keeps the opening words that the
  links jumped to. No tick changed.
- `docs/decisions/07-no-rbi-links.md` says what stays: `facts/`, the search command's output and old commits.
- The plan for sessions 12, 15 and 16: titles and paragraphs, no link without written permission.

**Worth knowing**

- The two Annex II PDFs have no entry in `facts/documents.yaml`, because no fact cites them. The checklist gives
  their file names and folder instead.
- Rule 30 in the checklist ended with the address of the RBI's complaint site. Only that address was replaced, by
  a note in square brackets. The fact is unchanged.
- The user downloaded a backup, and Claude checked it with `restore-check` in chat: all six checks passed,
  and the record matched.
- GitHub's page for a YAML file does not make its addresses clickable. The user tapped one in
  `facts/documents.yaml` on 24 December 2026.

**Next:** session 9, which needs 40 real questions from people.

## Session 8: foundation and open source, part A (2026-12-23)

**Done**

- `contracts.py`: strict models for the four published files. The daily job checks all four before
  publishing. `contracts/` has the JSON Schemas made from them, and `docs/contracts.md` the CSV columns.
- `backup.py` with `goldloan backup` and `restore-check`. `watch.py` with `goldloan watch tables` and
  `watch main`.
- Workflows: `backup.yml` (weekly, kept 90 days), `watch.yml` (daily, 22:17 in India), `quiet.yml` and
  `audit.yml` (weekly). Dependabot weekly. `test_workflows.py` holds the rules for all of them.
- `LICENSE`, `NOTICE`, `CONTRIBUTING.md`, `SECURITY.md`, issue forms, decision pages, a runbook, a new
  README and the new plan. The session 1 prompt moved to `docs/session-01-prompt.md`.

**Decisions, approved by the user**

- `jsonschema` is a test tool only. The daily job gained no package.
- A broken old status costs nothing but the broken part, which is left out and named in a warning.
  Before, it could stop the job. If the new status does not fit, a short one that always fits is
  published, with the reason.
- A forecast date needs every combination of rules, room and period. The list comes from the constants.
- The 45-day warning is red, weekly, and its own workflow. A daily red email gets ignored.
- The audit ignores one Pillow advisory, GHSA-rr9w-vmjp-9cg9. See the runbook.

**The slow search test.** The cause was proved before the fix: its first example built the database.

- That example took 92 ms idle and 257 to 348 ms on a busy machine. No other took over 23 ms. The limit
  is 200 ms.
- The database is now built before the clock starts. The limit is unchanged.
- 20 of 20 runs passed under coverage, with 8 busy programs on 4 processors. No other Hypothesis test
  builds something inside its first example.

**Measured**

- 628 tests, from 538. None removed. `test_search_accepts_any_text` changed as above.
- The quick run, `-m "not slow"`: 562 tests in 35 seconds.
- Coverage with branches: 96.5 per cent. The floor is 96. No file is left out.
- The daily job on a made-up market for two days, with the shipping settings, before and after: the
  limits, both CSV files and the status are the same to the byte. In `table.json` one note differs.
- The real files on `tables` (commit `11bddf2`) fit their contracts. This was checked before the daily
  job used them.
- A backup of the real repository restores. `forecasts.csv` starts `504688a4` and `outcomes.csv`
  `1c037007` before and after.
- Six deliberate mistakes in copies, and one coverage run with tests left out: all seven caught.

**What a stranger will see**

- No keys were found in any file, commit, pull request or log.
- No raw price was found. The search compared 60,129 spellings of real prices and rates with every file,
  all history, pull requests and logs. None stood beside its own date, and no gold price or estimate
  with decimals appears anywhere. Some odds and version numbers equal a rate by chance.
- The first search missed prices in CSV form. A planted price showed it. It was corrected, found all 11
  planted forms, and was run again.
- The user's Gmail address is in 7 early commits on `main` and 9 more in pull requests. Not removed.
- The bank's full name is in old commits. It is gone from today's files, and a test keeps it out.

**Not verified**

- The four new workflows have not run on GitHub: they can be started only once they are on `main`.
  Their scripts were run on disk.
- Whether GitHub counts the daily commit to `tables` as activity. Its docs do not say.
- Whether the audit notices a fix for Pillow: the advisory gives a last bad version, not a fixed one.
- The rulesets and settings of part B. The backup is still on GitHub until session 12.

**Next:** the user merges, then part B: settings, one run by hand of each new workflow, and a
restore-check of the downloaded backup. Then session 9, which needs 40 real questions from people.

## Session 7: the daily job (2026-12-23)

**Done**

- `table.py` makes, reads and checks the saved table. `record.py` keeps the accuracy record.
  `daily.py` runs the day, and `.github/workflows/daily.yml` runs that at 18:13 and 21:13 in India.
- `forecast.py`: the valuation inside `over_limit` moved to `gold_values`, so the table and
  `forecast()` share it. The settings and odds are unchanged, by the test from session 5.
- `price_store.fetch` gained `since`, for a short fetch. Its saving error no longer repeats DuckDB's
  message, which could have held a price.

**How to run it by hand, after merging**

1. On GitHub: Actions, "Daily table", "Run workflow", branch `main`.
2. A good run is green. The `tables` branch has a new commit with four files, and `status.json` says
   `published`.
3. A bad run is red, and GitHub emails you. Only `status.json` has changed, and `reason` in it says
   why. The table and the record are as they were. If the run is red and `status.json` did not
   change either, read the run's log: a step broke before or during the push.
4. On a weekend or holiday a green run updates the odds, but adds no forecast to the record.

**Decisions, approved by the user**

- The table holds limit prices by level of odds, not odds on a fixed grid of prices. On the first
  days a move of 0.25 per cent in the limit can change the odds from 3 to 64 per cent.
- 449 days of gold prices, in the same 15 requests to nbp.pl as 400 would take.
- Forecasts are recorded only on days with a new price. The first of a day stands. Missed days are
  listed and never filled in.
- An outcome waits until H.10 shows that no doubtful stretch can still reach the period, or 14 days.
  After 14 days it is filled in with a note. A doubtful price gives "left out".
- The `tables` branch keeps its history, to show that no forecast was edited.

**Measured**

- 1,000 random loans on 10 made-up markets: the table and `forecast()` agree within 0.5 points on
  every period.
- Size on 23 December 2026: 376 KB, 105 KB compressed. The average of 20 recent days was 94 KB, so
  about 34 MB a year, and up to about 10 MB more for the record. Prices that are not shared by many
  paths have 5 decimal places where that costs at most 0.1 points, and 6 elsewhere.
- One practice run with real prices, with a repository on disk in place of GitHub: price published
  on 23 December, all checks passed. For room of 5, 10, 15 and 20 per cent under the current rules,
  the 30-day odds were 48.2, 18.3, 4.6 and 0.7 per cent.
- With real prices, the short fetch (311 estimates) and the full history (3,526) gave exactly the
  same table and the same odds for the record.
- A search for 8,607 spellings of the prices used found one match, a coincidence: one of the table's
  fixed levels of odds equals a rupee rate rounded to two places.

**Deliberate mistakes, each caught.** They were made in copies, so nothing had to be undone here.

- (a) Publish after a failed check. (b) Hold a table back for a large fall. (c) Overwrite an old
  forecast. (d) Use the last close where the average is needed. (e) A second run replaces the first
  forecast. (f) Fill in an outcome for a period with a doubtful price.

**Assumptions**

- "Today" is the date in India.
- On a weekday with no new price we cannot tell a holiday from a late price, so neither is a failure.
  After 7 days without one the run fails.
- If H.10 is down, a wrong rupee rate would not be noticed. The table says so.
- Exactly at a price that many paths share, the table gives the odds just below the jump, up to 0.4
  points high.
- nbp.pl's exchange rates come out between 11:45 and 12:15 in Warsaw, by a search result of its page.
  We found no time for gold.

**Not verified**

- Whether nbp.pl accepts GitHub's servers, and whether the workflow runs there. Its scripts were
  tested on disk. Only the first run after merging can show the rest.
- `main` is not protected, and GitHub cannot limit a workflow's write permission to one branch. The
  writing job checks that it is on `tables`, but the permission itself reaches `main`.

**Next:** run the workflow by hand once, then session 8, the borrower page. It must approve the rules
for a table that is one to seven days old, in the plan.

## Session 6: the backtest (2026-12-23)

**Fixed before any price of 2023 to 2026 was fetched for this test**

The decision rule is at the top of `src/goldloan/backtest.py`. The user approved it, with these
rulings:

- Prices are fetched in two parts: to 31 December 2022 for the rehearsal, and the rest only after
  the rule is committed. `prices fetch --until` does this.
- If C does not pass its own test, it can never ship, not even when both baselines fail the safety
  check.
- The safety check uses the current method only.
- "Without duty changes" keeps the same odds. Only the outcome is worked out again, with the duty
  held at that of the last price known on the forecast date.
- All 120,000 paths are used, so `FINAL` is unchanged.

Definitions for the parts that decide nothing:

- Years go by forecast date. The 2026 fall means forecast dates from 1 January to 31 March 2026.
- Just before the fall: the forecast of 30 January 2026, which knows prices up to 29 January.
- Before NBP's change: the period ended by 5 November 2025. After it: forecast from 14 November
  2025. The rest is "across".
- "Method uncertain" dates: such a price is in the last 30 days or in the period.
- Separate falls: a group starts at the first "yes" date and takes in every later "yes" whose
  period overlaps that first one. The evidence is thin if the two largest hold over half.
- Calibration groups the odds to the nearest 10 per cent.
- The yardstick is the average rate for each loan over periods that ended by 31 December 2022.
- Slices such as single years get no intervals: a year holds only about four blocks.

**Deliberate mistakes, each caught and undone**

- (a) A forecast sees the next day's price: caught by hand case b.
- (b) Unfinished periods are counted: hand case c.
- (c) Single days are resampled, not blocks: three bootstrap and decision tests.
- (d) The outcome uses the previous close only: hand case d, and a case where the average falls
  below the limit but no close does.
- The first try at (a) failed only because of a missing import, which proves nothing. It was redone.

**The rehearsal, 2019 to 2022, run once.** These years were used for tuning, so its scores say
nothing about the models.

- No stored value was dated after 30 December 2022. The rehearsal refuses to run if one is.
- 919, 879 and 836 dates for 30, 60 and 90 days. 72, 92 and 114 more were left out, all because
  the rupee rate is doubtful in late 2021.
- Separate, plain code agreed on all 21,072 outcomes, with and without duty changes, and on model
  B's odds on 4 dates.
- Main scores, for the record only: A 0.0332, B 0.0344, C 0.0369.

**Changes after the rehearsal.** No bug was found, and no rule, loan, date or setting changed.

- A new test: the backtest gives the same odds as `forecast()` for the same loan.
- The chart's labels and axes, because the labels overlapped.

**The final run, once, on 2026-12-23**

- Rule and code: commit `e4cc452`, pushed before any price from 2023 on was fetched. Results:
  commit `5419b68`, pushed before any score was worked out. There was no crash and no restart.
- The merge squashed both commits. They are kept under the tag `session-06-evidence`, which points
  at `ce6a81a`, and in pull request #5.
- The two fetches join with no gap. The first price of 2023, published on 2 January, uses the rate
  of 30 December 2022. 3,526 prices in all, as in session 3, with none dated twice.
- 981, 961 and 940 forecast dates for 30, 60 and 90 days, none left out.
- Separate code agreed on all 23,056 outcomes, on the main scores and their intervals, and on B's
  odds on 4 dates.

| Model | Main score (95% interval) | Safety check |
| --- | --- | --- |
| **A** | 0.0641 (0.0254 to 0.1096) | passes |
| B | 0.0763 (0.0248 to 0.1407) | passes |
| C | 0.0707 (0.0297 to 0.1201) | passes |

- C's improvement: over A -0.0066 (-0.0166 to +0.0010), over B +0.0056 (-0.0080 to +0.0222). It
  does not qualify. **Model A ships**, set by `SHIPS` in `forecast.py`.
- Thin evidence: the 10 per cent loan went over on 47 dates, all in 2026, from about 3 falls.
- A is too cautious at 60 and 90 days: 11.2 and 16.1 points too high for the 5 per cent loan.
- The interval for A against B, in the report, was worked out after the scores were seen.
- After the scores: only `SHIPS`, its test, the report and other documents were added. No code that
  makes odds, outcomes or scores changed.

**For later sessions**

- 2023 to 2026 has now been used. Any new model needs new data to be tested fairly.
- Session 7 should publish model A's odds. `forecast()` still returns all three models.
- Session 8 has to decide how to show that the 60 and 90 day odds have run high.

**Next:** the user rechecks the scores from the results file and merges the pull request, then
session 7, the daily job.

## Session 5: the forecast (2026-12-23)

**Done**

- `forecast.py` (three models, one over-limit test), `tuning.py` (the 2022 cut-off and the choice
  of settings), `goldloan tune` and `goldloan forecast`. NumPy added.
- `loan.py` gained one field, `lowest_value`: the gold value below which the loan is over.
- The reference tables and hand cases a to e match. The over-limit test agrees with `loan.py` on
  1,000 random loans and price paths with missing days, under both rule sets.
- Six deliberate mistakes were each caught: (a) a price used before its `published_on`, (b) history
  periods that had not ended, (c) the previous close alone, (d) tuning on 2023, (e) centring model C
  on log moves, (f) counting the last price again on a day with no close.

**The selection rule, written before it was run on any real price**

- Data: prices published by 31 December 2022. `tuning.py` raises an error if given a later one.
- Dates scored: every publication day from 1 January 2016 whose next 30 calendar days end by the
  cut-off. A date is dropped if any move in its 30 days is missing.
- Score: QLIKE of the variance predicted for those 30 days, against the sum of squared moves.
- Model C: EWMA with a decay of 0.94, 0.97 or 0.99, whichever scores best.
- Model A: all past moves or the last 250, by the same QLIKE on the same dates.
- Brier score, logged for each decay but deciding nothing: falls of 5 and 10 per cent below the
  last close within 30 days, averaged, using model C's redraws (20,000 paths, seed 20221231, the
  same draws for every decay).
- An answer at the edge of a list, such as 0.94 or 0.99, is accepted.
- It is run once. Every score is logged. The lists are not widened afterwards.
- Changed before the run: the first version, in commit 85e9765, also let GARCH(1,1) replace EWMA
  if a block-bootstrap interval and the Brier score both favoured it. GARCH then failed its own
  check, below, so that part and its code are gone.

**GARCH check, run once on made-up data (seeds 1000 to 1039)**

| True alpha, beta | Moves | Middle error, alpha | Middle error, alpha + beta |
| --- | --- | --- | --- |
| 0.05, 0.93 | 750 | 0.0104 | 0.0089 |
| 0.05, 0.93 | 2,500 | 0.0067 | 0.0045 |
| 0.10, 0.85 | 750 | **0.0254** | 0.0174 |
| 0.10, 0.85 | 2,500 | 0.0102 | 0.0119 |

The limits, committed beforehand, were 0.025 for alpha and 0.03 for alpha + beta, in all four
cases. One is over, only just, so GARCH is dropped. The user agreed, and it was not retried.

**The selection run, once, on 2026-12-23**

1,691 forecast dates, 4 January 2016 to 30 November 2022. 54 more were left out because a move in
their 30 days is missing. Lower is better.

| Candidate | QLIKE | Brier |
| --- | --- | --- |
| C: EWMA 0.94 | 0.24330 | 0.05522 |
| **C: EWMA 0.97** | **0.21842** | 0.05311 |
| C: EWMA 0.99 | 0.21985 | 0.05004 |
| A: all past moves | 0.30085 | |
| **A: last 250 moves** | **0.24401** | |

EWMA 0.97 beat 0.99 only narrowly, and 0.99 had the better Brier score, which decides nothing.

**Final settings, committed before any forecast on real prices. Session 6 may not change them.**

- All: 30, 60 and 90 days, seed 5, 120,000 paths, checked against 30-day averages as in `loan.py`.
- A: normal moves, volatility of the last 250 moves, at least 250 moves of history.
- B: every past run of weekdays that had ended, at least 10 that do not overlap.
- C: EWMA with a decay of 0.97, started on 60 moves, at least 750 moves of history. Each past move
  is divided by the volatility expected before it, so its own size does not shrink it.
- A and C: a weekday has a close with a chance of 2,522 / 2,607, the share up to 2022.

**Days with no close**

- 96.7 per cent of weekdays to 2022 have a close. A new close every weekday added 0.7 points to
  the odds of a 5 per cent fall in 30 days, over the user's limit of 0.5, so days with no close
  were added. Scaling volatility down instead would have shrunk the crashes that C redraws.
- Model A for that fall, at the volatility of 2013 to 2022: 22.4 per cent before, 21.7 in the first
  test of the fix, 21.75 now. At 24.8 per cent a year: 41.9 before, 41.1 in that test, 41.05 now.
- Hand case e, 20 closes at 100, then 88, then a weekday with no close. On the next day the average
  is (20 x 100 + 88) / 21 = 99.43, or (19 x 100 + 88) / 20 = 99.40 once the oldest close has left.
  The previous close is 88. With a limit at 90: over under the current rules, not under the older.

**Known weaknesses of model C, for session 6 to look at, not to fix**

- On 23 December 2026 it can draw a one-day fall of 19.6 per cent: the move to 15 April 2013, from
  a calmer time, at today's volatility. The largest real one-day fall is 9.0 per cent, 30 January
  2026. So C can draw falls bigger than any in the history. They are not capped.
- Volatility stays constant along each path and days are redrawn one at a time. Both lose runs of
  bad days, which could make its 60 and 90 day odds too low.

**What we have seen of 2023 to 2026 before the backtest.** So the test is not fully blind.

- From session 3's log: the size of daily moves before and after November 2025 (spread 0.98 and
  1.76 per cent), the dates and sizes of the moves over 5 per cent in 2026, and the duty changes.
- From the plan: gold's fall from the January 2026 peak, and an option volatility of 24.8 per cent
  on 2 December 2026.
- From session 5: the live forecast of 23 December 2026, made once, after the settings were
  committed in 610d34b. It uses recent prices, so it shows that volatility is now high.
- No model has been scored on 2023 to 2026.

| Live odds, 23 December 2026 | 30 days | 60 days | 90 days |
| --- | --- | --- | --- |
| Loan 1, room for a 5% fall: A | 48.2 | 62.1 | 69.0 |
| B | 15.0 | 27.5 | 34.9 |
| C | 41.4 | 56.4 | 64.1 |
| Loan 2, current rules, room for 20%: A | 0.7 | 5.6 | 12.1 |
| B | 0.0 | 0.1 | 0.7 |
| C | 0.7 | 3.6 | 8.3 |
| Loan 2, older rules, room for 11.16% in the average: A | 2.7 | 19.2 | 30.3 |
| B | 0.1 | 1.9 | 4.7 |
| C | 1.9 | 15.3 | 25.5 |
| Loan 3, bullet, 45 days left, room for 10%: A | 18.3 | 28.2 | 28.2 |
| B | 2.6 | 4.1 | 4.1 |
| C | 13.0 | 21.7 | 21.7 |

B is far lower because most of its 3,367 past periods were calmer. Only 55 of them do not overlap,
and 96 were left out because a move in them is missing.

**Assumptions**

- Every calendar day is checked, weekends included, as `loan.py` would value it.
- "Method uncertain" days, disputed days and possible repeats are kept. After a repeat, the next
  move catches up, so dropping either would distort the total. A move over a gap counts as one.
- B replays runs from any weekday, on today's real last 30 days, and keeps gold's past trend.
- All of B's periods use the same runs, so a longer one can never look safer. This leaves out
  starts from about the last 90 days.
- If prices are a few days old, the missing days are simulated too. No odds after 7 days, because
  nbp.pl's longest usual break is 6. No odds with fewer than 15 closes in the last 30 days.
- The minimum histories (250 moves, 10 separate periods, 750 moves) are our judgement.
- The amount owed stays the same unless the caller gives it by date. A bullet loan needs its
  maturity date; without one, it is assumed to run past the period.
- For bullet loans the older rules use the amount outstanding, as `loan.py` does.
- An income-generating loan with no limit given gets no odds under the current rules. The older
  rules still give odds, because `loan.py` applies a limit there.
- A single typed rate gets a message, not odds. This is an open item for session 8 in the plan.

**For session 6**

- Under the current rules, `loan.py` refuses valuation dates before 1 April 2026. To test that rule
  on earlier dates, call `over_limit` with a price limit directly.
- The plan's rules on doubtful days still apply: a forecast whose last 30 days hold one gives odds
  with a warning, so the backtest has to leave those dates out itself.

**Next:** the user checks and merges the pull request, then session 6, the backtest.

## Session 3: prices (in progress, 2026-12-23)

- The weekly source check ran on GitHub (run 51321532005): 474 quotes, 0 problems, and 3
  citations listed as not checked. So RBI's site does not refuse GitHub's servers.
- The user read NBFC Annex II by hand: 75 per cent and the 30-day average both match. The
  commercial bank Annex II had nothing usable, so it stays unticked. No fact cites it.
- The checklist now has items 41 and 42, for the two newer versions of `older-ltv-limit`.

**Built, and tested with made-up responses**

- `prices.py`, `duty.py`, `price_store.py` and `goldloan prices fetch|check|latest`.
- 12 dated duty rates from January 2012 to today, in `facts/gold-duty.yaml`.
- `closing_prices()` gives `loan.py` its prices by `price_date`, in 24 and 22 carat, using only
  those published by the valuation date. Its notes must be shown beside the result. `loan.py` is
  unchanged.
- Four deliberate mistakes were each caught: the next rupee rate, duty a day late, the rupee rate
  of `published_on`, and a loan seeing unpublished prices. The first was missed at first, because
  a made-up rate was the same on two days. The test now has a different rate every day.

**Terms of nbp.pl.** The user read the terms of use of the website, in Polish, on
2026-12-23. Its site refused our automated reader, so this is the user's reading, not ours:

- Section 2 permits reuse, with conditions. The user found no personal or non-commercial limit.
- It applies "unless other conditions are set for a given item".
- Name the source as nbp.pl, say when the data was produced and obtained, and say it was
  processed. Every estimate now shows this line.
- The full name and logo are trademarks that need consent, so users see only "nbp.pl".
- Do not imply that nbp.pl endorses the project. It does not.
- Section 5: heavy automatic downloading can be treated as an attack. We send one request at a
  time, at least 2 seconds apart, and stop at a refusal or a 429.

**Disputed exchange rates (rule changed by the user)**

- When NBP's and H.10's rates differ by over 1 per cent, the estimate is flagged and kept. The
  first rule dropped it, which removed four real days of August 2013, including the peak. The two
  rates are set hours apart, and H.10 comes out up to a week later.
- Over 5 per cent is treated as a data error and not used.
- Going back to the first rule was tried as a deliberate mistake, and the tests caught it.

**How the price is made**

- 24 carat, rupees per gram = zloty per gram / zloty per rupee x (1 + duty / 100).
- Duty total = basic + cess + basic x surcharge / 100. 22 carat is 22/24 of 24 carat.
- `rate_date` is the NBP working day before publication. `price_date` is the last weekday before
  it under the old method, and the same as `rate_date` since the change.

**NBP's method: our inference, not NBP's statement**

- We compared a sample of about 950 days. Until the price published on 5 November 2025, NBP's
  price matched London's afternoon price of the day before, within about 0.01 per cent on the 9
  days compared.
- The first that did not match was published on 14 November 2025. After it, 5 days compared were
  within about 1 per cent of London's morning price. We found no notice from NBP.
- So prices published from 6 to 13 November 2025 are labelled "method uncertain" and kept.
- In the same sample, NBP's dollar-rupee rate was at most 0.73 per cent from H.10's.

**Duty findings**

- 30 June 2022: the notification is headed "Notification No. 33/2022-Customs dated 30th June
  2022" and names no later start. Section 25(4) of the
  [Customs Act](https://indiankanoon.org/doc/1059693/) says that, "unless otherwise provided", a
  notification comes into force "on the date of its issue by the Central Government for
  publication in the Official Gazette". So 30 June stands. Some reports say 1 July.
- February 2026: no change for gold bars, so no row.
  [2/2026](https://www.indiabudget.gov.in/doc/cen/cus0226.pdf) and
  [3/2026](https://www.indiabudget.gov.in/doc/cen/cus0326.pdf) only added an end date to other
  gold entries. In May, 15/2026 changed "5%" to "10%", so 5 per cent had stood until then. The
  [IIFL article](https://www.iifl.com/blogs/gold-loan/how-union-budget-customs-duty-announcements-move-gold-prices-in-india)
  that says otherwise has no support here.
- Education cesses before 2 February 2018: not proven for gold. They are left out, and those
  estimates say they may be up to about 0.3 per cent low. The step on 2 February 2018 is
  possibly not real.
- The PDFs were read by extracting their text, on 2026-12-23.

**Originals for the user to open.** The customs sites would not open securely here. Until these
are read, the facts stay `reported`. Look for the rate and the start date.

- [ ] [33/2022-Customs](https://taxinformation.cbic.gov.in/view-pdf/1009394/ENG/Notifications):
  basic duty 12.5 per cent
- [ ] 34/2022-Customs, on [the CBIC site](https://taxinformation.cbic.gov.in): no surcharge from
  30 June 2022. We read [this reprint](https://howtoexportimport.com/Notification-No-34-2022-Customs-date-on-30th-June--21907.aspx)
- [ ] 15/2026-Customs, on the same site: basic duty 10 per cent. We read
  [this reprint](https://taxguru.in/custom-duty/customs-duty-gold-silver-increased-10-percent.html)
- [ ] 16/2026-Customs, on the same site: cess 5 per cent, still no surcharge. We read
  [this reprint](https://taxguru.in/custom-duty/government-revises-sws-aidc-rates-gold-silver.html)
- [x] The terms on [nbp.pl](https://nbp.pl/regulaminy/), read by the user on 2026-12-23

**Limits**

- GST and local premiums and discounts are left out.
- Duty is charged on a value the government resets about twice a month, not on the day's price.
- Indian prices can react to an announcement: in July 2024, a day before the duty changed.
- Since the change of method, prices may differ from London's afternoon price by 1 to 2 per cent
  on volatile days.
- A price that repeats because London was closed is flagged as a possible repeat. The test is
  that the price in dollars did not move, so it cannot be used after the change of method with
  the same confidence. A calm day could also be flagged.
- StudyCafe and TaxGuru may refuse GitHub's weekly check.

**Full fetch, run once on 2026-12-23**

- 3,526 gold prices, published 2 January 2013 to 23 December 2026, and 3,526 estimates. No value
  was unused, and there was no unit mistake, shared price date or 3-day repeat.
- 4 gaps, all at Christmas (2014, 2017, 2023, 2025), when nbp.pl was closed. One missing gold
  price, 12 November 2018: a one-off Polish holiday on which it still published rates.
- 8 moves over 5 per cent: price dates 15 April and 27 August 2013, 24 March and 11 August 2020,
  30 January, 2 February, 19 March and 23 March 2026. All but August 2013 came mostly from gold.
- 111 possible repeats, 110 of them before the change of method. 60 fall on UK holidays. The rest
  are about what chance gives with rounded prices.
- All duty changes land on the right day.

**nbp.pl's rupee rate was wrong in November and December 2021**

- 41 days are over 1 per cent apart. 12 are short bursts on fast days. The other 29 lie between 4
  November and 17 December 2021, always in the same direction, and reach 4.14 per cent on 24
  November. The user checked the raw rates separately and agrees.
- Hours between two rates cannot explain six weeks. Against the closing rates in the Indian press
  for 3, 17 and 24 November
  ([one](https://www.business-standard.com/article/finance/rupee-advances-9-paise-to-74-28-against-us-dollar-as-crude-cools-off-121111700901_1.html),
  read in search results), nbp.pl was 0.8, 3.6 and 4.4 per cent off, and H.10 at most 0.2.
- Decision by the user: keep the prices, do not switch to H.10, and label them "rupee rate
  doubtful". The rule is a gap over 1 per cent, in one direction, for 5 or more checked days
  running. The stretch then reaches outward while the gap stays over 0.5 per cent.
- That labels 33 estimates and nothing else in the history: rate dates 2 November to 17 December
  2021, published 3 November to 20 December.
- Daily moves that start or end on them are left out, 34 in all. So the return to normal on 20
  December does not read as a price fall.
- Deliberate mistake, caught and restored: letting the move out of the stretch into the figures.
- The label uses H.10, which comes out up to a week later, so it is a check on old data. A live
  price could have the same fault for days before we notice.
- **The backtest rules for session 6 are in the plan**, written before any forecast exists.

| Daily moves | Count | Average size | Spread | Largest |
| --- | --- | --- | --- | --- |
| Before the change of method | 3,206 | 0.69% | 0.98% | -8.91% |
| Method uncertain | 4 | 1.00% | 0.66% | +1.78% |
| After the change | 279 | 1.23% | 1.76% | -9.05% |

2026 was a wild year for gold, so this does not show that the new method is noisier.

**Moves over 5 per cent, checked against the news**

- 15 April 2013: gold fell about 9 per cent, its biggest fall in 30 years
  ([CS Monitor](https://csmonitor.com/Business/Latest-News-Wires/2013/0415/Gold-price-biggest-tumble-in-30-years)).
- 27 August 2013: gold hit a record in rupees as the rupee fell
  ([domain-b](https://www.domain-b.com/investments/commodities/20130827_nosedives.html)).
- 24 March 2020: up near 4 per cent the day before, then 2 per cent more
  ([Business Day](https://www.businessday.co.za/bd/markets/2020-03-24-gold-jumps-as-fed-stimulus-pledge-halts-rush-for-cash/)).
  Our one move covers both.
- 11 August 2020: "a 6 percent plunge on Tuesday"
  ([Al Jazeera](https://www.aljazeera.com/economy/2020/8/12/after-record-rally-gold-prices-tumble-as-dollar-strengthens)).
- 30 January and 19 to 23 March 2026: falls of this kind are reported, but only search results
  were read, not the pages.
- 2 February 2026: confirmed by the user. London's afternoon price fell from 4,981.85 to 4,714.75
  dollars between 30 January and 2 February
  ([source](https://goldsilver.com/price-charts/historical-london-fix/)).

**To fetch again in a new session**, since `data/` is not in git: `uv sync`, then
`uv run goldloan prices fetch` (about 8 minutes, once), then `uv run goldloan prices check`.

**Next:** the user checks and merges the pull request, then session 5, the forecast.

## Session 4: loan maths (2026-12-23)

**Done**

- `src/goldloan/loan.py`: LTV, top-up, extra gold and further fall, under the current rules and,
  for loans sanctioned before 1 April 2026, the older ones as a separate scenario.
- Hand-worked cases A to I match to the rupee. Property tests cover random loans and junk input.
- `older-ltv-limit` for commercial banks now has three versions: 75, then 90 for loans
  sanctioned from 6 August 2020 to 31 March 2021, then 75 (RBI/2020-21/19, paragraph 2). This
  closes the gap session 2 found.
- A weekly `check-sources` workflow, separate from CI. It can also be started by hand.
- New wording for four rules after a review: `bullet-loan-tenor`, `older-loans-transition`,
  `ombudsman-complaint` and `june-2025-circular-repealed`. Their quotes and values are unchanged.

**Assumptions, each shown in the result where it applies**

- "30 days" is the 30 calendar days ending the day before the valuation date. RBI says "working
  days" where it means them.
- The preceding day's close is the latest one before the valuation date. Older than 5 days, it
  is flagged. Both the 5 days and the next number are our choices, not RBI's.
- Fewer than 15 closing prices are not called a 30-day average. A usual window has 20 to 22.
- One purity is used throughout: the nearest with a price on every day given. On a tie, the
  lower value. Only if no purity covers every day does it change by day.
- The outstanding amount picks the limit for loans that are not bullet. RBI does not say this
  plainly. If the sanctioned amount gives another limit, the result shows that top-up too.
- A part-payment on a bullet loan cuts the maturity amount by exactly that much.
- If more is owed than the maturity amount, the larger is used, in the borrower's total too.
- The top-up is held at the amount outstanding, plus any closing charges.
- For NBFCs, the older limit is measured on the outstanding amount, through the whole loan.
- LTV is rounded up and the further fall down, so neither looks safer than it is.

**Known gaps**

- The 2020 circular also covers regional rural banks. We have no older rules for them, so they
  get "not in our sources", as do the other lenders except commercial banks and NBFCs.
- It does not say what happens to 90 per cent loans after March 2021. The result says so.
- `older-ltv-maintained` says 75 per cent throughout, with no break for the 2020 rise. It is used
  only for how LTV is measured, never for the limit.
- The checklist has no items yet for the two new versions of `older-ltv-limit`.

**Open questions**

- The checklist boxes are unticked. A review found 33 of the 40 items fair, but it was itself
  blocked as an automated reader, so a person still has to read them and both Annex II PDFs.
- Does the weekly check work from GitHub's servers? RBI's site may refuse them. Check the first
  run once the workflow is on main.

**Next: session 3**, prices, once the IBJA question is settled, then session 5.

## Session 2, second pass: fixes after review (2026-12-23)

**Done**

- 53 rules with 326 citations. `check-sources` confirmed 471 quotes in 323 citations. It lists
  the other three as not checked: two in an ICRA PDF, and one archived RBI page with no text.
- Corrected rules 4, 6, 12, 13, 17 and 20 on the checklist, after the user's review.
- `quote` can be a list, and the build fails if a number in `value` is in no quote. The one
  exception is the 0 that starts the first LTV tier.
- `tests/test_critical_values.py` holds the numbers a result depends on, typed in by hand.
- New rules: loan definitions, no LTV limit set for income-generating loans, four borrower
  rights, the RBI Ombudsman, and the June 2025 meaning of "current value".
- Reported, not rules: bank farm loans above 75%, how NBFCs measured LTV, and one lender's
  view of older loans.

**What RBI said about loans sanctioned before a lender adopted the new rules**

| Lender | 6 June to 27 November 2025 | 28 November 2025 to 31 March 2026 | Since 1 April 2026 |
| --- | --- | --- | --- |
| Local area banks | Stay under the older rules | Silent | Silent |
| Commercial banks | Stay under the older rules | Not confirmed: the archived page has no text | Silent |
| The other five | Stay under the older rules | Stay under the older rules | Silent |

The June 2025 circular was repealed on 28 November 2025, "with immediate effect"
(RBI/2025-26/100, paragraph 3). Paragraph 4 says action already taken under a repealed circular
stays governed by it. The directions have a similar clause. RBI does not say whether that
covers loans already sanctioned, so the plan stays: calculate both.

**Found on the way**

- For bullet loans, the NBFC and urban co-operative texts say "the amount", where most say "the
  loan amount". The June 2025 circular said plainly that the amount deciding the LTV limit is
  the total payable at maturity (footnote 3 to paragraph 19). So `bullet-loan-tier-basis` stands.
- RBI's list of repealed circulars, at the end of the June 2025 circular, names the older
  circulars for regional rural and co-operative banks. Start there for their older rules.
- "30 days in breach" extra provisioning is not in the current gold chapters, so it was left out.

**For session 4**

- Valuation is now `{"method", "inputs", "average_days": 30}`; the older rule has `average_days`
  and `carat`.
- Ask whether the loan is for consumption or income. For income-generating loans, including farm
  credit, there is no RBI limit in these facts; the user must enter the lender's.

**Next: session 4**, the loan maths. Prices (session 3) come later.

## Session 2: knowledge base (2026-12-23)

**Done**

- 39 rules with 237 citations, covering commercial, small finance, local area, regional rural,
  urban and rural co-operative banks, and NBFCs. The commercial bank text was read in full on
  the RBI's website; for the other six, the quotes were matched by script, including the LTV table. Two
  press claims are marked `reported`.
- Every rule carries its source's exact words. `goldloan check-sources` opens each page and
  confirms the words are still in the cited paragraph. All 237 passed on 2026-12-23.
- Search by words, paragraph or lender type.
- `docs/session-02-checklist.md`: 20 rules for a person to check. **The gate needs this.**

**Answers to open questions**

- *Which directions apply now?* Since 28 November 2025, each lender type has its own Credit
  Facilities directions (LTV, valuation) and Responsible Business Conduct directions
  (auctions, borrower rights). Session 1's facts cited RBI/2025-26/47; they now cite these.
- *Do the auction rules read the same?* Yes, for all seven lender types.
- *What were the older rules?* For commercial banks and NBFCs: 75% LTV at any loan size, on
  the 30-day average of 22 carat gold, with no previous-close test. Read in the 2013 and 2014
  circulars. Banks measured LTV on the outstanding amount including accrued interest.

**This changes the plan**

- The plan says older loans stay under the older rules (NBFC paragraph 31). RBI deleted that
  paragraph with effect from 1 April 2026, and the current text does not say what applies to
  those loans. The tool must not state either answer as fact. Until RBI or a lender confirms
  one, session 4 should calculate both and show the user which is which.
- Bullet loans are capped at 12 months, so unrenewed ones sanctioned before 1 April 2026 all
  end by 31 March 2027. The question mostly affects longer instalment loans after that.

- For bullet loans, the total repayable at maturity also decides which LTV limit applies, not
  only the LTV itself (`bullet-loan-tier-basis`). Session 4 needs this.

**Decisions**

- A rule is written once and cites a paragraph per lender type, so `source_url` and
  `source_paragraph` in the YAML became `cite`. A built fact still has exactly one of each.
- `check-sources` is not in CI: an RBI outage should not block a merge. Session 7's daily job
  should run it.

- For rural co-operative banks, RBI's current page has a blank where the 75% limit should be.
  We cite its November 2025 version, which shows 75.

**Open questions**

- How are loans sanctioned before 1 April 2026 treated now?
- Older rules for regional rural, local area and co-operative banks.
- Does Annex II (the older rules, as a PDF) match our older rules? RBI's document server
  blocks automated readers, so a person has to open it. The file names are in the checklist.
- Does IBJA allow a free, non-commercial tool to show its rate? Needed before session 3.

## Session 1: skeleton, CI and fact schema (2026-12-23)

**Done**

- Python 3.12 project with uv, ruff, pyright (strict), pytest and Hypothesis.
- Fact schema, YAML loader, SQLite build with full-text search, and `goldloan build` and
  `goldloan search`.
- Three seed facts, read on the RBI's website: paragraphs 17, 19 and 20 of RBI/2025-26/47.
- CI workflow, and Claude attribution turned off in the repo's `.claude/settings.json`.

**Decisions**

- Built first in the CFA repo, then moved to this one on 2026-12-23 with its commits.
- A changed rule keeps its id and gains a new version. Versions whose dates overlap fail
  the build, which also covers two active facts with the same id.
- A failed build leaves the last good database in place.

**Found while checking sources**

- For bullet repayment loans, LTV uses the total repayable at maturity, not today's balance
  (RBI/2025-26/47, paragraph 6 and footnote 3). Session 4 must handle this, because it
  changes the top-up amount.
- The November 2025 NBFC directions (RBI/DOR/2025-26/347) repeat the valuation and LTV rules
  at paragraphs 40, 43 and 44, and paragraph 112 repeals earlier NBFC credit directions. So
  RBI/2025-26/47 may no longer be the right citation for NBFCs. Read on TaxGuru, not RBI.
- Annex II of the same document gives the older NBFC rules: 75% LTV on the 30-day average of
  22 carat gold, with no previous-close test. This probably answers the plan's open question
  about older loans, for NBFCs only. Also read on TaxGuru.

**Open questions**

- Which directions now apply to banks and to NBFCs, confirmed on the RBI's website?
- What were the older rules for banks?
- Do the auction rules read the same in the November 2025 NBFC directions?
- Does IBJA allow a free, non-commercial tool to show its rate? Needed before session 3.

**Next: session 2**, the knowledge base. Settle the first question before adding rules,
because it decides which document each rule cites.
