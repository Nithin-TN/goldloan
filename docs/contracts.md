# Contracts for the published files

The daily job writes four files to the `tables` branch. The website will be built from them, so their
form is fixed here. The job checks all four before publishing. If one does not fit, only
`status.json` changes, and its `reason` names the field.

| File | Contract |
| --- | --- |
| `table.json` | [`contracts/table.schema.json`](../contracts/table.schema.json) |
| `status.json` | [`contracts/status.schema.json`](../contracts/status.schema.json) |
| `forecasts.csv`, `outcomes.csv` | The columns below |

The models in `src/goldloan/contracts.py` are the original. The JSON Schemas are made from them by
`uv run python scripts/write_contracts.py`, and a test fails if they differ. Two checks do not fit in
a JSON Schema: a failed run has a reason and a published one does not, and `last_good` is about the
table beside it. The meaning of `table.json` is in its own `how_to_read`.

## Both CSV files

UTF-8, a header line, commas, quotes only where needed, and `\n` at the end of every line. Dates are
`YYYY-MM-DD`. Either file may be empty before the first forecast. They only grow: a line is never
changed or removed.

## `forecasts.csv`

| Column | Form | Meaning |
| --- | --- | --- |
| `forecast_date` | date, in order | The day in Warsaw, where the price is published, when the forecast was made |
| `rules` | `current` or `older` | Which set of RBI rules |
| `room` | whole number | How far gold can fall before the loan is over its limit, in per cent |
| `days` | whole number | Length of the period, in days |
| `until` | date | `forecast_date` + `days` |
| `odds` | 0 to 1, 6 decimals | The odds of going over at least once in the period |
| `model` | text | The model that made it |
| `settings` | JSON object | That model's settings on that day |
| `commit` | 40 characters | The code that made it |

Each date has one row for every combination of rules, room and period in the code, now 2 x 4 x 3 = 24.
A missing or repeated row is refused.

**If the loans or periods change later, old dates stay valid.** `GRIDS` in `contracts.py` lists the
combinations by the first date they apply to. The old ones are written out there by hand, and the new
ones are added from the day of the change. Old rows are never removed, and never filled in for new
loans.

## `outcomes.csv`

| Column | Form | Meaning |
| --- | --- | --- |
| `forecast_date`, `rules`, `room`, `days` | as above | Which forecast. Each has at most one outcome |
| `outcome` | `yes`, `no` or `left out` | Whether the loan went over its limit |
| `note` | text | Why it was left out, or what was not checked. Otherwise empty |
| `filled_on` | date | When it was added, never before the period ended |

## The format number

`format` in both JSON files is 1. The CSV files have no number of their own, so they follow the one in
`status.json`.

**It goes up when** a field or column is removed, renamed, or changes its type, unit or meaning, and
when the levels, the days or the names of the rules change. The website must be ready for the new
number first, because it refuses one it does not know.

**It stays when** an optional field is added. The schema still changes in the same pull request,
because the job refuses fields that the contract does not list. A website should ignore fields it does
not know.

`forecasts.csv` and `outcomes.csv` never change their columns, because old lines may not be rewritten.
New columns would go in a new file.
