# goldloan

Tells an Indian gold-loan borrower the top-up needed now, and the odds of a further
top-up in 30, 60 and 90 days. So far it is a searchable
knowledge base of the RBI's rules, each quoting its source. There is no loan maths yet; see
the [build plan](docs/build-plan.md).

```bash
uv sync
uv run goldloan build                  # facts/*.yaml -> build/facts.db
uv run goldloan search "reserve price" --lender nbfc
uv run goldloan check-sources          # is every quote still on the source page?
```

Rules for working here are in [CLAUDE.md](CLAUDE.md); progress is in
[SESSION_LOG.md](SESSION_LOG.md).
