# Gold-loan risk product: build plan

Dec 23, 2026 · @Nithin  Talapaka

## Decision

Build a tool that tells an Indian gold-loan borrower how much they may have to top up, and how likely that is, over the next 30, 60 and 90 days. Then give lenders the same forecast across a whole loan book.

|  | Version 1 | Version 2 |
| --- | --- | --- |
| Borrower | Top-up needed today, likely top-up later, rights before auction | Questions answered in Telugu, Tamil, Hindi and English |
| Lender | None | Expected breaches by week, cash needed, cost of delaying auctions |
| Research | Public backtest and validation report | Securitization payouts, hedging what-if, language-model evaluation |
| Running cost | About $0 to $1 a month | About $2 to $12 a month |

Three things are out of scope: predicting where gold is heading, predicting which borrower will default, and advising anyone to trade options. The first is not credible, the second needs private lender data, and the third is regulated advice.

## Findings that shape the design

Many loans taken near the January peak are already past their limit, so the main output must be the top-up amount, not only the odds of a breach.

| Finding | What the product does |
| --- | --- |
| Gold fell from ₹1,75,340 to ₹1,25,090 per 10 g between 29 January and 21 December ([IBJA figures, reported](https://bhaskarlive.in/business/after-a-lacklustre-2026-will-gold-shine-next-year-2181378)). A 75% loan from the peak is now at about 105%, before interest. | Shows the top-up needed now, and the chance it will still be enough later |
| RBI first said that loans sanctioned before a lender adopted the new rules stay under the older ones ([June 2025, paragraph 4](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12859)). Its current directions no longer say so. | Asks for the loan date. For loans sanctioned before 1 April 2026, calculates both rule sets and labels the older one “if your lender still applies the older limit”, never as RBI’s requirement |
| Gold is valued at the lower of the 30-day average and the previous close ([RBI, paragraph 17](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12859)). When prices fall, the previous close applies at once. | Computes both every day; never smooths a fall |
| RBI sets no fixed procedure for a breach. Lenders must have their own policy. ([RBI, paragraph 8](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12859)) | Cure time is a user setting, never a stated fact |
| Lenders may delay auctions by up to two months, but there is no formal order ([Business Today, 23 December](https://www.businesstoday.in/personal-finance/story/missed-your-gold-loan-repayment-nbfcs-may-give-borrowers-two-extra-months-before-auction-report-575211-2026-12-23)) | Makes the 60-day delay the central lender scenario |
| Tamil Nadu, Telangana and Odisha have nearly 71% of public-sector banks’ margin calls ([Business Today](https://businesstoday.in/personal-finance/story/bt-explainer-why-timely-gold-loan-repayments-may-not-save-your-pledged-jewellery-from-auction-575247-2026-12-23)) | Telugu and Tamil come before Hindi |
| Banks may not take their own commodity-derivative positions; NBFCs were not explicitly barred when [Dvara Research](https://dvararesearch.com/de-risking-lenders-safeguarding-borrowers-a-case-for-commodity-derivatives/) reviewed it | Hedging is a labelled what-if, modelled for NBFCs |
| Calculators already give the breach price ([example](https://bankcreds.com/emi-calculator/gold-loan-auction-risk-calculator/)) | Competes on tested probabilities and an open accuracy record |

## Architecture

Every visitor sees a saved result first, and anything slower only improves it.

*Diagram: The browser depends only on Cloudflare, so other failures stay hidden (system parts and what each depends on)*

+ Borrower or lender, in the browser · The calculator and the lender file run here, so both work with no server
+ Cloudflare, always on
  + Saved tables · Odds, prices and rule text · Last good copy, always dated
  + Small API · Rate limits, cache, checks · Never runs a simulation
  + Answers, version 2 · Finds the rule, explains it · Falls back to the rule text
+ GitHub Actions, daily · Fetches prices and runs the forecast · Holds the deploy keys
+ Modal, on demand, version 2 · Large lender runs and a fine-tuned model · Off when idle; saves each result
+ the only connection the user needs
+ Borrower or lender, in the browser ↔ Cloudflare, always on
+ GitHub Actions, daily → Saved tables: new tables, only if checks pass
+ Small API ↔ Modal, on demand, version 2: big jobs only

| Layer | Choice |
| --- | --- |
| Forecast and loan maths | Python: NumPy, SciPy, Polars, Pydantic |
| Facts and rules | YAML files in Git, built into SQLite with FTS5 search |
| Prices | One Parquet file read by DuckDB, kept private. Raw values only; estimates are worked out when read |
| Website | Next.js static export, Tailwind; loan maths ported to TypeScript |
| Live answers | A plain TypeScript Worker calling Workers AI |
| Tests | pytest, Hypothesis, Playwright |

LangGraph is not in the live path. The answer flow is four fixed steps inside a Worker, and LangGraph in Python would keep Modal running for every question.

## Online or local

Nearly all of version 1 can be built in Claude Code online. Each session gets about [4 vCPUs, 16 GB of RAM and 30 GB of disk](https://code.claude.com/docs/en/cloud-environments), with Python, Node, Docker and Chrome installed.

| Work | Where | Why |
| --- | --- | --- |
| Code, tests, forecast, backtest, website, securitization engine | Online | Fits the limits; Docker is available |
| Deploying to Cloudflare and Modal | GitHub Actions | Keys stay out of Claude’s sessions |
| Price sites that block cloud servers | Local | Your home connection may get through |
| Design study with SkillUI, MIMIC and Chrome DevTools | Local | Those tools live on your laptop |
| Fine-tuning, version 2 | Kaggle | Online sessions list no GPU |

**Set up once before session 1**

- [ ] Create a private GitHub repo and connect it to Claude Code online
- [ ] Create an environment named `goldloan` with **Limited** network access, and keep **Allow package managers** checked
- [ ] Add these allowed domains: `*.rbi.org.in`, `*.ibjarates.com`, `*.crisilratings.com`, `*.crisil.com`
- [ ] Protect the main branch on GitHub, because the online proxy does not limit which branches a session can push to
- [ ] Copy your design skills into the repo’s `.claude/skills/`; skills in your laptop’s user folder do not load online

**Working rules**

- Push before leaving a session. Unpushed work is lost if the machine is reclaimed.
- Move online work to the laptop with `claude --teleport`. A terminal session cannot be pushed the other way, so start a new one with `claude --cloud`.
- Split any command that runs longer than 10 minutes, or run it in the background.
- Turn off commit attribution in the repo settings. Online sessions otherwise add a `Claude-Session` line to commits.
- Online work uses the same plan limits as local work, so run one session at a time.

## Forecast and its test

The forecast ships only if it beats two simple baselines on data it has never seen. Otherwise the better baseline ships.

1. **Baseline A:** simulated moves of constant volatility with no price trend, measured on the last 250 daily moves.
2. **Baseline B:** how often the same loan would have gone over its limit in past periods of the same length.
3. **Candidate:** filtered historical simulation, which scales real past price moves to today’s volatility. The volatility is EWMA with a decay of 0.97.

The settings were chosen in session 5 on prices to 2022, and are listed in `SESSION_LOG.md`. Session 6 may not change them after seeing its results.

Baseline A also gives known answers to test the code against. This is the chance of a breach at 24.8% yearly volatility, the [2 December level for US gold futures options](https://trading-commodity.com/options-chain/gc/):

| Fall that causes a breach | 30 days | 60 days | 90 days |
| --- | --- | --- | --- |
| 5% | 48.3% | 62.6% | 69.4% |
| 10% | 14.6% | 31.0% | 41.3% |
| 15% | 2.4% | 11.5% | 20.3% |
| 20% | 0.2% | 3.0% | 7.8% |

These are model values, not a forecast for any loan. They assume the price is watched continuously. We check once a day, which lowers the odds noticeably: for a 5% fall in 30 days, from 48.3% to 41.2%.

**Result, 23 December 2026: model A ships.** Its main score was 0.0641, against 0.0707 for the candidate and 0.0763 for B. The candidate had to beat both clearly, and did not. The lead over the candidate could be chance. At 60 and 90 days model A’s odds ran too high. See `docs/validation-report.md`.

**Test design**

- Session 6 should look at two known weaknesses of the candidate: it can draw one-day falls larger than any real one, and it loses runs of bad days.
- Tune on data up to the end of 2022. Test once on 2023 to 2026, which includes this year’s crash.
- Score with the Brier score and a calibration chart, with uncertainty from block bootstrapping.
- Judge mainly at 30 days. Thirteen years holds about 158 separate 30-day windows but only about 53 separate 90-day ones.
- Report the 2013 fall separately if a usable daily rupee series goes back that far.

## Sessions and gates

Version 1 is nine sessions. Each does one job, and the next one starts only when its gate passes.

| # | Session | Where | Gate |
| --- | --- | --- | --- |
| 1 | Repo skeleton, CLAUDE.md, CI, fact schema | Online | CI is green; a fact with no source fails the build |
| 2 | Knowledge base: rules, sources, search | Online | Every rule links to its RBI paragraph; you check 20 by hand |
| 3 | Price history and source checks | Online | The full NBP history has no unexplained gap or flag; NBP’s exchange rate is within 1% of the Federal Reserve’s or is flagged; the falls of April 2013 and January 2026, and both later duty changes, land on the right day |
| 4 | Loan maths: LTV, valuation, top-up | Online | Hand-worked cases match to the rupee |
| 5 | Forecast and both baselines | Online | Matches the reference table within simulation error |
| 6 | Backtest and validation report | Online | **Go or no-go:** candidate beats both baselines, or a baseline ships. *Done: baseline A ships* |
| 7 | Daily job and saved tables | Online + GitHub Actions | A bad price day publishes nothing and keeps the last good table. *Built; its first real run on GitHub comes after merging* |
| 8 | Borrower page and calculator | Online | TypeScript and Python give the same answers on 1,000 random loans |
| 9 | Failure tests, design polish, launch | Local + online | Every failure test passes; 5 of 10 real borrowers understand it unaided |

Version 2 starts only after version 1 is live.

| # | Session | Where | Gate |
| --- | --- | --- | --- |
| 10 | Lender view on synthetic loans | Online | The file never leaves the browser, shown by a network test |
| 11 | Rule questions in four languages | Online | Every number in an answer appears in its source |
| 12 | Language-model evaluation set | Online + Kaggle | Fine-tuning is used only if it beats a good prompt |
| 13 | Securitization payouts for one real deal | Online | Matches the AbsBox engine, or hand-worked cases |
| 14 | Hedging what-if for NBFCs | Online | Option prices match QuantLib; labelled hypothetical |

ShariahBench’s January submission comes first. Sessions 1 and 2 are light enough to run alongside it.

## Fallbacks and failure tests

Each failure below becomes an automated test, and the page must still look finished when it happens.

| What is switched off | What the user sees |
| --- | --- |
| Today’s price | Last good price, with its date, or the lender’s rate that the user types |
| Every price source | Last good price with its date; after 3 days, a clear “prices are old” notice |
| Exchange-rate sources disagree by more than 1% | The price is kept, with a note that the exchange rate is disputed. Above 5%, that day is not used |
| No price at all | “No price yet. Type your lender’s rate.” |
| Daily job | Yesterday’s odds, dated |
| Cloudflare API | Calculator still works from tables already loaded |
| Workers AI, or its daily free limit | The matching rule and its RBI link |
| Modal | Last saved lender result, or a smaller run in the browser |
| Impossible input, such as 0 grams | A plain hint beside the box, with the other entries kept |
| Gold with no usable purity | A range for 18 to 22 carat |

**Always true**

- No raw error, blank panel, `NaN` or endless spinner ever reaches the screen.
- Every number shows its date, and every estimate says it is one.
- Odds appear as “about 3 in 10” beside the percentage, never as a promise.

## The saved table and the record

Built in session 7. The `tables` branch holds four files, written once a day by `daily.yml`.

| File | What it holds |
| --- | --- |
| `table.json` | For each rule set and each day from 1 to 90, the limit price at which the odds reach 1%, 1.4% and so on to 99%, as a share of the last close. No price |
| `status.json` | The last run and its reason if it failed, the last good table, missed days, facts to recheck |
| `forecasts.csv` | Model A’s odds on each day with a new price, for room of 5, 10, 15 and 20%. Never changed |
| `outcomes.csv` | What happened, added after each period ends. Doubtful prices give “left out” |

**Reading the table.** Divide the loan’s limit price by the last close, or by the lender’s typed rate, at the same purity. If today’s value is below it, the loan is already over. Otherwise read between the two nearest levels. `table.read` in Python is the reference for the website.

**A table that is one to seven days old (proposed, for session 8)**

1. Find the period by its end date, not by counting days from the table. A loan that matures on 6 February is read at 6 February.
2. Do not go past the table’s day 90. Show the real end date, such as “by 23 March”, not “in 90 days”.
3. Say “odds as of” with the forecast date. They include the days since then, so they are slightly high if the loan has not gone over.
4. After `prices_old_after`, show “prices are old”. After `no_odds_after`, show no odds, only the top-up from a typed rate.
5. If the typed rate has moved far from the last close, the 30-day average in the table is stale too. Say that the odds are less certain.

## Backtest rules set before any forecast exists

Written on 23 December 2026, in session 3, for session 6. Some days are labelled “rupee rate doubtful”.

- No loan starts on a doubtful day, is valued on one, or has a 30, 60 or 90-day window that touches one.
- No 30-day average may include a doubtful day.
- No daily move may start or end on one, and the days on either side are not joined into one move.
- The report says how many windows this removes.
- The label comes only from the rule in `prices.py`, never from looking at forecast results.
- The rule uses the Federal Reserve’s H.10 rates, which come out up to a week later. It is a check on old data, not something a lender or borrower knew that day.

## Risks and open checks

Price data rights are the biggest risk, because the product needs a daily rupee gold price and the official sources are commercial.

| Risk | Plan |
| --- | --- |
| [IBJA offers its rates as an API service](https://www.indiagoldratesapi.com/Faqs.aspx), including for gold-loan software | Read its terms before session 3 and email IBJA; never publish the raw series |
| Free history has unclear licences | Use it for private testing only; publish code and scores, not prices |
| The test prices are not Indian prices | Testing uses an estimate: the National Bank of Poland’s (NBP) gold price and rupee rate, plus import duty. It leaves out GST and local premiums. At launch the user types the lender’s rate, until an Indian source is licensed |
| NBP changed its method in November 2025 without notice that we could find | Each price is labelled before, uncertain or after. Session 6 can leave the uncertain days out and must compare both sides |
| Gold has one source only | Say it is not cross-checked. Only the exchange rate is |
| nbp.pl’s rupee rate was wrong in November and December 2021 | 33 estimates are labelled “rupee rate doubtful” and kept. The backtest leaves them out, by the rules below. A live price could have the same fault for days before we notice |
| A backtest could look ahead | Each price has a `published_on` date. A backtest may use it only from that day |
| The candidate fails to beat the baselines | This happened in session 6. Baseline A ships, and the result is in `docs/validation-report.md` |
| Lenders apply breach rules differently | Let users enter the limit and notice period from their own agreement |
| Rules change | Each fact has a recheck date; the daily job lists overdue ones |

- [ ] Session 8: model A’s 60 and 90 day odds ran 11 and 16 points too high for a loan with room for a 5% fall. Decide how to say so beside them.
- [ ] Session 8: a typed lender’s rate gives a top-up but no odds. The saved table now solves this: divide the limit price by the typed rate. See “Reading the table”.
- [ ] Session 8: approve or change the rules for a table that is one to seven days old, above.
- [ ] Session 8: the table assumes the amount owed stays the same. For a loan that grows, use its highest limit, which gives odds that are too high rather than too low.
- [ ] After merging session 7: does nbp.pl accept GitHub’s servers? Only the first run can tell.
- [x] Do NBP’s terms allow private testing? Yes, with conditions; see `SESSION_LOG.md`.
- [ ] Does IBJA allow a free, non-commercial tool to show its rate?
- [ ] Do the older rules still apply to loans sanctioned before a lender adopted the new ones? RBI’s current text is silent. For commercial banks and NBFCs the older rules were 75%, on the 30-day average of 22 carat gold.
- [ ] Has any RBI circular since 2025 restricted NBFCs from hedging gold on MCX?
- [ ] Do the auction rules read the same in the November 2025 NBFC directions? The copy checked was cut off before them.

## Prompt for session 1

Paste this into Claude Code online, in the `goldloan` environment.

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
   https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12859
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
