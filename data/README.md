# data/

Raw gold prices live here, on your machine only. Everything in this folder except this file is
gitignored, because the price sources have unclear licences. Publish code and scores, never the
price series.

`uv run goldloan prices fetch` writes one file, `prices.parquet`. Each row is one raw number:

| Column | Meaning |
| --- | --- |
| `series` | `gold` (zloty per gram), `rupee` and `dollar` (zloty for one), `h10` (rupees per dollar) |
| `day` | The day the source gave |
| `amount` | The number, as the source gave it |
| `source` | NBP, or Federal Reserve H.10 |
| `fetched_on` | The day we fetched it |
| `response_hash` | SHA-256 of the response it came in |

Fetching again adds only new days. If a fetch from NBP fails, the file stays as it was. Rupee
estimates are not stored; they are worked out when read.

Sources: [Narodowy Bank Polski](https://api.nbp.pl/en.html) (NBP), and the exchange rate of the
[Board of Governors of the Federal Reserve System](https://www.federalreserve.gov/releases/h10/hist/dat00_in.htm),
used only as a check.
