# Validation report: which model gives the odds

23 December 2026, session 6. No prices are shown here.

## In plain English

**What was tested.** Three ways of working out the odds that a gold loan goes over its limit.
Each one made a forecast on every day a price came out from January 2023, seeing only what had been
published by then. We then checked what really happened. The rule for choosing was fixed, committed
and pushed before the prices for those years were fetched, and the test was run once.

**What won: model A, the simplest.** It assumes that prices keep moving as much as they did over the
last 250 daily moves, with no trend. The more elaborate model C could ship only by clearly beating
both simple ones. It scored worse than A, so it does not ship.

| Model | Main score, lower is better | Safety check |
| --- | --- | --- |
| **A, constant volatility** | **0.0641** | passes |
| C, filtered historical simulation | 0.0707 | passes |
| B, history | 0.0763 | passes |

**How sure we are: not very.** A has the best score, but its lead over C could be chance, and there
are only about 47 separate 30-day periods. The evidence is also uneven:

- **For the loan with room for a 10 per cent fall, it is thin.** It went over on 47 of 981 dates.
  All were in 2026, from about 3 separate falls, and the two largest account for 83 per cent.
- The loan with room for a 5 per cent fall is better supported: 118 dates from about 8 falls. The
  two largest account for 36 per cent.
- 2026 supplies about three quarters of A's total error, so this is mostly a test on one wild year.

**What it means for a borrower**

- At 30 days, A's odds were reasonable. For the 5 per cent loan it said 16.5 per cent on average,
  and it happened 12.0 per cent of the time. For the 10 per cent loan: 3.1 against 4.8.
- **At 60 and 90 days, A was too cautious.** For the 5 per cent loan it said 29.5 per cent at 60
  days, when 18.3 happened, and 38.0 at 90 days, when 21.8 happened. That could worry borrowers for
  no reason, so the website should say that the longer odds have run high.
- **Low odds are not safety.** On 30 January 2026, just before the big fall, every model gave a
  loan with room for a 5 per cent fall almost no chance of going over within 30 days, and it did
  not. But it did within 60 days, when A had said 0.6 per cent, B 0.0 and C 5.4.

**What it cannot tell us**

- Whether A will be best in future, or in a different kind of market.
- What happens with real Indian prices. The test uses our estimate: nbp.pl's gold price and rupee
  rate, plus import duty. It leaves out GST and local premiums.
- What lenders did. The current valuation rules began on 1 April 2026, so earlier dates are a
  "what if". The older method is tested separately below.
- Anything about April 2013. No model had enough price history by then.
- Odds for a loan that grows. The amount owed is held fixed.

**The test was not fully blind.** Before it was run we already knew the size of daily moves before and
after November 2025, the dates and sizes of 2026's largest moves, the duty changes, that gold had
fallen a long way from its January 2026 peak, and one live forecast of 23 December 2026. No model
had been scored on these years.

## How it was done

- The rule and code were locked in commit `e4cc452`. The results were committed in `5419b68`, before
  any score was worked out. Every score below comes from
  [`backtest-results.csv`](backtest-results.csv).
- Session 6 was squashed when it was merged, so neither commit is in `main`. Both are kept under the
  tag `session-06-evidence` and in pull request #5.
- 981 forecast dates for 30 days, 961 for 60 and 940 for 90. None was left out. The 33 "rupee rate
  doubtful" prices are all from 2021, so they touch no period in the test.
- Loans have room for a fall of 5, 10, 15 or 20 per cent in the value on the forecast date.
- "Current" values gold at the lower of the 30-day average and the previous close. "Older" uses the
  average alone.
- The Brier score is the average squared gap between the odds and what happened. 0 is perfect.
- Intervals are 95 per cent, from 10,000 resamples in blocks of 63 dates. The test holds only about
  16 such blocks, so the intervals are rough and probably too narrow.
- The full rule is at the top of [`backtest.py`](../src/goldloan/backtest.py).
- Separate, plain code worked out all 23,056 outcomes again, with and without duty changes, and the
  main scores and intervals from the results file. All agreed. It checked B's odds on 4 dates.

## What the detail shows

- **C against its rule.** It scored worse than A by 0.0066 (interval: 0.0166 worse to 0.0010
  better), and better than B by 0.0056 (0.0080 worse to 0.0222 better). Both had to be entirely better.
- **A against B.** A was better by 0.0122, but the interval, 0.0033 worse to 0.0354 better, includes
  zero. This interval was worked out after the scores were seen, and decides nothing.
- **C's 60 and 90 day odds are not too low.** The worry from session 5 was the wrong way round: for
  the 5 per cent loan they were 12.4 and 17.3 points too high. In the 30-day test it was also 5.7
  points too high, over our 5-point mark, though chance could explain that.
- **C's oversized falls are rare.** On average, 1.0 per cent of its 30-day paths held a one-day fall
  larger than any real one so far, and 8.2 per cent on the worst date. It could draw one on 939 of
  the 981 dates.
- **The longer odds are probably high because the models assume no trend,** while gold mostly rose
  from 2023 to early 2026. That is our reading, not something the test shows.
- **B adapts slowly.** When it gave odds of about 0 per cent for 30 days, it happened 5.7 per cent of
  the time. In 2026 it was the worst of the three.
- **The yardstick.** For the 5 and 10 per cent loans at 30 and 60 days, A beats always giving the
  rate seen up to 2022, except for the 10 per cent loan at 30 days under the older method. At 90
  days A is about level with it for the 5 per cent loan under the current method, better for the 10
  per cent loan, and worse for both under the older one.
- **Duty.** Without duty changes, the 5 per cent loan would have gone over on 102 dates, not 118.
  A still has the best main score.
- **NBP's change of method.** B scored best before it and A after it, but 2026's falls all came
  after it, so this does not show an effect of the method. Leaving out the "method uncertain" dates
  keeps the same order: A, C, B.
- **Just before the fall.** On 30 January 2026 the latest price stood well above its 30-day average,
  so a loan valued at the average had extra room. That is why the odds were so low.

![Calibration at 30 days](calibration.png)

C's far right point holds only 22 forecasts.

## Every figure

### The decision

| Model | Main score (95% interval) | Safety check |
| --- | --- | --- |
| A, constant volatility | 0.0641 (0.0254 to 0.1096) | passes |
| B, history | 0.0763 (0.0248 to 0.1407) | passes |
| C, filtered historical simulation | 0.0707 (0.0297 to 0.1201) | passes |

| Improvement by C | Main score (95% interval) |
| --- | --- |
| Over A | -0.0066 (-0.0166 to +0.0010) |
| Over B | +0.0056 (-0.0080 to +0.0222) |

| Model | Loan | Average odds minus real frequency, points | Unsafe | Too cautious |
| --- | --- | --- | --- | --- |
| A, constant volatility | 5% | +4.4 (-2.3 to +9.9) | no | no |
| A, constant volatility | 10% | -1.7 (-5.8 to +1.5) | no | no |
| B, history | 5% | -2.8 (-12.8 to +5.5) | no | no |
| B, history | 10% | -3.4 (-9.0 to +1.0) | no | no |
| C, filtered historical simulation | 5% | +5.7 (-1.9 to +12.0) | no | yes |
| C, filtered historical simulation | 10% | -0.3 (-4.5 to +2.6) | no | no |

C qualifies: no. In line: A, constant volatility; B, history. **Ships: A, constant volatility.**

### How often it happened, and how many separate falls

| Days | Method | Loan | Went over | Without duty changes | Separate falls | In the two largest |
| --- | --- | --- | --- | --- | --- | --- |
| 30 | current | 5% | 118 of 981 (12.0%) | 102 | 8 | 36% |
| 30 | current | 10% | 47 of 981 (4.8%) | 49 | 3 | 83% |
| 30 | current | 15% | 6 of 981 (0.6%) | 6 | 1 | 100% |
| 30 | current | 20% | 0 of 981 (0.0%) | 0 | 0 | - |
| 30 | older | 5% | 74 of 981 (7.5%) | 72 | 6 | 53% |
| 30 | older | 10% | 7 of 981 (0.7%) | 7 | 1 | 100% |
| 30 | older | 15% | 0 of 981 (0.0%) | 0 | 0 | - |
| 30 | older | 20% | 0 of 981 (0.0%) | 0 | 0 | - |
| 60 | current | 5% | 176 of 961 (18.3%) | 146 | 6 | 49% |
| 60 | current | 10% | 74 of 961 (7.7%) | 93 | 3 | 86% |
| 60 | current | 15% | 25 of 961 (2.6%) | 26 | 1 | 100% |
| 60 | current | 20% | 4 of 961 (0.4%) | 4 | 1 | 100% |
| 60 | older | 5% | 98 of 961 (10.2%) | 108 | 4 | 71% |
| 60 | older | 10% | 26 of 961 (2.7%) | 34 | 2 | 100% |
| 60 | older | 15% | 9 of 961 (0.9%) | 9 | 1 | 100% |
| 60 | older | 20% | 0 of 961 (0.0%) | 0 | 0 | - |
| 90 | current | 5% | 205 of 940 (21.8%) | 154 | 6 | 56% |
| 90 | current | 10% | 64 of 940 (6.8%) | 97 | 3 | 81% |
| 90 | current | 15% | 24 of 940 (2.6%) | 28 | 1 | 100% |
| 90 | current | 20% | 20 of 940 (2.1%) | 20 | 1 | 100% |
| 90 | older | 5% | 88 of 940 (9.4%) | 113 | 4 | 68% |
| 90 | older | 10% | 22 of 940 (2.3%) | 56 | 2 | 100% |
| 90 | older | 15% | 16 of 940 (1.7%) | 16 | 1 | 100% |
| 90 | older | 20% | 0 of 940 (0.0%) | 0 | 0 | - |

### Every Brier score

| Days | Method | Loan | A, constant volatility | B, history | C, filtered historical simulation | Yardstick |
| --- | --- | --- | --- | --- | --- | --- |
| 30 | current | 5% | 0.0878 (0.0394 to 0.1434) | 0.1061 (0.0389 to 0.1862) | 0.0992 (0.0476 to 0.1590) | 0.1059 (always 11.4%) |
| 30 | current | 10% | 0.0403 (0.0038 to 0.0858) | 0.0464 (0.0031 to 0.1008) | 0.0422 (0.0044 to 0.0894) | 0.0471 (always 1.0%) |
| 30 | current | 15% | 0.0058 (0.0000 to 0.0174) | 0.0061 (0.0000 to 0.0182) | 0.0070 (0.0001 to 0.0196) | 0.0061 (always 0.0%) |
| 30 | current | 20% | 0.0000 (0.0000 to 0.0000) | 0.0000 (0.0000 to 0.0000) | 0.0001 (0.0000 to 0.0004) | 0.0000 (always 0.0%) |
| 30 | older | 5% | 0.0459 (0.0135 to 0.0864) | 0.0554 (0.0130 to 0.1124) | 0.0496 (0.0151 to 0.0951) | 0.0705 (always 4.8%) |
| 30 | older | 10% | 0.0088 (0.0002 to 0.0229) | 0.0089 (0.0000 to 0.0250) | 0.0096 (0.0003 to 0.0246) | 0.0071 (always 0.0%) |
| 30 | older | 15% | 0.0003 (0.0000 to 0.0008) | 0.0001 (0.0000 to 0.0003) | 0.0005 (0.0000 to 0.0014) | 0.0000 (always 0.0%) |
| 30 | older | 20% | 0.0000 (0.0000 to 0.0000) | 0.0000 (0.0000 to 0.0000) | 0.0001 (0.0000 to 0.0001) | 0.0000 (always 0.0%) |
| 60 | current | 5% | 0.1385 (0.0929 to 0.1908) | 0.1515 (0.0814 to 0.2311) | 0.1407 (0.0969 to 0.1891) | 0.1523 (always 23.5%) |
| 60 | current | 10% | 0.0516 (0.0106 to 0.1041) | 0.0721 (0.0105 to 0.1549) | 0.0579 (0.0149 to 0.1127) | 0.0735 (always 2.7%) |
| 60 | current | 15% | 0.0209 (0.0004 to 0.0596) | 0.0255 (0.0000 to 0.0766) | 0.0291 (0.0020 to 0.0762) | 0.0260 (always 0.0%) |
| 60 | current | 20% | 0.0040 (0.0000 to 0.0118) | 0.0042 (0.0000 to 0.0125) | 0.0056 (0.0002 to 0.0146) | 0.0042 (always 0.0%) |
| 60 | older | 5% | 0.0772 (0.0400 to 0.1216) | 0.0841 (0.0311 to 0.1488) | 0.0818 (0.0443 to 0.1262) | 0.0936 (always 14.7%) |
| 60 | older | 10% | 0.0249 (0.0035 to 0.0580) | 0.0281 (0.0009 to 0.0783) | 0.0322 (0.0056 to 0.0719) | 0.0266 (always 0.9%) |
| 60 | older | 15% | 0.0096 (0.0003 to 0.0266) | 0.0096 (0.0000 to 0.0285) | 0.0120 (0.0006 to 0.0315) | 0.0094 (always 0.0%) |
| 60 | older | 20% | 0.0002 (0.0000 to 0.0005) | 0.0000 (0.0000 to 0.0000) | 0.0008 (0.0000 to 0.0021) | 0.0000 (always 0.0%) |
| 90 | current | 5% | 0.1774 (0.1409 to 0.2215) | 0.1841 (0.1134 to 0.2648) | 0.1759 (0.1394 to 0.2181) | 0.1785 (always 30.7%) |
| 90 | current | 10% | 0.0545 (0.0147 to 0.1017) | 0.0640 (0.0120 to 0.1332) | 0.0636 (0.0242 to 0.1110) | 0.0635 (always 6.4%) |
| 90 | current | 15% | 0.0218 (0.0011 to 0.0566) | 0.0248 (0.0001 to 0.0741) | 0.0337 (0.0052 to 0.0753) | 0.0251 (always 1.2%) |
| 90 | current | 20% | 0.0180 (0.0001 to 0.0527) | 0.0213 (0.0000 to 0.0638) | 0.0236 (0.0011 to 0.0628) | 0.0213 (always 0.0%) |
| 90 | older | 5% | 0.1062 (0.0717 to 0.1479) | 0.0963 (0.0480 to 0.1561) | 0.1121 (0.0768 to 0.1536) | 0.1016 (always 22.3%) |
| 90 | older | 10% | 0.0297 (0.0064 to 0.0590) | 0.0255 (0.0021 to 0.0670) | 0.0402 (0.0129 to 0.0742) | 0.0234 (always 4.7%) |
| 90 | older | 15% | 0.0158 (0.0003 to 0.0411) | 0.0172 (0.0000 to 0.0513) | 0.0216 (0.0024 to 0.0506) | 0.0170 (always 0.0%) |
| 90 | older | 20% | 0.0008 (0.0000 to 0.0019) | 0.0000 (0.0000 to 0.0000) | 0.0026 (0.0001 to 0.0065) | 0.0000 (always 0.0%) |

### Every Brier score, had the duty not changed

| Days | Method | Loan | A, constant volatility | B, history | C, filtered historical simulation |
| --- | --- | --- | --- | --- | --- |
| 30 | current | 5% | 0.0704 (0.0281 to 0.1220) | 0.0922 (0.0267 to 0.1733) | 0.0822 (0.0364 to 0.1372) |
| 30 | current | 10% | 0.0419 (0.0038 to 0.0888) | 0.0484 (0.0031 to 0.1038) | 0.0435 (0.0045 to 0.0916) |
| 30 | current | 15% | 0.0058 (0.0000 to 0.0174) | 0.0061 (0.0000 to 0.0182) | 0.0070 (0.0001 to 0.0196) |
| 30 | current | 20% | 0.0000 (0.0000 to 0.0000) | 0.0000 (0.0000 to 0.0000) | 0.0001 (0.0000 to 0.0004) |
| 30 | older | 5% | 0.0438 (0.0123 to 0.0841) | 0.0534 (0.0120 to 0.1098) | 0.0476 (0.0138 to 0.0927) |
| 30 | older | 10% | 0.0088 (0.0002 to 0.0229) | 0.0089 (0.0000 to 0.0250) | 0.0096 (0.0003 to 0.0246) |
| 30 | older | 15% | 0.0003 (0.0000 to 0.0008) | 0.0001 (0.0000 to 0.0003) | 0.0005 (0.0000 to 0.0014) |
| 30 | older | 20% | 0.0000 (0.0000 to 0.0000) | 0.0000 (0.0000 to 0.0000) | 0.0001 (0.0000 to 0.0001) |
| 60 | current | 5% | 0.1152 (0.0791 to 0.1580) | 0.1369 (0.0642 to 0.2258) | 0.1192 (0.0865 to 0.1559) |
| 60 | current | 10% | 0.0603 (0.0108 to 0.1227) | 0.0908 (0.0108 to 0.1906) | 0.0623 (0.0152 to 0.1205) |
| 60 | current | 15% | 0.0217 (0.0005 to 0.0606) | 0.0266 (0.0000 to 0.0786) | 0.0299 (0.0022 to 0.0769) |
| 60 | current | 20% | 0.0040 (0.0000 to 0.0118) | 0.0042 (0.0000 to 0.0125) | 0.0056 (0.0002 to 0.0146) |
| 60 | older | 5% | 0.0785 (0.0384 to 0.1284) | 0.0921 (0.0290 to 0.1713) | 0.0819 (0.0431 to 0.1292) |
| 60 | older | 10% | 0.0308 (0.0035 to 0.0671) | 0.0363 (0.0009 to 0.0877) | 0.0371 (0.0057 to 0.0794) |
| 60 | older | 15% | 0.0096 (0.0003 to 0.0266) | 0.0096 (0.0000 to 0.0285) | 0.0120 (0.0006 to 0.0315) |
| 60 | older | 20% | 0.0002 (0.0000 to 0.0005) | 0.0000 (0.0000 to 0.0000) | 0.0008 (0.0000 to 0.0021) |
| 90 | current | 5% | 0.1521 (0.1244 to 0.1840) | 0.1622 (0.0951 to 0.2442) | 0.1570 (0.1271 to 0.1927) |
| 90 | current | 10% | 0.0623 (0.0147 to 0.1196) | 0.0955 (0.0120 to 0.2065) | 0.0625 (0.0242 to 0.1085) |
| 90 | current | 15% | 0.0245 (0.0012 to 0.0597) | 0.0289 (0.0002 to 0.0794) | 0.0354 (0.0053 to 0.0776) |
| 90 | current | 20% | 0.0180 (0.0001 to 0.0527) | 0.0213 (0.0000 to 0.0638) | 0.0236 (0.0011 to 0.0628) |
| 90 | older | 5% | 0.1040 (0.0703 to 0.1458) | 0.1089 (0.0458 to 0.1931) | 0.1068 (0.0751 to 0.1435) |
| 90 | older | 10% | 0.0406 (0.0063 to 0.0836) | 0.0525 (0.0022 to 0.1183) | 0.0452 (0.0128 to 0.0856) |
| 90 | older | 15% | 0.0158 (0.0003 to 0.0411) | 0.0172 (0.0000 to 0.0513) | 0.0216 (0.0024 to 0.0506) |
| 90 | older | 20% | 0.0008 (0.0000 to 0.0019) | 0.0000 (0.0000 to 0.0000) | 0.0026 (0.0001 to 0.0065) |

### Average odds minus how often it happened, in points

| Days | Method | Loan | Happened | A, constant volatility | B, history | C, filtered historical simulation |
| --- | --- | --- | --- | --- | --- | --- |
| 30 | current | 5% | 12.0% | +4.4 (-2.3 to +9.9) | -2.8 (-12.8 to +5.5) | +5.7 (-1.9 to +12.0) |
| 30 | current | 10% | 4.8% | -1.7 (-5.8 to +1.5) | -3.4 (-9.0 to +1.0) | -0.3 (-4.5 to +2.6) |
| 30 | current | 15% | 0.6% | -0.1 (-1.2 to +0.7) | -0.6 (-1.8 to +0.1) | +0.7 (-1.0 to +2.3) |
| 30 | current | 20% | 0.0% | +0.1 (+0.0 to +0.1) | +0.0 (+0.0 to +0.0) | +0.4 (+0.1 to +0.9) |
| 30 | older | 5% | 7.5% | +0.2 (-4.6 to +3.4) | -2.3 (-8.7 to +2.2) | +0.9 (-4.5 to +4.5) |
| 30 | older | 10% | 0.7% | +0.5 (-0.8 to +1.8) | -0.2 (-1.7 to +0.8) | +0.8 (-0.9 to +2.7) |
| 30 | older | 15% | 0.0% | +0.2 (+0.0 to +0.4) | +0.0 (+0.0 to +0.1) | +0.3 (+0.0 to +0.8) |
| 30 | older | 20% | 0.0% | +0.0 (+0.0 to +0.0) | +0.0 (+0.0 to +0.0) | +0.1 (+0.0 to +0.2) |
| 60 | current | 5% | 18.3% | +11.2 (+1.3 to +19.8) | +0.2 (-12.8 to +11.5) | +12.4 (+2.7 to +21.0) |
| 60 | current | 10% | 7.7% | +0.8 (-5.1 to +5.4) | -4.9 (-13.8 to +1.7) | +3.2 (-3.6 to +8.1) |
| 60 | current | 15% | 2.6% | -0.2 (-4.9 to +3.1) | -2.3 (-7.5 to +0.3) | +1.4 (-4.5 to +6.4) |
| 60 | current | 20% | 0.4% | +0.2 (-0.5 to +0.9) | -0.4 (-1.2 to +0.0) | +1.2 (-0.4 to +3.1) |
| 60 | older | 5% | 10.2% | +8.7 (+2.6 to +13.5) | +1.2 (-7.3 to +8.1) | +9.9 (+3.4 to +15.1) |
| 60 | older | 10% | 2.7% | +2.2 (-2.5 to +6.2) | -1.2 (-6.6 to +1.8) | +3.6 (-2.0 to +8.8) |
| 60 | older | 15% | 0.9% | +0.4 (-1.5 to +2.0) | -0.8 (-2.7 to +0.3) | +1.2 (-1.4 to +3.8) |
| 60 | older | 20% | 0.0% | +0.3 (+0.0 to +0.7) | +0.0 (+0.0 to +0.0) | +0.8 (+0.1 to +1.8) |
| 90 | current | 5% | 21.8% | +16.1 (+2.9 to +27.3) | +3.8 (-11.9 to +17.6) | +17.3 (+4.9 to +28.2) |
| 90 | current | 10% | 6.8% | +7.1 (+2.2 to +10.9) | -1.6 (-9.4 to +4.4) | +9.9 (+4.6 to +14.4) |
| 90 | current | 15% | 2.6% | +2.0 (-2.6 to +5.9) | -1.5 (-6.6 to +1.1) | +4.5 (-1.6 to +10.4) |
| 90 | current | 20% | 2.1% | -0.6 (-4.7 to +2.0) | -2.1 (-6.4 to +0.0) | +1.0 (-4.0 to +5.3) |
| 90 | older | 5% | 9.4% | +17.8 (+12.4 to +22.6) | +7.9 (-0.4 to +15.0) | +19.1 (+13.4 to +24.1) |
| 90 | older | 10% | 2.3% | +6.7 (+2.2 to +11.2) | +0.5 (-4.2 to +3.3) | +8.8 (+3.2 to +14.7) |
| 90 | older | 15% | 1.7% | +1.1 (-2.3 to +4.1) | -1.4 (-4.9 to +0.4) | +2.8 (-1.6 to +7.1) |
| 90 | older | 20% | 0.0% | +0.9 (+0.1 to +1.9) | +0.0 (+0.0 to +0.0) | +1.9 (+0.4 to +4.0) |

### Calibration, current method, 5 and 10 per cent loans together

| Days | Model | Odds given | Forecasts | Average odds | Happened |
| --- | --- | --- | --- | --- | --- |
| 30 | A, constant volatility | about 0% | 1011 | 1.0% | 1.5% |
| 30 | A, constant volatility | about 10% | 441 | 10.5% | 9.3% |
| 30 | A, constant volatility | about 20% | 319 | 17.8% | 10.0% |
| 30 | A, constant volatility | about 30% | 42 | 27.5% | 16.7% |
| 30 | A, constant volatility | about 40% | 51 | 41.6% | 37.3% |
| 30 | A, constant volatility | about 50% | 98 | 46.4% | 52.0% |
| 30 | B, history | about 0% | 1309 | 1.7% | 5.7% |
| 30 | B, history | about 10% | 499 | 11.4% | 17.2% |
| 30 | B, history | about 20% | 154 | 15.8% | 2.6% |
| 30 | C, filtered historical simulation | about 0% | 947 | 1.5% | 0.8% |
| 30 | C, filtered historical simulation | about 10% | 459 | 9.3% | 8.5% |
| 30 | C, filtered historical simulation | about 20% | 279 | 19.2% | 10.4% |
| 30 | C, filtered historical simulation | about 30% | 104 | 30.6% | 31.7% |
| 30 | C, filtered historical simulation | about 40% | 106 | 38.9% | 35.8% |
| 30 | C, filtered historical simulation | about 50% | 45 | 48.3% | 37.8% |
| 30 | C, filtered historical simulation | about 60% | 22 | 58.7% | 4.5% |
| 60 | A, constant volatility | about 0% | 557 | 2.5% | 0.5% |
| 60 | A, constant volatility | about 10% | 405 | 8.6% | 2.2% |
| 60 | A, constant volatility | about 20% | 237 | 19.7% | 15.2% |
| 60 | A, constant volatility | about 30% | 479 | 30.7% | 20.5% |
| 60 | A, constant volatility | about 40% | 104 | 40.3% | 19.2% |
| 60 | A, constant volatility | about 50% | 20 | 50.0% | 45.0% |
| 60 | A, constant volatility | about 60% | 120 | 59.7% | 62.5% |
| 60 | B, history | about 0% | 1016 | 2.7% | 5.3% |
| 60 | B, history | about 10% | 336 | 9.1% | 20.8% |
| 60 | B, history | about 20% | 169 | 20.2% | 17.8% |
| 60 | B, history | about 30% | 401 | 28.0% | 23.9% |
| 60 | C, filtered historical simulation | about 0% | 437 | 2.4% | 0.0% |
| 60 | C, filtered historical simulation | about 10% | 482 | 9.1% | 2.1% |
| 60 | C, filtered historical simulation | about 20% | 328 | 20.3% | 16.5% |
| 60 | C, filtered historical simulation | about 30% | 273 | 30.3% | 15.4% |
| 60 | C, filtered historical simulation | about 40% | 172 | 38.8% | 20.9% |
| 60 | C, filtered historical simulation | about 50% | 123 | 50.6% | 42.3% |
| 60 | C, filtered historical simulation | about 60% | 74 | 59.2% | 50.0% |
| 60 | C, filtered historical simulation | about 70% | 33 | 69.1% | 57.6% |
| 90 | A, constant volatility | about 0% | 165 | 3.0% | 0.6% |
| 90 | A, constant volatility | about 10% | 581 | 9.6% | 1.0% |
| 90 | A, constant volatility | about 20% | 236 | 19.6% | 7.6% |
| 90 | A, constant volatility | about 30% | 214 | 29.8% | 20.1% |
| 90 | A, constant volatility | about 40% | 463 | 40.5% | 20.7% |
| 90 | A, constant volatility | about 50% | 106 | 50.0% | 29.2% |
| 90 | A, constant volatility | about 60% | 36 | 62.0% | 83.3% |
| 90 | A, constant volatility | about 70% | 79 | 67.4% | 55.7% |
| 90 | B, history | about 0% | 457 | 3.1% | 7.9% |
| 90 | B, history | about 10% | 686 | 7.9% | 10.9% |
| 90 | B, history | about 20% | 216 | 19.2% | 16.2% |
| 90 | B, history | about 30% | 278 | 31.6% | 29.5% |
| 90 | B, history | about 40% | 243 | 37.9% | 16.9% |
| 90 | C, filtered historical simulation | about 0% | 179 | 3.4% | 0.0% |
| 90 | C, filtered historical simulation | about 10% | 449 | 9.8% | 2.0% |
| 90 | C, filtered historical simulation | about 20% | 320 | 19.3% | 4.1% |
| 90 | C, filtered historical simulation | about 30% | 275 | 30.4% | 16.7% |
| 90 | C, filtered historical simulation | about 40% | 279 | 40.3% | 19.7% |
| 90 | C, filtered historical simulation | about 50% | 177 | 48.7% | 26.0% |
| 90 | C, filtered historical simulation | about 60% | 115 | 60.4% | 36.5% |
| 90 | C, filtered historical simulation | about 70% | 66 | 68.6% | 69.7% |
| 90 | C, filtered historical simulation | about 80% | 20 | 76.6% | 60.0% |

### Main score by period, 30 days (no intervals: too few separate periods)

| Method | Forecast dates | Count | 5% loan went over | 10% loan went over | A, constant volatility | B, history | C, filtered historical simulation |
| --- | --- | --- | --- | --- | --- | --- | --- |
| current | All dates | 981 | 12.0% | 4.8% | 0.0641 | 0.0763 | 0.0707 |
| current | 2023 | 251 | 1.2% | 0.0% | 0.0131 | 0.0122 | 0.0119 |
| current | 2024 | 252 | 8.3% | 0.0% | 0.0416 | 0.0412 | 0.0434 |
| current | 2025 | 251 | 0.0% | 0.0% | 0.0106 | 0.0032 | 0.0205 |
| current | 2026 | 227 | 41.4% | 20.7% | 0.2046 | 0.2670 | 0.2214 |
| current | Before NBP's change | 696 | 3.4% | 0.0% | 0.0225 | 0.0202 | 0.0255 |
| current | Across it | 27 | 0.0% | 0.0% | 0.0183 | 0.0042 | 0.0292 |
| current | After it | 258 | 36.4% | 18.2% | 0.1811 | 0.2351 | 0.1970 |
| current | January to March 2026 | 62 | 33.9% | 30.6% | 0.2470 | 0.3000 | 0.2230 |
| current | Without "method uncertain" | 933 | 12.6% | 5.0% | 0.0666 | 0.0800 | 0.0730 |
| older | All dates | 981 | 7.5% | 0.7% | 0.0273 | 0.0321 | 0.0296 |
| older | 2023 | 251 | 0.0% | 0.0% | 0.0022 | 0.0017 | 0.0017 |
| older | 2024 | 252 | 1.2% | 0.0% | 0.0136 | 0.0124 | 0.0138 |
| older | 2025 | 251 | 0.0% | 0.0% | 0.0013 | 0.0003 | 0.0029 |
| older | 2026 | 227 | 31.3% | 3.1% | 0.0992 | 0.1228 | 0.1073 |
| older | Before NBP's change | 696 | 0.4% | 0.0% | 0.0060 | 0.0052 | 0.0064 |
| older | Across it | 27 | 0.0% | 0.0% | 0.0041 | 0.0008 | 0.0068 |
| older | After it | 258 | 27.5% | 2.7% | 0.0873 | 0.1080 | 0.0945 |
| older | January to March 2026 | 62 | 21.0% | 0.0% | 0.0709 | 0.0785 | 0.0710 |
| older | Without "method uncertain" | 933 | 7.9% | 0.8% | 0.0286 | 0.0337 | 0.0309 |

### What each model said on 2026-01-30, just before the fall

| Days | Method | Loan | A, constant volatility | B, history | C, filtered historical simulation | Went over |
| --- | --- | --- | --- | --- | --- | --- |
| 30 | current | 5% | 0.0% | 0.0% | 1.0% | no |
| 30 | current | 10% | 0.0% | 0.0% | 0.4% | no |
| 30 | current | 15% | 0.0% | 0.0% | 0.1% | no |
| 30 | current | 20% | 0.0% | 0.0% | 0.0% | no |
| 30 | older | 5% | 0.0% | 0.0% | 0.1% | no |
| 30 | older | 10% | 0.0% | 0.0% | 0.0% | no |
| 30 | older | 15% | 0.0% | 0.0% | 0.0% | no |
| 30 | older | 20% | 0.0% | 0.0% | 0.0% | no |
| 60 | current | 5% | 0.6% | 0.0% | 5.4% | yes |
| 60 | current | 10% | 0.1% | 0.0% | 2.0% | no |
| 60 | current | 15% | 0.0% | 0.0% | 0.7% | no |
| 60 | current | 20% | 0.0% | 0.0% | 0.2% | no |
| 60 | older | 5% | 0.1% | 0.0% | 1.5% | no |
| 60 | older | 10% | 0.0% | 0.0% | 0.5% | no |
| 60 | older | 15% | 0.0% | 0.0% | 0.1% | no |
| 60 | older | 20% | 0.0% | 0.0% | 0.0% | no |
| 90 | current | 5% | 2.8% | 0.1% | 11.8% | yes |
| 90 | current | 10% | 0.6% | 0.0% | 5.5% | no |
| 90 | current | 15% | 0.1% | 0.0% | 2.3% | no |
| 90 | current | 20% | 0.0% | 0.0% | 0.9% | no |
| 90 | older | 5% | 0.8% | 0.0% | 5.4% | no |
| 90 | older | 10% | 0.1% | 0.0% | 2.2% | no |
| 90 | older | 15% | 0.0% | 0.0% | 0.8% | no |
| 90 | older | 20% | 0.0% | 0.0% | 0.3% | no |

### How often model C draws a one-day fall larger than any real one so far

|  | Average | Highest |
| --- | --- | --- |
| Of single draws | 0.050% | 0.401% |
| Of 30-day paths, at least one | 1.0% | 8.2% |

It could draw one on 939 of 981 forecast dates.
