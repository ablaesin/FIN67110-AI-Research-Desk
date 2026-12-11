# FIN 67110 AI Research Desk — product manual

## Client and purpose

The client is an investor seeking absolute return. The desk reads the latest 10-K, 10-Q, and earnings-release filing, calculates stated ratios in code, and produces a five-part research report. It is a course project, not investment advice or a trade instruction.

The desk is conservative about missing facts. It keeps unknown values blank, does not substitute net income for after-tax operating income, and separates a supplied LSEG close from SEC facts. For a new run, it derives after-tax operating income only when annual operating income, income-tax expense, and pre-tax income align to the same annual filing. Its presentation themes do not change the research pipeline.

## What the desk does

`one_desk.py` accepts a ticker or a seeker result, runs the four-role team, produces a worksheet, runs the worksheet hook, produces the joined report, and runs the final-report hook. The report starts with the filings it read. Each run saves filing text, evidence, node outputs, the worksheet, and the final report.

```mermaid
flowchart LR
    A[Ticker or seeker result] --> B[SEC filings and XBRL evidence]
    B --> C[Research Analyst]
    C --> D[Financial Analyst]
    D --> E[Investment Advisor]
    E --> F[Strategy Manager]
    F --> G[Verifier]
    G --> H[Evidence and verified report]
    H --> I[Worksheet]
    I --> J[Worksheet hook]
    J --> K[Joined final report]
    K --> L[Final-report hook]
```

The code fixes the sequence and stores the evidence. Gemini roles write only from assigned state. The worksheet calculates its figures in code. A supplied official close remains source- and date-labelled. The LSEG reader validates the ticker or RIC and uses the last pre-release regular-session close plus the preceding 20 sessions for liquidity.

## Live record

| Week | Company and original artifact | Release filing and accepted time | Commit time | Inside 24 hours? |
|---|---|---|---|---|
| 4 | [AMPX verified report](https://github.com/ablaesin/FIN67110-AI-Research-Desk/blob/6d2a5960749e/runs/ampx-20261111T183626Z/verified_report.md) | 8-K `0001899287-26-000069`, Exhibit 99.1; Nov. 10, 2026, 4:28:59 PM Eastern | Nov. 11, 2026, 1:38:24 PM Eastern | Yes, 21 hours, 9 minutes, 25 seconds. |
| 4 | TDG, supplemental record | 8-K `0001260221-26-000073`, Exhibit 99.1; Nov. 10, 2026, 6:32:12 AM Eastern | Nov. 11, 2026, 1:30:00 PM Eastern | No, 30 hours, 57 minutes, 48 seconds. It does not count toward the gate. |
| 5 | [WMT final report](https://github.com/ablaesin/FIN67110-AI-Research-Desk/blob/ca052931b6e1/runs/live/wmt-20261119T140341Z/final_report.md) | 8-K `0000104169-26-000168`, Exhibit 99.1; Nov. 19, 2026, 6:58:52 AM Eastern | Nov. 19, 2026, 9:07:40 AM Eastern | Yes, 2 hours, 8 minutes, 48 seconds. |
| 7 | [CPRT final report](https://github.com/ablaesin/FIN67110-AI-Research-Desk/blob/416c231f0a74/runs/live/cprt-20261201T140302Z/final_report.md) | 8-K `0001193125-26-482831`, Exhibit 99.1; Dec. 1, 2026, 6:30:40 AM Eastern | Dec. 1, 2026, 9:03:49 AM Eastern | Yes, 2 hours, 33 minutes, 9 seconds. |

AMPX, WMT, and CPRT are the three qualifying live weeks. Week 6 is the Thanksgiving exception. The corrected CPRT report uses the LSEG Workspace `CPRT.O` Summary of Value PDF for its $31.95 prior close. That PDF has no Daily Value Traded field, so the worksheet reports liquidity as not known.

## Audits

The two selected reports are WMT and CPRT because both are original, qualifying live reports with their named filings and saved evidence. WMT's hand-audit table records **0 errors** and **6 missing** claims. CPRT's 11 core claims record **8 Correct, 0 Wrong, 0 Unsupported, and 3 Missing**. The eight stated numerical claims were accurate. The three Missing marks are required-claim coverage failures: annual GAAP diluted EPS, return on average equity, and debt to equity were available from the named 10-K but absent from the original report. Separate additional CPRT checks record **6 Correct and 2 Unsupported**: the unsupported items are the unavailable original LSEG price evidence and the insufficiently supported Buy valuation rationale. The peer-margin arithmetic is correct, but its peer fiscal years differ from CPRT's. TDG remains in [audits.md](audits.md) as supplemental filing-review work because it missed the 24-hour window.

The audit method uses the course's 11 fixed claims, then every other Financial Analyst number, the five-part template, and the recommendation. A verifier mark is not a student audit mark.

## What the desk told the client and what happened afterward

| Qualifying report | Report and worksheet view | Subsequent result | Status |
|---|---|---|---|
| AMPX | Buy recommendation; worksheet view not computed because after-tax operating income was unavailable. | No common post-report close series is saved. | Not evaluated. |
| WMT | Hold recommendation; worksheet view not computed because after-tax operating income was unavailable. | No common post-report close series is saved. | Not evaluated. |
| CPRT | Buy recommendation; worksheet view not computed because after-tax operating income and daily dollar volume were unavailable. | No common post-report close series is saved. | Not evaluated. |

| Outcome measure | Result | Base rate | Limit |
|---|---|---|---|
| Hit rate | Not determined: 0 evaluable reports of 3 qualifying reports. | Not determined: no common return series or evaluation horizon is saved. | `hit_rate.py` requires an external closes CSV. We do not infer returns from isolated pre-release closes. |

Three reports, one missed Week 4 report, and no shared post-report price series cannot establish a strategy, a base rate, or investment skill. The live record tests timely, honest reporting. It does not validate recommendations.

## Controls, testing, and limits

| Stage | Fixed owner | Saved evidence | Control and limit |
|---|---|---|---|
| Filing collection and ratios | `desk.py` | `evidence.json`, saved 10-K, 10-Q, and release text | Code selects date-aligned annual facts and calculates ratios. |
| Four-role team | `agent_team.py` | Node inputs, `report.md`, `verified_report.md` | The verifier runs after the fixed role order. Verification does not make an unsupported claim true. |
| Spinoff discovery and scoring prototype | `skills/spinoff-seeker/` | Dated registry and screen | It finds Form 10 candidates and preserves missing facts as blank. It is not a completed empirical factor study. |
| Worksheet and joined report | `one_desk.py`, `skills/spinoff-worksheet/` | `worksheet.md`, `final_report.md` | The worksheet and final-report hooks reject changed marked claims. A model cannot skip a stage. |
| Market data | `market_data.py` | User-supplied external LSEG export or PDF source | The reader rejects an unmatched ticker, duplicate dates, or absent pre-release close. It does not copy proprietary exports into Git. |

The worksheet calculates after-tax operating income as annual operating income × (1 − annual income-tax expense / annual pre-tax income), but only when those three annual facts align to the same filing and pre-tax income is positive. It then calculates owner cash flow as after-tax operating income plus depreciation and amortization minus capital expenditures. Where a required input is not supported, owner cash flow and low and middle cases stay not computed. The $10,000 purchase-size rule needs reliable liquidity. A price alone is not sufficient.

## Spinoff prototype and factor-study limit

The implemented seeker discovers possible U.S. corporate spinoffs from EDGAR Form 10 and Form 10-12B filings, records filing evidence, and leaves missing material facts blank. The five equal-weight factor definitions are in `skills/spinoff-seeker/factors.json`, and their fixed-before-results plan is in `lab06/factor-check-plan.md`.

The empirical study remains incomplete. The repository has partial dated registries, but no clean frozen universe, complete historical factor inputs, or licensed daily total-return series through day 180. It therefore has no defensible factor scores by group, day-180 returns, average group outcomes, or validated investment-performance result. Raw LSEG or WRDS exports remain outside Git under their license. The seeker and factor file are a discovery and scoring prototype, not a validated strategy or performance claim.

## Decision log and join review

The main decisions are recorded in [decision-log.md](decision-log.md). The team learned that a verifier needs a direct number-period-definition check, that an LSEG source must be separate from SEC facts, and that a worksheet must leave a value uncomputed when required inputs are absent. Seeded P/E and invented-growth errors were marked Wrong. The team would not delegate filing selection, period alignment, or missing-input decisions to a model.

The three-column reviews are [NVDA](lab09-three-column.md) and [CRWV](lab09-crwv-three-column.md). For the partner-selected NVDA case, the join preserved filing-backed annual facts, added the worksheet view, official close, liquidity result, and spinoff fields marked not applicable. It corrected an over-specific Groq date to December 2025 and kept a stale capital-expenditure fact out of the valuation. The CRWV review records each join change and correctly preserves the old run's missing-tax-input limit. The current tax-effected operating-income method applies to new runs; it does not rewrite the historical CRWV worksheet. `Same` means the component and joined reports match, not that an unreviewed claim is supported.

## Roles and contributions

The following first-person contribution statements were reviewed and approved by their named
members. They are based on the documented contribution statements and repository history.

**Abraham Blaesing:** I built the seeker and official-close reader, ran and
recorded the live reports, and maintained the filing-grounded workflow and its tests. I also kept
the research process tied to saved SEC evidence and the specified market-data source.

**Brody Oliver:** I reviewed the factor file and seeker output, recomputed
factor points, and completed the NVDA and CRWV three-column filing comparisons. I also completed
the full fresh-clone run on December 1, independently generated a new CPRT report, and separately
verified the saved Copart run from the README.

**Gabriel DePalma:** I checked the Honeywell and BioStem filing examples,
audited the WMT release and timing record, and reviewed the live-record evidence. I focused on
whether the saved filings and timing documentation supported what the project reports.

## Final project checks still owned by the team

- The team must create the final permanent-link ledger after the final commit is pushed and submit it to Brightspace.
- Each member must complete the live UI presentation question and the individual Brightspace peer evaluation.

Checkpoints 3 and 4 were submitted to Brightspace, as confirmed by the team. The presentation
date and session number remain pending because they are not recorded in this repository.

## Current valuation implementation

The original course worksheet remains available as a historical benchmark. New
nonfinancial runs use a separate, deterministic valuation layer: forward P/E and
P/S for profitable operating companies, and forward EV/revenue and EV/gross-profit
where a loss-making operating company has dated gross-profit, cash, and debt inputs.
Bear, base, and bull cases use the target's dated historical multiple distribution.
Peer medians are shown as a cross-check and do not silently change the target case.
Compustat inputs are screened by the publication date available at the release cutoff.
The report stores the source, period range, growth anchor, multiples, scenario values,
method weights, and any material cross-check difference. A complete FCFF bridge may
be used as a separately disclosed cross-check. Financial institutions keep the
residual-income method. The deterministic rating uses the composite base value: Buy
at or above 15% implied upside, Sell at or below 15% implied downside, and Hold
between those values. A 30% difference from a historical or peer cross-check,
including a market premium to the issuer's own historical multiple, requires review
and reduces conviction but does not silently replace a supported directional rating.
The desk does not claim that these methods validate investment performance.

## Final stabilization notes

For a ticker-only run, the desk first validates the SEC issuer identity. It uses
the current SEC ticker record when that issuer has a usable annual filing history.
If it does not, the desk checks the SEC full-text index for one exact historical
ticker match and validates that candidate's annual filing history. It refuses an
ambiguous match. The desk also resumes temporary provider failures from validated
saved evidence. A resumed run is distinct from a fresh run, and a replay only
rebuilds output from already saved evidence; neither is presented as a new live
research result.

## Required public-work disclosure before submission

All three team members have reviewed and agreed with this disclosure. It remains in the public
deliverables for the final submission.

This is a learning exercise, not financial advice.

AI assistance: Codex and Gemini. I verified the sources myself; the judgments are mine.

Any remaining errors are my own.
