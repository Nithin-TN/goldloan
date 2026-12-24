# goldloan

Tells an Indian gold-loan borrower the top-up needed now, and the odds of a further one in 30, 60
and 90 days. The plan is `docs/build-plan.md`; read `SESSION_LOG.md` for where things stand.

## Rules

- Python computes every number. A language model never produces one.
- Every fact needs a source: a URL and a paragraph, opened and read. If a page will not
  load, mark the fact `unverified` and say so. Never fill one in from memory.
- Every feature needs a fallback that looks finished and shows the date of its data.
- Never smooth a price fall, and never present an estimate as a promise.
- Never predict the gold price or a borrower's default, and never advise on options.
- Never commit raw prices or keys. Raw prices go in `data/`, which is gitignored.

## Sessions

- One job per session, as listed in the plan. Stop when its gate passes.
- Try each feature the way a borrower would, not only the way the code expects.
- Commit before starting and after finishing. Push before leaving.
- Work on a branch named `session-NN-topic` and open a pull request. Do not merge it.
- No Claude trailer, co-author line or session link in commits or pull requests.
- End by updating `SESSION_LOG.md`. A big choice gets a page in `docs/decisions/`.

## Commands

CI runs the first eight. `docs/runbook.md` says what to do when a workflow is red.

```bash
uv sync
uv run ruff format --check .
uv run ruff check .
uv run pyright
uv run pytest --cov              # every test; quick: uv run pytest -m "not slow"
uv run goldloan build
uv run goldloan search "reserve price" --lender nbfc
uv run goldloan questions check  # labels; also gaps, baseline and checklist, which write docs/
uv run goldloan check-sources    # opens every source; runs weekly, not in CI
uv run goldloan prices fetch     # new days only, into data/; also check and latest
uv run goldloan forecast         # odds for three made-up loans, without prices
uv run goldloan backtest score   # needs prices; reads docs/backtest-results.csv
uv run goldloan daily --state S --out O --commit SHA   # makes the day's table; never pushes
uv run goldloan backup --out F   # then restore-check F; also watch tables and watch main
```

## Loan maths

- `src/goldloan/loan.py` is pure: no network, clock or printing. `assess(loan, facts)` never
  raises; bad input returns a message. Use Decimal, and round only at the end.
- Limits and methods come from `facts/`. Look current rules up by valuation date and older
  ones by sanction date. Never merge the two scenarios or pick one. List every assumption made.

## Prices

- An estimate for testing and learning, not a market price: NBP's zloty gold price / its rupee
  rate x (1 + duty). Say so wherever it is shown. Download only from NBP, and H.10 as a check.
- `prices.py` and `duty.py` are pure. `price_store.py` does the network and files.
- Three dates: `published_on`, `price_date` (picks the duty) and `rate_date` (picks the rupee
  rate). Anything that looks back in time may use a price only from `published_on`.
- Checks flag; they never change, smooth or convert a price. An untrusted value is listed, not used.
- Tests use made-up responses. No real price in git, logs, tests or pull requests.
- Exchange rates over 1 per cent apart are flagged and kept, because real crash days do that. Over
  5 per cent is treated as a data error and not used.
- A gap in one direction for 5 or more checked days marks the rupee rate doubtful. Keep those
  prices, but no backtest window, average or daily move may touch them. Never use H.10 as the rate.
- Show the source line from `credit()` with every estimate. Never show the bank's full name or
  logo: they need its consent. Fetch slowly, and stop if nbp.pl refuses.
- Duty is three facts with no lender: basic, cess and surcharge. Without all three, no estimate.

## Forecast

- `forecast.py` is pure. Each model only makes price paths; `over_limit` decides for all of them,
  and must agree with `loan.py`. Limits come from `loan.py` through `lowest_value`.
- `SHIPS` is the one place that names the model users see: A, chosen by session 6's test.
- Prices from 2023 on were session 6's test. `tuning.py` refuses them. Never tune on them, never
  widen its lists, and never change `FINAL` after seeing results.
- Models see only what was published by the forecast date.
- In A and C the expected price is always today's. Never cap, trim or smooth a real move.
- A weekday with no close is missing: not in the average, and never a repeated price.
- Give odds separately for each rule set. Show the words, never 0 or 100 per cent.
- Bad input gives a message, never an error. Prices over 3 days old get a warning; over 7, no odds.

## Backtest

- The test on 2023 to 2026 has been run, once. Never run it again, and never change the rule in
  `backtest.py` or `docs/backtest-results.csv`. Those years can no longer give a fair test.
- Scores come only from that file. If you find a bug in it, stop and tell the user first.

## Daily job

- The table must agree with `forecast()` within 0.5 points. Never hold it back for a large fall.
- On any failure only `status.json` changes. Messages never hold a price, not even error messages.
- The record only grows. Never edit, replace or fill in a forecast later, in code or by hand.
- In `daily.yml`, the job that can write runs no project code. Only a run may change `tables`.
- The four files must fit `contracts.py`; see `docs/contracts.md` before changing one. Old rows stay
  valid. Try a stricter contract on the real files first: a refusal costs a day of the record.
- No workflow uses `pull_request_target`. Actions are pinned to commits; `test_workflows.py` checks.

## Facts

- `facts/documents.yaml` lists the sources; the other files in `facts/` hold the rules.
  `cite` maps a document key to a paragraph, and each citation becomes one fact.
- `facts.py`: schema. `store.py`: SQLite build. `sources.py`: source check. Never commit `build/`.
- Each document has a `country` and a `kind`. Never show a `report` or `lender-policy` as a rule.
- Never write, guess or ask to see a locked question. `origin: real` is only for ones the user gives.
- `quote` is the source's exact words, one string or a list. After a change, run `check-sources`.
- Every number in `value` must appear in a quote, or be listed in `unquoted_numbers` with a reason.
  Store numbers as numbers, never inside text. Ask the user before adding exceptions.
- That check cannot see two numbers swapped. `tests/test_critical_values.py` can: its values
  are typed in by hand. Open the source before changing one, and never read them from `facts/`.
- For a source the checker cannot read, such as a PDF, set `checked_by_hand` on the document.
- Each lender type has its own RBI directions. Cite the current `BS_ViewMasDirections.aspx` page.
- Do not work around the bot check on the RBI's PDF server. Ask the user to open the PDF.
- No RBI address outside `facts/`, nor in commits or pull requests: give the title and paragraph.
- `as_of`: the day someone read the source. Change it only after rereading. `recheck_by` only warns.
- When a rule changes, keep the old version: set its `effective_to`, then add a new entry
  with the same `id` and `supersedes` set to that id. Versions may not overlap for a lender.
- `effective_from` is not enough to pick a loan's rule set. Lenders adopted the 2025 rules
  on different dates, and how RBI now treats older loans is an open question.
