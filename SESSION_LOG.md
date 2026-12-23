# Session log

## Session 3: prices (in progress, 2026-12-23)

- The weekly source check ran on GitHub (run 51321532005): 474 quotes, 0 problems, and 3
  citations listed as not checked. So RBI's site does not refuse GitHub's servers.
- The user read NBFC Annex II by hand: 75 per cent and the 30-day average both match. The
  commercial bank Annex II had nothing usable, so it stays unticked. No fact cites it.
- The checklist now has items 41 and 42, for the two newer versions of `older-ltv-limit`.

## Session 4: loan maths (2026-12-23)

**Done**

- `src/goldloan/loan.py`: LTV, top-up, extra gold and further fall, under the current rules and,
  for loans sanctioned before 1 April 2026, the older ones as a separate scenario.
- Hand-worked cases A to I match to the rupee. Property tests cover random loans and junk input.
- `older-ltv-limit` for commercial banks now has three versions: 75, then 90 for loans
  sanctioned from 6 August 2020 to 31 March 2021, then 75 (RBI/2020-21/19, paragraph 2). This
  closes the gap session 2 found.
- A weekly `check-sources` workflow, separate from CI. It can also be started by hand.
- New wording for four rules after a review: `bullet-loan-tenor`, `older-loans-transition`,
  `ombudsman-complaint` and `june-2025-circular-repealed`. Their quotes and values are unchanged.

**Assumptions, each shown in the result where it applies**

- "30 days" is the 30 calendar days ending the day before the valuation date. RBI says "working
  days" where it means them.
- The preceding day's close is the latest one before the valuation date. Older than 5 days, it
  is flagged. Both the 5 days and the next number are our choices, not RBI's.
- Fewer than 15 closing prices are not called a 30-day average. A usual window has 20 to 22.
- One purity is used throughout: the nearest with a price on every day given. On a tie, the
  lower value. Only if no purity covers every day does it change by day.
- The outstanding amount picks the limit for loans that are not bullet. RBI does not say this
  plainly. If the sanctioned amount gives another limit, the result shows that top-up too.
- A part-payment on a bullet loan cuts the maturity amount by exactly that much.
- If more is owed than the maturity amount, the larger is used, in the borrower's total too.
- The top-up is held at the amount outstanding, plus any closing charges.
- For NBFCs, the older limit is measured on the outstanding amount, through the whole loan.
- LTV is rounded up and the further fall down, so neither looks safer than it is.

**Known gaps**

- The 2020 circular also covers regional rural banks. We have no older rules for them, so they
  get "not in our sources", as do the other lenders except commercial banks and NBFCs.
- It does not say what happens to 90 per cent loans after March 2021. The result says so.
- `older-ltv-maintained` says 75 per cent throughout, with no break for the 2020 rise. It is used
  only for how LTV is measured, never for the limit.
- The checklist has no items yet for the two new versions of `older-ltv-limit`.

**Open questions**

- The checklist boxes are unticked. A review found 33 of the 40 items fair, but it was itself
  blocked as an automated reader, so a person still has to read them and both Annex II PDFs.
- Does the weekly check work from GitHub's servers? RBI's site may refuse them. Check the first
  run once the workflow is on main.

**Next: session 3**, prices, once the IBJA question is settled, then session 5.

## Session 2, second pass: fixes after review (2026-12-23)

**Done**

- 53 rules with 326 citations. `check-sources` confirmed 471 quotes in 323 citations. It lists
  the other three as not checked: two in an ICRA PDF, and one archived RBI page with no text.
- Corrected rules 4, 6, 12, 13, 17 and 20 on the checklist, after the user's review.
- `quote` can be a list, and the build fails if a number in `value` is in no quote. The one
  exception is the 0 that starts the first LTV tier.
- `tests/test_critical_values.py` holds the numbers a result depends on, typed in by hand.
- New rules: loan definitions, no LTV limit set for income-generating loans, four borrower
  rights, the RBI Ombudsman, and the June 2025 meaning of "current value".
- Reported, not rules: bank farm loans above 75%, how NBFCs measured LTV, and one lender's
  view of older loans.

**What RBI said about loans sanctioned before a lender adopted the new rules**

| Lender | 6 June to 27 November 2025 | 28 November 2025 to 31 March 2026 | Since 1 April 2026 |
| --- | --- | --- | --- |
| Local area banks | Stay under the older rules | Silent | Silent |
| Commercial banks | Stay under the older rules | Not confirmed: the archived page has no text | Silent |
| The other five | Stay under the older rules | Stay under the older rules | Silent |

The June 2025 circular was repealed on 28 November 2025, "with immediate effect"
(RBI/2025-26/100, paragraph 3). Paragraph 4 says action already taken under a repealed circular
stays governed by it. The directions have a similar clause. RBI does not say whether that
covers loans already sanctioned, so the plan stays: calculate both.

**Found on the way**

- For bullet loans, the NBFC and urban co-operative texts say "the amount", where most say "the
  loan amount". The June 2025 circular said plainly that the amount deciding the LTV limit is
  the total payable at maturity (footnote 3 to paragraph 19). So `bullet-loan-tier-basis` stands.
- RBI's list of repealed circulars, at the end of the June 2025 circular, names the older
  circulars for regional rural and co-operative banks. Start there for their older rules.
- "30 days in breach" extra provisioning is not in the current gold chapters, so it was left out.

**For session 4**

- Valuation is now `{"method", "inputs", "average_days": 30}`; the older rule has `average_days`
  and `carat`.
- Ask whether the loan is for consumption or income. For income-generating loans, including farm
  credit, there is no RBI limit in these facts; the user must enter the lender's.

**Next: session 4**, the loan maths. Prices (session 3) come later.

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
