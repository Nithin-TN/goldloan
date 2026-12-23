# Session log

## Session 1: skeleton, CI and fact schema (2026-12-23)

**Done**

- Python 3.12 project with uv, ruff, pyright (strict), pytest and Hypothesis.
- Fact schema, YAML loader, SQLite build with full-text search, and `goldloan build` and
  `goldloan search`.
- Three seed facts, read on rbi.org.in: paragraphs 17, 19 and 20 of RBI/2025-26/47.
- CI workflow, and Claude attribution turned off in the repo's `.claude/settings.json`.

**Decisions**

- The project sits in `goldloan/` inside the CFA repo, not in its own repo as planned. The
  workflow and `.claude/settings.json` have to sit at the repo root. To move it later, copy
  the folder and those two files, and drop the `goldloan/` paths from the workflow.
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

- Which directions now apply to banks and to NBFCs, confirmed on rbi.org.in?
- What were the older rules for banks?
- Do the auction rules read the same in the November 2025 NBFC directions?
- Does IBJA allow a free, non-commercial tool to show its rate? Needed before session 3.

**Next: session 2**, the knowledge base. Settle the first question before adding rules,
because it decides which document each rule cites.
