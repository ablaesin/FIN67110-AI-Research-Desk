# Team Ledger — Abraham Blaesing, Brody Oliver, Gabriel DePalma

Client: an investor seeking absolute return. This is a course project, not investment advice.

## The desk

```mermaid
flowchart LR
    A[one_desk.py: one command] --> B{ticker or screen}
    B -->|screen only| C[spinoff-seeker]
    B -->|ticker| D[fixed ticker]
    C --> D
    D --> E[agent_team.py]
    E --> F[evidence.json and verified_report.md]
    F --> G[spinoff worksheet]
    G --> H[worksheet.md]
    H --> I[worksheet hook]
    F --> J[final_report.md]
    I --> J
    J --> K[final-report hook]
```

The joins: `one_desk.py` makes the fixed pipeline join. The seeker supplies a screened ticker
only when the command is `screen`. `agent_team.py` writes the evidence and verified report. The
worksheet adds a filing-grounded view to that report. The worksheet hook and final-report hook
guard the joined output. The Worksheet Investor may quote supplied worksheet facts and must not
calculate or recompute a number; see `roles/worksheet_investor.md`.

We own: the factor check in `lab06/factor-check-plan.md`. Its rules were fixed before results:
five equal-weight factors, an EDGAR-supported U.S. corporate-spinoff universe, the first official
close through day 180, and no imputation of missing material facts.

## Roles

- Abraham Blaesing: seeker code, official-close reader test, and live-report run/upload.
- Gabriel DePalma: completed filing checks for the Honeywell and BioStem examples, and audited
  the WMT release filing, its EDGAR accepted time, and the 24-hour live-record entry.
- Brody Oliver: factor-file review, seeker-report review, and recomputation of one factor's
  points after the seeker produces a ranked candidate; completed the [NVDA](lab09-three-column.md) and [CRWV](lab09-crwv-three-column.md) three-column
  comparison review and marked each filing-supported difference.

These roles are the team’s recorded starting assignments in `TEAM.md`. Update this section if the
team changed them in a commit.

## Lab 9 proof runs

Brody Oliver and Gabriel DePalma selected these two names. Brody completed the filing-supported
three-column comparison review for these reports. Both reports were produced by the one-command
desk, include the accepted earnings filing on the first line, and label spinoff facts as not
applicable.

| Ticker | Filing accepted time | Official pre-filing close | Verified final report |
|---|---|---|---|
| NVDA | Nov. 17, 2026, 4:20:51 PM Eastern | $150.96 on Nov. 17, 2026; LSEG Workspace `NVDA.O` Price History export | [report](https://github.com/ablaesin/FIN67110-AI-Research-Desk/blob/main/runs/nvda-20261119T134352Z/final_report.md) |
| CRWV | Nov. 10, 2026, 4:05:53 PM Eastern | $60.77 on Nov. 10, 2026; LSEG Workspace `CRWV.O` Price History export | [report](https://github.com/ablaesin/FIN67110-AI-Research-Desk/blob/main/runs/crwv-20261119T134549Z/final_report.md) |

## Live record so far

Repository path: [runs/live](https://github.com/ablaesin/FIN67110-AI-Research-Desk/tree/main/runs/live)

| Ticker | Release filing | Filing accepted time | Commit time | Inside the Week 5 window? |
|---|---|---|---|---|
| WMT | 8-K `0000104169-26-000168`, Exhibit 99.1 | Nov. 19, 2026, 6:58:52 AM Eastern | Nov. 19, 2026, 9:07:40 AM Eastern | Yes; committed 2 hours, 8 minutes, and 48 seconds after EDGAR acceptance. |
| TDG | 8-K `0001260221-26-000073`, Exhibit 99.1 | Nov. 10, 2026, 6:32:12 AM Eastern | Nov. 17, 2026, 10:03:31 AM Eastern | No; the release is in Week 4, although the report was committed in Week 5. |
| CPRT | 8-K `0001193125-26-482831`, Exhibit 99.1 | Dec. 1, 2026, 6:30:40 AM Eastern | Dec. 1, 2026, 9:03:49 AM Eastern | Yes; corrected LSEG-source report committed 2 hours, 33 minutes, and 9 seconds after EDGAR acceptance. |

The Week 5 live-record window is Monday, Nov. 16 through Sunday, Nov. 22, 2026. The WMT report is
stored in `runs/live/wmt-20261119T140341Z/` and was committed within the 24-hour rule. Gabriel
completed the filing, timestamp, and 24-hour-record audit.

The Week 7 live-record window is Monday, Nov. 30 through Sunday, Dec. 6, 2026. The CPRT report is
stored in `runs/live/cprt-20261201T140302Z/`. Its pre-filing close is $31.95 on Nov. 30, 2026,
from the LSEG Workspace `CPRT.O` Summary of Value PDF. The PDF has no Daily Value Traded field, so
the worksheet records its liquidity result as not known.
