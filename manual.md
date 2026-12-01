# FIN 67110 AI Research Desk — product manual

## Client and purpose

The client is an investor seeking absolute return. The desk reads the latest 10-K, 10-Q, and earnings-release filing, calculates stated ratios in code, and produces a five-part research report. It is a course project, not investment advice or a trade instruction.

## What the desk does

`one_desk.py` runs a fixed sequence: it accepts a supplied ticker, or a spinoff seeker result; runs the agent team; produces the worksheet; runs the worksheet hook; produces the final report; and runs the final-report hook. The report starts with the filing accession numbers it used. Each saved run includes the input evidence, filing text, role outputs, verified report, worksheet, and final report.

The desk can report filing-supported historical results, code-calculated ratios, a supplied official close, and a worksheet view when the required worksheet facts exist. It does not claim that a company will outperform, that a factor is validated, or that a report is a recommendation to buy or sell a security.

## Live record

| Week | Company | Release filing | Accepted time | Commit time | Result |
|---|---|---|---|---|---|
| 4 | TDG | 8-K `0001260221-26-000073`, Exhibit 99.1 | Nov. 10, 2026, 6:32:12 AM Eastern | Nov. 11, 2026, 1:30:00 PM Eastern | The release was filed in Week 4. The report and its record were committed in Week 4. |
| 4 | AMPX | 8-K `0001899287-26-000069`, Exhibit 99.1 | Nov. 10, 2026, 4:28:59 PM Eastern | Nov. 11, 2026, 1:38:24 PM Eastern | The report was committed within 24 hours of acceptance. |
| 5 | WMT | 8-K `0000104169-26-000168`, Exhibit 99.1 | Nov. 19, 2026, 6:58:52 AM Eastern | Nov. 19, 2026, 9:07:40 AM Eastern | The report was committed 2 hours, 8 minutes, and 48 seconds after acceptance. |
| 7 | CPRT | 8-K `0001193125-26-482831`, Exhibit 99.1 | Dec. 1, 2026, 6:30:40 AM Eastern | Dec. 1, 2026, 9:03:49 AM Eastern | The LSEG-source report was committed 2 hours, 33 minutes, and 9 seconds after acceptance. |

The Week 6 Thanksgiving exception applies. The corrected CPRT run is `runs/live/cprt-20261201T140302Z/`. It uses the LSEG Workspace `CPRT.O` Summary of Value PDF for its $31.95 prior close. The PDF has no Daily Value Traded field, so the report states that liquidity is not known.

## Client comparison

| Report | Filing-supported result | Client-use limit |
|---|---|---|
| WMT | The worksheet has a $127.36 official close and marks the $10,000 purchase-size rule as allowed. It does not calculate an owner-cash-flow value because after-tax operating income is not available. | No price view is stated. The report is not a trade signal. |
| TDG | The worksheet calculates a $601.59 middle case and a $395.49 low case against a $1,218.85 supplied pre-release close. It lacks median daily dollar volume. | The worksheet states “less than price,” but its liquidity requirement is not met. It is not an actionable client decision. |

## Evidence, audits, and limits

The two live-report audits are in [audits.md](audits.md). The reports they audit are `runs/live/wmt-20261119T140341Z/final_report.md` and `runs/live/tdg-20261117T150004Z/final_report.md`. The audit marks show that both reports omit some of the course's eleven core claims. A low error count does not make the omitted claims available.

The spinoff factor file is a pre-registered, equal-weight hypothesis. It is not a validated strategy. Missing material facts remain unknown; the seeker does not estimate them. The worksheet does not substitute net income for after-tax operating income.

## Run and verification

Use the commands in [README.md](README.md). A fresh-clone test record belongs at the top of `audits.md`. The record must name the team member who ran it and say whether that member needed help. It must not claim a teammate test until it occurs.
