# FIN 67110 live-report audits

## Fresh-clone README test

Status: performed on 2026-12-01 by Brody Oliver, a teammate who did not write the README, in a new, empty temporary folder. Brody cloned `origin/main`, created a virtual environment, installed `requirements.txt`, generated a new company report, and verified the saved Copart run. The verifier needs the local `.env` configuration because it performs a Gemini semantic audit. No key was copied into the clone or committed.

Assistance needed: **none.** Brody independently completed the fresh-clone test without assistance.

Exact verification command from the fresh clone:

```bash
.venv/bin/python agent_team.py --verify-only runs/live/cprt-20261201T140302Z
```

Results: Brody independently generated a new company report and
`runs/live/cprt-20261201T140302Z/verified_report.md` was created successfully. The retained
fresh-clone record does not identify the new-report ticker or reproduce its full-run command.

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

## CPRT audit — 11 core claims completed

Report selected: `runs/live/cprt-20261201T140302Z/final_report.md`, the original Week 7
qualifying report committed in `416c231` within 24 hours of 8-K `0001193125-26-482831` being
accepted. Filings named by the report: 10-K `0001193125-26-405731`; 10-Q
`0001193125-26-245578`; 8-K `0001193125-26-482831`, Exhibit 99.1.

This is the second required audit packet. The student-confirmed marks below cover the course's
11 core claims. They assess both the accuracy of a number that the report stated and whether the
report covered a required claim. They do not alter the original report.

Reported-claim accuracy: 8 Correct; 0 Wrong; 0 Unsupported.

Required-claim coverage: 8 of 11 claims reported correctly; 3 required claims Missing.

Errors (Wrong + Unsupported): 0
Missing: 3

Additional audit checks outside the 11 core claims: 6 Correct; 2 Unsupported. These checks are
reported separately from the core-claim counts.

| # | Claim | Report said | Filing check to complete | Mark | Where / student notes |
|---|---|---|---|---|---|
| 1 | Total revenue, latest fiscal year | $4.666B | 10-K `RevenueFromContractWithCustomerIncludingAssessedTax`, FY ended 2026-07-31 | Correct | Student-confirmed: Note 14, "Segments and Other Geographic Reporting," reports total service revenues and vehicle sales of $4,666.209M, equal to $4,666,209,000. |
| 2 | Revenue growth versus prior year | Approximately 0.41% | ($4.666209B / $4.646958B) − 1, same 10-K | Correct | Student-confirmed: Note 14 reports $4,666.209M and $4,646.958M; calculation equals 0.4143%, rounded to 0.41%. |
| 3 | Operating income and operating margin | $1.653B; 35.42% | 10-K `OperatingIncomeLoss`; operating income / revenue | Correct | Student-confirmed: Note 14 reports $1,652.590M operating income and $4,666.209M revenue; $1,652.590M / $4,666.209M = 35.4156%, rounded to 35.42%. |
| 4 | Net income attributable to the company | $1.484B | 10-K `NetIncomeLoss`, FY ended 2026-07-31 | Correct | Student-confirmed: Consolidated Statements of Income reports $1,484.270M net income attributable to Copart, Inc., equal to $1.484B when rounded. |
| 5 | Diluted EPS, GAAP | No annual figure | 10-K per-share section | Missing | Student-confirmed: Consolidated Statements of Income reports FY2026 GAAP diluted EPS of $1.55; the original report omitted this available required claim. |
| 6 | Return on average equity | No figure | 10-K balance sheet; net income / average equity | Missing | Student-confirmed: $1,484.270M / (($9,097.295M + $9,187.033M) / 2) = 16.24%; the original report omitted this available required calculation. |
| 7 | Debt to equity, including current debt | No figure | 10-K balance sheet; current debt plus long-term debt / equity | Missing | Student-confirmed: Note 9 reports $22.5M letters of credit and $1.2275B unused capacity on the $1.250B revolver, implying no borrowings; $0 / $9,097.295M = 0.00%. The original report omitted this available required calculation. |
| 8 | Free cash flow | $1.267B | $1.604492B CFO − $0.337363B capex | Correct | Student-confirmed: Consolidated Statements of Cash Flows reports $1,604.492M − $337.363M = $1,267.129M, rounded to $1.267B. |
| 9 | Latest-quarter revenue | $1.2B | Exhibit 99.1, three months ended 2026-10-31 | Correct | Student-confirmed: Exhibit 99.1 Consolidated Statements of Income reports $1,210.944M total service revenues and vehicle sales, presented as $1.2B. |
| 10 | Quarter growth versus prior-year quarter | 4.8% | Exhibit 99.1 comparison columns | Correct | Student-confirmed: ($1,210.944M / $1,155.030M) − 1 = 4.8408%, reported as 4.8%. |
| 11 | Quarter diluted EPS, GAAP | $0.35 | Exhibit 99.1 per-share section; distinguish from $0.37 non-GAAP EPS | Correct | Student-confirmed: Exhibit 99.1 reports GAAP diluted EPS of $0.35; $0.37 is separately labeled non-GAAP. |
| — | Other annual Financial Analyst figures | Equity $9.097B; assets $10.028B; liabilities $0.914B; current assets $5.568B; current liabilities $0.704B; current ratio 7.91; D&A $229.373M; net margin 31.81% | 10-K balance sheets, income statement, and cash flows; $5,568.194M / $703.741M = 7.9127; $1,484.270M / $4,666.209M = 31.809% | Correct | Student-confirmed: figures and calculations agree with the 10-K, subject to rounding. |
| — | ACV and other quarterly Financial Analyst figures | ACV revenue $32M; operating expense $21M; G&A $12M; gross profit $502.0M; net income $327.0M; acquisition costs $17.3M; non-GAAP operating income $381.7M; non-GAAP net income $344.3M; non-GAAP EPS $0.37 | Exhibit 99.1, ACV discussion, Consolidated Statements of Income, and GAAP-to-non-GAAP reconciliation | Correct | Student-confirmed: the underlying figures are $501.966M, $326.992M, $17.307M, $381.731M, and $344.299M where applicable; $0.37 is correctly labeled non-GAAP. |
| — | Peer margins | RBA 15.54%; CVNA 9.26%; CPRT compares favorably | RBA 10-K `0001628280-26-011682`: $713.4M / $4,590.7M = 15.5401%; CVNA 10-K `0001690820-26-000009`: $1,881M / $20,322M = 9.2560%; CPRT = 35.4156% | Correct | Student-confirmed: the numeric comparison is correct. RBA and CVNA use FY2025 while CPRT uses FY2026, so this is not a same-period comparison. |
| — | Market close | $31.95 on 2026-11-30 | Run metadata cites LSEG Workspace CPRT.O Summary of Value PDF, updated 2026-12-01 08:57:50 Eastern; Prev. Close | Unsupported | Student-confirmed: the actual proprietary LSEG PDF is not retained in the run, so the price cannot be independently checked. This does not establish that the price is wrong. |
| — | Liquidity conclusion | Daily dollar volume and purchase-size eligibility not known | The cited LSEG PDF has no Daily Value Traded field; worksheet records median daily dollar volume as not known | Correct | Student-confirmed: it is an appropriate missing-information conclusion, not an omitted calculation. |
| — | Five-part template | Overview; Market Positioning and Growth Outlook; Valuation Insights; Future Developments and Strategic Recommendations; Investment Recommendation | Original report headings | Correct | Student-confirmed: all five required sections are present. |
| — | Investment recommendation | Buy, based on profitability, liquidity, cash flow, growth, and ACV integration risks | Filing-backed figures above support most stated inputs; no filing-supported valuation multiple, peer P/E, or measurable valuation threshold supports the “attractive” valuation conclusion | Unsupported | Student-confirmed: the recommendation exists, but insufficient valuation support prevents a Correct mark. This is not a missing recommendation or a wrong calculation. |

The three Missing claims are coverage failures, not incorrect figures: the original report did not
state annual GAAP diluted EPS, return on average equity, or debt to equity even though its named
10-K supports them. The lesson is to make the Financial Analyst output enumerate all required
annual claims, including calculations that have available filing inputs, before the report is
released. The original live report remains unchanged.

The additional checks preserve three limitations: peer fiscal years differ, the original LSEG PDF
is unavailable for independent confirmation, and the Buy recommendation lacks sufficient
valuation support. These are documented audit results, not changes to the original live report.

## Supplemental TDG audit

This preserved audit is useful filing-review work, but TDG was not committed within its 24-hour
window. It is supplemental and is not the selected second audit for the qualifying-live-report pair.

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

## Required public-work disclosure before submission

This is a learning exercise, not financial advice.

AI assistance: Codex and Gemini. I verified the sources myself; the judgments are mine.

Any remaining errors are my own.
