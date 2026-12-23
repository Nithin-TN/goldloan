# Session log

## Session 2: knowledge base (2026-12-23)

**Done**

- 39 rules with 237 citations, covering commercial, small finance, local area, regional rural,
  urban and rural co-operative banks, and NBFCs. The commercial bank text was read in full on
  rbi.org.in; for the other six, the quotes were matched by script, including the LTV table. Two
  press claims are marked `reported`.
- Every rule carries its source's exact words. `goldloan check-sources` opens each page and
  confirms the words are still in the cited paragraph. All 237 passed on 2026-12-23.
- Search by words, paragraph or lender type.
- `docs/session-02-checklist.md`: 20 rules for a person to check. **The gate needs this.**

**Answers to open questions**

- *Which directions apply now?* Since 28 November 2025, each lender type has its own Credit
  Facilities directions (LTV, valuation) and Responsible Business Conduct directions
  (auctions, borrower rights). Session 1's facts cited RBI/2025-26/47; they now cite these.
- *Do the auction rules read the same?* Yes, for all seven lender types.
- *What were the older rules?* For commercial banks and NBFCs: 75% LTV at any loan size, on
  the 30-day average of 22 carat gold, with no previous-close test. Read in the 2013 and 2014
  circulars. Banks measured LTV on the outstanding amount including accrued interest.

**This changes the plan**

- The plan says older loans stay under the older rules (NBFC paragraph 31). RBI deleted that
  paragraph with effect from 1 April 2026, and the current text does not say what applies to
  those loans. The tool must not state either answer as fact. Until RBI or a lender confirms
  one, session 4 should calculate both and show the user which is which.
- Bullet loans are capped at 12 months, so unrenewed ones sanctioned before 1 April 2026 all
  end by 31 March 2027. The question mostly affects longer instalment loans after that.

- For bullet loans, the total repayable at maturity also decides which LTV limit applies, not
  only the LTV itself (`bullet-loan-tier-basis`). Session 4 needs this.

**Decisions**

- A rule is written once and cites a paragraph per lender type, so `source_url` and
  `source_paragraph` in the YAML became `cite`. A built fact still has exactly one of each.
- `check-sources` is not in CI: an RBI outage should not block a merge. Session 7's daily job
  should run it.

- For rural co-operative banks, RBI's current page has a blank where the 75% limit should be.
  We cite its November 2025 version, which shows 75.

**Open questions**

- How are loans sanctioned before 1 April 2026 treated now?
- Older rules for regional rural, local area and co-operative banks.
- Does Annex II (the older rules, as a PDF) match our older rules? RBI's document server
  blocks automated readers, so a person has to open it. Links are in the checklist.
- Does IBJA allow a free, non-commercial tool to show its rate? Needed before session 3.

**Next: session 3**, price history and source checks.

## Session 1: skeleton, CI and fact schema (2026-12-23)

**Done**

- Python 3.12 project with uv, ruff, pyright (strict), pytest and Hypothesis.
- Fact schema, YAML loader, SQLite build with full-text search, and `goldloan build` and
  `goldloan search`.
- Three seed facts, read on rbi.org.in: paragraphs 17, 19 and 20 of RBI/2025-26/47.
- CI workflow, and Claude attribution turned off in the repo's `.claude/settings.json`.

**Decisions**

- Built first in the CFA repo, then moved to this one on 2026-12-23 with its commits.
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
