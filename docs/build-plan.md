# Gold-loan risk product: build plan

Dec 23, 2026 · @Nithin  Talapaka

## Decision

Build a tool that tells an Indian gold-loan borrower how much they may have to top up, and how likely that is, over the next 30, 60 and 90 days. Then give lenders the same forecast across a whole loan book.

|  | At launch (called version 1 below) | After launch (version 2) |
| --- | --- | --- |
| Borrower | Top-up needed today, likely top-up later, rights before auction, questions answered in English | A second country and other languages, each tested on its own |
| Lender | None | Expected breaches by week, cash needed, cost of delaying auctions |
| Research | Public backtest and validation report, language-model evaluation | Securitization payouts, hedging what-if |
| Running cost | About $0 to $1 a month | About $2 to $12 a month |

Three things are out of scope: predicting where gold is heading, predicting which borrower will default, and advising anyone to trade options. The first is not credible, the second needs private lender data, and the third is regulated advice.

## Findings that shape the design

Many loans taken near the January peak are already past their limit, so the main output must be the top-up amount, not only the odds of a breach.

| Finding | What the product does |
| --- | --- |
| Gold fell from ₹1,75,340 to ₹1,25,090 per 10 g between 29 January and 21 December ([IBJA figures, reported](https://bhaskarlive.in/business/after-a-lacklustre-2026-will-gold-shine-next-year-2181378)). A 75% loan from the peak is now at about 105%, before interest. | Shows the top-up needed now, and the chance it will still be enough later |
| RBI first said that loans sanctioned before a lender adopted the new rules stay under the older ones (RBI/2025-26/47 of 6 June 2025, paragraph 4). Its current directions no longer say so. | Asks for the loan date. For loans sanctioned before 1 April 2026, calculates both rule sets and labels the older one “if your lender still applies the older limit”, never as RBI’s requirement |
| Gold is valued at the lower of the 30-day average and the previous close (RBI/2025-26/47 of 6 June 2025, paragraph 17). When prices fall, the previous close applies at once. | Computes both every day; never smooths a fall |
| RBI sets no fixed procedure for a breach. Lenders must have their own policy. (RBI/2025-26/47 of 6 June 2025, paragraph 8) | Cure time is a user setting, never a stated fact |
| Lenders may delay auctions by up to two months, but there is no formal order ([Business Today, 23 December](https://www.businesstoday.in/personal-finance/story/missed-your-gold-loan-repayment-nbfcs-may-give-borrowers-two-extra-months-before-auction-report-575211-2026-12-23)) | Makes the 60-day delay the central lender scenario |
| Tamil Nadu, Telangana and Odisha have nearly 71% of public-sector banks’ margin calls ([Business Today](https://businesstoday.in/personal-finance/story/bt-explainer-why-timely-gold-loan-repayments-may-not-save-your-pledged-jewellery-from-auction-575247-2026-12-23)) | When languages are added after launch, Telugu and Tamil come before Hindi |
| Banks may not take their own commodity-derivative positions; NBFCs were not explicitly barred when [Dvara Research](https://dvararesearch.com/de-risking-lenders-safeguarding-borrowers-a-case-for-commodity-derivatives/) reviewed it | Hedging is a labelled what-if, modelled for NBFCs |
| Calculators already give the breach price ([example](https://bankcreds.com/emi-calculator/gold-loan-auction-risk-calculator/)) | Competes on tested probabilities and an open accuracy record |

## Architecture

Every visitor sees a saved result first, and anything slower only improves it.

*Diagram: The browser depends only on Cloudflare, so other failures stay hidden (system parts and what each depends on)*

+ Borrower or lender, in the browser · The calculator and the lender file run here, so both work with no server
+ Cloudflare, always on
  + Saved tables · Odds, prices and rule text · Last good copy, always dated
  + Small API · Rate limits, cache, checks · Never runs a simulation
  + Answers · Finds the rule, explains it · Falls back to the rule text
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
| Fine-tuning, only if session 13 shows that prompting is not enough | Kaggle | Online sessions list no GPU |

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

Each session does one job, and the next one starts only when its gate passes. The order puts proof before polish: the questions exist before the search, the search is scored before Qwen uses it, and Qwen is tested before anyone sees it.

Sessions 1 to 7 are done: the skeleton, the RBI rules, prices, loan maths, the forecast, its test (baseline A ships) and the daily job. `SESSION_LOG.md` has the details.

| # | Session | Gate |
| --- | --- | --- |
| 8 | Foundation and open source | A bad change cannot reach main; a backup restores |
| 9A | Borrower questions for tuning, a country and a type for every source, and the list of gaps | About 100 labelled questions that pass every check |
| 9B | New facts for the gaps, then the locked questions | About 100 locked questions, kept outside the repository until session 10 has scored them once |
| 10 | Search, compared and scored; then a small comparison with ChatGPT, Gemini and Claude, about 20 questions | Right rule in the top five for 9 in 10 locked questions |
| 11 | Rule updates, from RBI change to correct answer | A replayed change is noticed in a day, with no mixed answer |
| 12 | Qwen answer service | Code checks every number and citation |
| 13 | Testing Qwen, also against ChatGPT, Claude and Gemini | No invented number; attacks change nothing |
| 14 | Calculator in TypeScript | Same as Python on 10,000 random loans |
| 15 | Borrower page | Works on a cheap phone, by keyboard and screen reader |
| 16 | Seamless fallback for questions | Any part off: a useful reply within 5 seconds |
| 17 | Test site on Cloudflare, with monitoring | Deploys and rolls back; spending cannot pass the cap |
| 18 | Break the whole system on purpose | Every failure leaves a finished-looking page |
| 19 | Real users and launch | 8 of 10 borrowers understand it without help |

After launch: a second country, other languages, the lender view, securitization, hedging.

**Sessions 12, 15 and 16:** show each RBI rule by document title and paragraph, with no link to the RBI’s pages unless the RBI gives written permission. See [the decision](decisions/07-no-rbi-links.md).

**Session 10, the small comparison.** If ours is not better on questions that turn on the lender, the date or a
popular page that differs from the RBI's text, stop and rethink before building on Qwen. The full comparison
stays in session 13.

**Session 16, the order of fallbacks.** Every step obeys the country, lender, date and “under review”. An
outdated answer is never a fallback.

1. At once, on the phone, from a saved file that works offline: an answer a person approved, or the matching rule
   with its title, paragraph and date.
2. A question about an amount or the odds goes to the calculator, never to a language model.
3. An unclear question gets one short question back, with choices to tap.
4. A saved answer that passed its checks and was made from the current rules.
5. Qwen, shown only if it passes its checks within 5 seconds.
6. A backup model, under the same checks.
7. If steps 4 to 6 fail, what step 1 showed simply stays. Nothing flickers or says “error”.
8. If nothing matches: “We don't have a checked answer to this”, the closest topics, and a ready-written question
   the borrower can send to their lender.

**In every session**, try the feature the way a borrower would, not only the way the code expects.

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
| Workers AI, or its daily free limit | What the first step of session 16 showed: an approved answer or the matching rule, with its title, paragraph and date |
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
| Free history has unclear licences | Use nbp.pl, whose terms allow reuse with conditions. Publish code, scores and odds, never prices |
| The test prices are not Indian prices | We use an estimate for testing and learning, not a market price: the gold price and rupee rate of nbp.pl (NBP below), plus import duty. It leaves out GST and local premiums. At launch the user types the lender’s rate, until an Indian source is licensed |
| NBP changed its method in November 2025 without notice that we could find | Each price is labelled before, uncertain or after. Session 6 can leave the uncertain days out and must compare both sides |
| Gold has one source only | Say it is not cross-checked. Only the exchange rate is |
| nbp.pl’s rupee rate was wrong in November and December 2021 | 33 estimates are labelled “rupee rate doubtful” and kept. The backtest leaves them out, by the rules below. A live price could have the same fault for days before we notice |
| A backtest could look ahead | Each price has a `published_on` date. A backtest may use it only from that day |
| The candidate fails to beat the baselines | This happened in session 6. Baseline A ships, and the result is in `docs/validation-report.md` |
| Lenders apply breach rules differently | Let users enter the limit and notice period from their own agreement |
| Rules change | Each fact has a recheck date; the daily job lists overdue ones |

- [ ] Session 15: model A’s 60 and 90 day odds ran 11 and 16 points too high for a loan with room for a 5% fall. Decide how to say so beside them.
- [ ] Session 14: a typed lender’s rate gives a top-up but no odds. The saved table now solves this: divide the limit price by the typed rate. See “Reading the table”.
- [ ] Session 14: approve or change the rules for a table that is one to seven days old, above. That section still says session 8, the number the page had before the plan changed.
- [ ] Session 14: the table assumes the amount owed stays the same. For a loan that grows, use its highest limit, which gives odds that are too high rather than too low.
- [x] Does nbp.pl accept GitHub’s servers? Yes, in the first run on 23 December 2026.
- [x] Do nbp.pl’s terms allow our use? Yes, with conditions, and with no limit to private or non-commercial use, as the user read them; see `SESSION_LOG.md`.
- [ ] Does IBJA allow a free, non-commercial tool to show its rate?
- [ ] Do the older rules still apply to loans sanctioned before a lender adopted the new ones? RBI’s current text is silent. For commercial banks and NBFCs the older rules were 75%, on the 30-day average of 22 carat gold.
- [ ] Has any RBI circular since 2025 restricted NBFCs from hedging gold on MCX?
- [ ] Do the auction rules read the same in the November 2025 NBFC directions? The copy checked was cut off before them.
