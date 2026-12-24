# The prompt for session 1

Kept as a record. It was moved here from the build plan in session 8. The
address of the RBI's page was taken out later; see [the decision](decisions/07-no-rbi-links.md).

```text
SCOPE: Session 1 only. Build the repo skeleton, CI and fact schema for an
Indian gold-loan risk tool. Do NOT write loan maths, forecasts, scrapers, a
website or deployment code. Stop when the gate below passes.

PROJECT: The tool tells a gold-loan borrower the top-up needed now and the
odds of a further top-up in 30, 60 and 90 days. Python computes everything.
A language model never produces a number. Every feature needs a fallback that
looks finished and shows the date of its data.

FIRST: Read the repo. Tell me what exists, your plan, the files you will
create, and your confidence. Wait for my approval before writing.

BUILD:
1. Python 3.12 project with uv: src/goldloan/, tests/, facts/, data/ (raw
   prices gitignored), docs/. Add ruff, pyright, pytest and hypothesis.
2. CLAUDE.md under 120 lines: the project rules above, one job per session,
   commit before and after, never commit raw prices or keys, how to run
   tests, and "every fact needs a source".
3. A Pydantic Fact model: id, topic, statement, value, unit, source_url,
   source_paragraph, as_of, effective_from, effective_to, confidence
   (verified | reported | unverified), recheck_by, supersedes.
4. A loader for facts/*.yaml and a command that builds SQLite with FTS5
   search. The database is a build output and is not committed.
5. Three seed facts, each opened and checked at the source:
   [address removed: RBI/2025-26/47 of 6 June 2025]
   - paragraph 17: valuation method
   - paragraph 19: LTV limits by loan size
   - paragraph 20: LTV is maintained through the loan
   If the page will not load, mark the fact unverified and tell me. Do not
   fill it in from memory.
6. Tests: a missing source fails; an overdue recheck_by warns; a superseded
   fact stays readable; two active facts with the same id fail; search
   finds paragraph 20.
7. A GitHub Actions workflow that runs lint, types, tests and the build.
8. .claude/settings.json with all commit and pull request attribution off,
   including attribution.sessionUrl set to false. Check the key names at
   https://code.claude.com/docs/en/settings-reference first.
9. SESSION_LOG.md: what was done, decisions, open questions, next session.

GIT: Work on branch session-01-skeleton. Small commits with no Claude
trailer or co-author line. Push, then open a pull request. Do not merge it.

GATE: Show me the real output of ruff, pyright, pytest and the build
command, plus the CI result. Then remove source_url from one fact, show the
build failing, and restore it.

FINISH: List the files changed, what could break, and what you could not
verify.
```
