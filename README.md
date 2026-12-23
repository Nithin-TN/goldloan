# goldloan

Tells an Indian gold-loan borrower the top-up needed now, and the odds of a further
top-up in 30, 60 and 90 days. Session 1 of the [build plan](docs/build-plan.md) is the
skeleton: a checked store of sourced facts. There is no loan maths yet.

```bash
uv sync
uv run goldloan build                  # facts/*.yaml -> build/facts.db
uv run goldloan search "paragraph 20"
```

Rules for working here are in [CLAUDE.md](CLAUDE.md); progress is in
[SESSION_LOG.md](SESSION_LOG.md).
