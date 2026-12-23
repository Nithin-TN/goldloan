# A saved table, not live simulation

**Choice.** Once a day a job works out the odds for every loan and saves them as one file of about 376 KB.
Decided in session 7.

**Why.** The website then only reads a file. It is fast, costs nothing, works when everything else is down,
and yesterday's file is still there if today's job fails. Loan details never leave the phone. One table fits
every loan, because the odds depend only on the loan's limit price as a share of the last close.

**Rejected**

- Simulating on request: slower, costs money, and fails when the server does.
- Odds on a fixed grid of prices: near the limit, a move of 0.25 per cent can change the odds from 3 to 64
  per cent. So the table holds the price for each level of odds instead.

**The cost.** The odds are up to a day old, and the table assumes the amount owed stays the same.

**What would change it.** A forecast that depends on more than the limit price. The file's form is fixed in
[contracts.md](../contracts.md).
