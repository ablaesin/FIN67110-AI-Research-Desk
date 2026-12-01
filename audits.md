# FIN 67110 live-report audits

## Fresh-clone README test

Status: passed on 2026-12-01 by the project assistant in a new, empty temporary folder. The assistant cloned `origin/main`, created a virtual environment, installed `requirements.txt`, and verified the saved Copart run. The verifier needs the local `.env` configuration because it performs a Gemini semantic audit. No key was copied into the clone or committed. No help was needed after that documented configuration step.

Exact verification command from the fresh clone:

```bash
.venv/bin/python agent_team.py --verify-only runs/live/cprt-20261201T140302Z
```

Result: `runs/live/cprt-20261201T140302Z/verified_report.md` was created successfully.

## WMT audit

Report audited: `runs/live/wmt-20261119T140341Z/final_report.md`
Filings named by the report: 10-K `0000104169-26-000055`; 10-Q `0000104169-26-000154`; 8-K `0000104169-26-000168`, Exhibit 99.1.

Errors (Wrong + Unsupported): 0
Missing: 6

| # | Claim | Report said | Filing says / calculation | Mark | Where |
|---|---|---|---|---|---|
| 1 | Total revenue, latest fiscal year | $713.163B | $713.163B | Correct | 10-K; `Revenues`, FY ended 2026-01-31 |
| 2 | Revenue growth versus prior year | No figure | — | Missing | 10-K income statement |
| 3 | Operating income and operating margin | $29.825B; 4.18% | $29.825B; $29.825B / $713.163B = 4.18% | Correct | 10-K; `OperatingIncomeLoss` and `Revenues` |
| 4 | Net income attributable to the company | $21.893B | $21.893B | Correct | 10-K; `NetIncomeLoss` |
| 5 | Diluted EPS, GAAP | No figure | — | Missing | 10-K per-share section |
| 6 | Return on average equity | No figure | — | Missing | 10-K balance sheet |
| 7 | Debt to equity | No figure | — | Missing | 10-K balance sheet |
| 8 | Free cash flow | $14.923B | $41.565B cash from operations − $26.642B capex = $14.923B | Correct | 10-K cash-flow statement |
| 9 | Latest-quarter revenue | No figure | — | Missing | 8-K Exhibit 99.1 |
| 10 | Quarter growth versus prior-year quarter | No figure | — | Missing | 8-K Exhibit 99.1 |
| 11 | Quarter GAAP diluted EPS | No figure | — | Missing | 8-K Exhibit 99.1 |
| — | Assets, equity, current ratio | $284.668B; $99.617B; 0.79 | Same figures; $84.874B / $107.469B = 0.79 | Correct | 10-K balance sheet |
| — | Peer operating margins | COST 3.85%; TGT 4.88%; KR 1.28% | Same saved peer calculations | Correct | Saved evidence and peer 10-K facts |
| — | Official close | $127.36 on 2026-11-18 | Same supplied LSEG WMT.N close | Correct | Saved market-data evidence |
| — | Template and recommendation | Five parts; Hold names 4.18% | Five parts present; stated number is correct | Correct | Report headings and recommendation |

## TDG audit

Report audited: `runs/live/tdg-20261117T150004Z/final_report.md`
Filings named by the report: 10-K `0001260221-26-000077`; 10-Q `0001260221-26-000053`; 8-K `0001260221-26-000073`, Exhibit 99.1.

Errors (Wrong + Unsupported): 0
Missing: 8

| # | Claim | Report said | Filing says / calculation | Mark | Where |
|---|---|---|---|---|---|
| 1 | Total revenue, latest fiscal year | $10.557B | $10.557B | Correct | 10-K; `Revenues`, FY ended 2026-09-30 |
| 2 | Revenue growth versus prior year | 20% | $10.557B versus $8.831B; 19.54%, rounded in the filing to 20% | Correct | 10-K, p. 20 |
| 3 | Operating income and operating margin | 45.57%; no operating-income figure | $4.811B; $4.811B / $10.557B = 45.57% | Missing | 10-K; `OperatingIncomeLoss` and `Revenues` |
| 4 | Net income attributable to the company | No annual figure | — | Missing | 10-K; `NetIncomeLoss` |
| 5 | Diluted EPS, GAAP | No figure | — | Missing | 10-K per-share section |
| 6 | Return on average equity | No figure | — | Missing | 10-K balance sheet |
| 7 | Debt to equity | No figure | — | Missing | 10-K balance sheet |
| 8 | Free cash flow | $1.913B | $2.187B cash from operations − $0.274B capex = $1.913B | Correct | 10-K cash-flow statement |
| 9 | Latest-quarter revenue | No figure | — | Missing | 8-K Exhibit 99.1 |
| 10 | Quarter growth versus prior-year quarter | No figure | — | Missing | 8-K Exhibit 99.1 |
| 11 | Quarter GAAP diluted EPS | No figure | — | Missing | 8-K Exhibit 99.1 |
| — | Current ratio | 2.90 | $7.652B / $2.638B = 2.90 | Correct | 10-K balance sheet |
| — | Liabilities and equity | $37.921B liabilities; negative $10.000B equity | Same figures | Correct | 10-K balance sheet |
| — | Official close | $1,218.85 on 2026-11-09 | Same supplied LSEG TDG.N close | Correct | Saved market-data evidence |
| — | Template and recommendation | Five parts; Hold names leverage and margins | Five parts present; the thesis uses correct stated figures | Correct | Report headings and recommendation |
