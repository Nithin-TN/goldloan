# goldloan

Gold loans in India have a limit: the loan may not be worth more than a set share of the gold. When
gold falls, the lender can ask the borrower to pay some back, a top-up. goldloan works out the
top-up needed now, and the odds of a further one in 30, 60 and 90 days.

**This is not financial or legal advice.** Ask your lender before you act.

## What works today

- **The rules.** 57 rules on gold loans, mostly the RBI's, each with its document's title, the
  paragraph and the source's exact words. The search is weak: every word you type must match,
  so it finds nothing for [104 borrower-style questions](docs/search-baseline.md).
- **The top-up needed now**, under the current rules and the older ones, as Python code.
- **The odds**, from a simple model. It won a [test on 2023 to 2026](docs/validation-report.md)
  against two others, with the rule for winning fixed before the results were seen.
- **A daily table** of those odds, on the
  [`tables` branch](https://github.com/Nithin-TN/goldloan/tree/tables).

## What does not exist yet

There is no website, no calculator a borrower can use, and nothing that answers questions. The
[build plan](docs/build-plan.md) says what comes next.

## The accuracy record

Every forecast is saved on the day it is made and never changed. What happened is added later.

- [Forecasts](https://github.com/Nithin-TN/goldloan/blob/tables/forecasts.csv)
- [Outcomes](https://github.com/Nithin-TN/goldloan/blob/tables/outcomes.csv). The first forecasts
  are from 23 December 2026, so there are none before late January 2027.
- [What the columns mean](docs/contracts.md)

## Limits

- The price is an estimate for testing and learning, not a market price. It adds import duty to the
  gold price and rupee rate published by [nbp.pl](https://nbp.pl), and leaves out GST and local
  premiums. nbp.pl does not endorse this project.
- The odds are not a promise. In testing, the 60 and 90 day odds ran too high.
- It never predicts the gold price or whether a borrower will default.
- Few of the rules have been checked by a person against the source. A program checks that each
  quote is still on its page, not that our wording means the same.
- How the RBI now treats loans from before the 2025 rules is not settled, so we show both.
- India only, in English only.

## Run it

You need [uv](https://docs.astral.sh/uv/). Prices are downloaded to your machine and never shared.

```bash
uv sync
uv run pytest -m "not slow"            # under a minute; without -m it runs every test
uv run goldloan build                  # facts/*.yaml -> build/facts.db
uv run goldloan search "reserve price" --lender nbfc
uv run goldloan prices fetch           # about 7 minutes the first time; then new days only
uv run goldloan prices latest          # the last good estimate, with its dates
uv run goldloan forecast               # odds for three made-up loans
uv run goldloan backtest score         # every score, from docs/backtest-results.csv
uv run goldloan backup --out FILE      # the code, the record and their history in one file
uv run goldloan restore-check FILE     # does that backup restore?
```

## More

- Found a wrong rule or a bug? See [CONTRIBUTING.md](CONTRIBUTING.md). Never post loan papers.
- A security problem: [SECURITY.md](SECURITY.md).
- [Why things are as they are](docs/decisions/), [what to do when a workflow is red](docs/runbook.md),
  [rules for working here](CLAUDE.md) and the [session log](SESSION_LOG.md).

Licence: [Apache-2.0](LICENSE) for our code and words. RBI quotes and nbp.pl data stay theirs; see
[NOTICE](NOTICE).
