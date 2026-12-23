# goldloan

Tells an Indian gold-loan borrower the top-up needed now, and the odds of a further
top-up in 30, 60 and 90 days. The full plan is in `docs/build-plan.md`; read
`SESSION_LOG.md` for where things stand.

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
- Commit before starting and after finishing. Push before leaving.
- Work on a branch named `session-NN-topic` and open a pull request. Do not merge it.
- No Claude trailer, co-author line or session link in commits or pull requests.
- End by updating `SESSION_LOG.md`.

## Commands

Run these from `goldloan/`. CI runs the same ones.

```bash
uv sync
uv run ruff format --check .
uv run ruff check .
uv run pyright
uv run pytest
uv run goldloan build
uv run goldloan search "paragraph 20"
```

## Facts

- `facts/*.yaml` holds the facts, `src/goldloan/facts.py` the schema and checks, and
  `src/goldloan/store.py` the SQLite build. `build/facts.db` is an output: never commit it.
- `as_of` is the day someone read the source. Change it only after reading it again.
- When a rule changes, keep the old version: set its `effective_to`, then add a new entry
  with the same `id` and `supersedes` set to that id. Versions of one id may not overlap.
- `effective_from` is not enough to pick a loan's rule set. Lenders adopted the 2025 rules
  on different dates, and older loans stay under the older rules.
- An overdue `recheck_by` warns and does not fail the build.
