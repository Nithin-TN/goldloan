# goldloan

Tells an Indian gold-loan borrower the top-up needed now, and the odds of a further
top-up in 30, 60 and 90 days. So far it has a searchable
knowledge base of the RBI's rules, each quoting its source, the loan maths for the top-up
needed now (`src/goldloan/loan.py`), a gold price estimate for private testing, and three models
for the odds (`src/goldloan/forecast.py`). A test on 2023 to 2026 chose the simplest one: see the
[validation report](docs/validation-report.md). Once a day, a workflow saves its odds as a table on
the `tables` branch, with a record of every forecast and what happened. There is no website yet; see
the [build plan](docs/build-plan.md).

The price is an estimate, not an Indian market price. It adds import duty to the gold price and
rupee rate published by [nbp.pl](https://nbp.pl), and leaves out GST and local premiums. nbp.pl
does not endorse this project.

```bash
uv sync
uv run goldloan build                  # facts/*.yaml -> build/facts.db
uv run goldloan search "reserve price" --lender nbfc
uv run goldloan check-sources          # is every quote still on the source page?
uv run goldloan prices fetch           # new days only, into data/
uv run goldloan prices check           # what looks wrong; shows no prices
uv run goldloan prices latest          # the last good estimate, with its dates
uv run goldloan forecast               # odds for three made-up loans, without prices
uv run goldloan tune                   # how the settings were chosen, on prices to 2022
uv run goldloan backtest score         # every score, from docs/backtest-results.csv
uv run goldloan daily --help           # the daily job, as the workflow runs it; it never pushes
```

Rules for working here are in [CLAUDE.md](CLAUDE.md); progress is in
[SESSION_LOG.md](SESSION_LOG.md).
