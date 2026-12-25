# Contributing

Issues and pull requests are public. **Never post your name, account number or loan papers**, or
anyone else's.

## A rule is wrong or out of date

Open an issue with the form "A rule is wrong or out of date". We need two things:

- the address of the source, such as the page on the RBI's website
- the paragraph number

Without both we cannot change a rule. A news article can tell us where to look, but it is not enough.

## Changing code

```bash
uv sync
uv run ruff format --check .
uv run ruff check .
uv run pyright
uv run pytest -m "not slow"   # under a minute
uv run pytest --cov           # every test, as CI runs it; coverage may not fall below the floor
uv run goldloan build
uv run goldloan questions check
```

Open a pull request against `main`. For something large, open an issue first. By contributing you
agree that your work is under the [Apache-2.0 licence](LICENSE).

A new version of NumPy could change the odds, because it draws the random numbers. The tests compare
known odds. If they fail after an update, do not adjust them: say so in the pull request.

## What we refuse

- Raw prices, in any file, log, test or issue. Tests use made-up ones.
- A fact without a source that was opened and read.
- Any change to the backtest: its rule, its results in `docs/backtest-results.csv`, or a second run.
- Any edit to the accuracy record on the `tables` branch. It only grows.
- Predictions of the gold price or of who will default, and advice on trading.
