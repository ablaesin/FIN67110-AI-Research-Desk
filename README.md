# FIN 67110 AI Research Desk

Purdue University — Mastering AI for Finance

**Lab 09 join statement:** `one_desk.py` uses a fixed pipeline join: the seeker supplies a
screened ticker only for `screen`; the agent team writes the verified report; the worksheet adds
its filing-grounded view; and the worksheet and final-report hooks guard the joined output. The
team owns the pre-registered factor check in `lab06/factor-check-plan.md`.

## Team

Abraham Blaesing, Brody Oliver, and Gabriel DePalma.

## Run the desk

The desk reads SEC filings and XBRL data, calculates ratios in Python, then calls four
separate Gemini roles: Research Analyst, Financial Analyst, Investment Advisor, and
Strategy Manager. It writes its evidence and a five-part Markdown report in `runs/`.

1. Create a local `.env` file. Never commit it.

   ```text
   API_KEY=your_Google_AI_Studio_key
   SEC_USER_AGENT=Your Name your-purdue-email@purdue.edu
   ```

2. Create the local environment and install the official SDK.

   ```bash
   python -m venv .venv
   .venv/bin/python -m pip install -r requirements.txt
   ```

3. Run the desk with a ticker. It retrieves the SEC filings and latest Item 2.02
   earnings release, records the actual exhibit timestamp when present, and otherwise
   labels EDGAR Accepted time as a fallback. It selects peers from its reviewed SEC-SIC
   seed map without rebuilding a universe during the live run. A SIC miss is saved as
   peer comparison not available; it is never replaced by a model guess.

   ```bash
   .venv/bin/python one_desk.py TICKER
   ```

   SEC does not publish market closes. On a computer with authorized WRDS access,
   the desk automatically derives the last eligible Compustat close, 20-session
   dollar volume, point-in-time market inputs, and a matched monthly beta. It reads
   credentials only from the local `~/.pgpass` file. It does not write credentials,
   raw WRDS rows, or proprietary exports into a run or Git. If WRDS is unavailable,
   an LSEG CSV/XLSX upload remains a validated backup; the desk never invents price
   or liquidity data. The browser UI keeps manual Exhibit 99.1 and EDGAR Accepted-time
   overrides for presentation use.

   Ticker identity is validated against both the SEC current ticker file and,
   when that record has no usable annual history, the SEC full-text filing index.
   The desk accepts a historical issuer only when the index has one exact ticker
   match with a usable annual filing record. It refuses ambiguous identity rather
   than silently using a different company.

   This repository does not store an App Key, credentials, or vendor data. It starts
   and shows both visual themes without `assets/local-only/`; those local images are
   optional presentation assets.

The report file begins with the filing accession numbers and run time. The matching
`evidence.json` preserves each XBRL tag, period, accession number, and calculation.

## Current valuation framework

The original owner-cash-flow worksheet remains a course-method benchmark. It does
not control the final investment rating when a complete company-specific valuation
is available. For nonfinancial operating companies, the desk uses dated reported
financials to create forward earnings and revenue multiple cases. Profitable
companies use forward P/E and P/S; loss-making operating companies use forward
EV/revenue and EV/gross-profit when a dated debt-and-cash bridge is available.
The target's own five-year distribution supplies bear, base, and bull multiples.
Selected-peer medians are visible cross-checks, not unreviewed blends.

The desk screens Compustat annual observations by `pdate` at or before the release
cutoff. It labels the resulting relative values as market-based inputs and retains
their date range, source, and method in saved evidence. A fully sourced FCFF model
is an independent 35% cross-check only when its complete working-capital and
enterprise-to-equity bridge is available. Financial institutions retain the
separate residual-income path because regulatory capital and book value are central
to that business model. Final reports show the scenario values, method, key dated
growth and multiple inputs, and any consistency-review trigger. These estimates are
not price targets or investment advice.

The completed company-specific valuation controls the displayed rating. The desk
uses a deterministic 15% composite-base threshold: Buy at or above 15% implied
upside, Sell at or below 15% implied downside, and Hold between those values.
It records the scenario range, implied gap, conviction, and method weights. A
30% difference from an historical or peer-multiple cross-check, including a large
market premium to the issuer's own dated historical multiple, requires an explicit
review. That review affects conviction and disclosure; it does not silently turn a
supported Buy or Sell into Hold. A rating is not made when no complete, traceable
valuation is available.

## Recovery and final verification

Each saved run keeps SEC evidence and completed agent outputs. A temporary Gemini
or network failure creates `failure.json`; **Resume Research** validates the saved
Exhibit 99.1, price, ticker, and reusable role inputs before rerunning only missing
work. The worksheet hook and final-report hook still run after a resume. A report
claim must be a saved SEC fact, a saved formula-labelled calculation, or a number
found in a saved filing. The desk does not convert a failure into a successful
report or relax a hook.

## Checkpoint 1 audit

Before submission, copy the course report-audit table into a Markdown file. Mark the
eleven core claims against the filings by hand, then audit every other Financial
Analyst number, the five-part template, and the recommendation. Do not use AI for
the audit marks.

## Checkpoint 2 — LangGraph agent team

Install the packages:

```bash
.venv/bin/python -m pip install -r requirements.txt
```

Run the fixed graph on the Lab 04 case:

```bash
.venv/bin/python agent_team.py COST --peers WMT,TGT,BJ --price 904.70 --price-date 2026-09-23 --price-source "LSEG Workspace export"
```

Verify one saved run only:

```bash
.venv/bin/python agent_team.py --verify-only runs/cost-YYYYMMDDTHHMMSSZ
```

Create the two verifier tests from a saved run:

```bash
.venv/bin/python agent_team.py --seed-eps-error runs/cost-YYYYMMDDTHHMMSSZ
.venv/bin/python agent_team.py --invented-growth-error runs/cost-YYYYMMDDTHHMMSSZ
```

The graph order is fixed in code:

```text
steps → Research Analyst → Financial Analyst → Investment Advisor → Strategy Manager → Verifier
```

Code decides the order, inputs, storage, and that the Verifier runs. Each model role decides only its analysis from its assigned state. Each run saves evidence, node inputs and outputs, report, and verified report in its own timestamped folder.

After the worksheet completes, the desk makes at most one additional, bounded Recommendation Reviewer call when both worksheet valuation cases and a market price are available. It receives only saved evidence, the existing report, and the worksheet result. A case is material when it differs from market price by at least 20%; both cases must point in the same direction. The rule is symmetric for upside and downside. A completed valuation gap is evidence, not a reason by itself to report Insufficient Evidence. The final hook requires the rating to reconcile that evidence and refuses an unsupported or unreconciled result.

The Financial Analyst receives the earnings-release excerpt as well as annual XBRL evidence. The Manager keeps three filing-supported `Insight:` lines, one per analyst role, only when they do not repeat the earnings-release first paragraph. It also requires a numeric recommendation trigger. The verifier re-checks a stated P/E when an earnings-release diluted-EPS line is available.

## Lab 06 — Spinoff seeker

The Lab 06 skill is in `skills/spinoff-seeker/`. The project records for the worksheet, model
cutoff check, and factor-check plan are in `lab06/`. Review the factor file before relying on a
rank, then run:

```bash
cp skills/spinoff-seeker/factors.template.json skills/spinoff-seeker/factors.json
.venv/bin/python skills/spinoff-seeker/tests.py
.venv/bin/python skills/spinoff-seeker/seeker.py 2025-11-10
```

The seeker sends the required `SEC_USER_AGENT`, reads EDGAR full indexes and Form 10 filings, saves a dated registry and screen, and preserves unknown facts as blank. See its `SKILL.md` for its limits and close-reader command.

## Lab 07 — worksheet and hook

Run the worksheet on an existing team run. The normal command makes one judgment-only model
call. Code calculates every value. The hook is silent for a clean worksheet and refuses a changed
claim with its line number.

```bash
.venv/bin/python skills/spinoff-worksheet/worksheet.py runs/ampx-YYYYMMDDTHHMMSSZ
.venv/bin/python skills/spinoff-worksheet/worksheet_hook.py runs/ampx-YYYYMMDDTHHMMSSZ/worksheet.md
```

When an official vendor file has `Date`, `Close`, and `Daily Value Traded` columns, use it only
from its external location. The worksheet calculates average daily dollar volume and applies the
$10,000 purchase-size rule; it does not copy the vendor file into the repository.

```bash
.venv/bin/python skills/spinoff-worksheet/worksheet.py runs/hona-YYYYMMDDTHHMMSSZ --market-file /path/outside/repo/hona.xlsx
```

### LSEG Workspace manual export

In LSEG Workspace, create the daily chart/table export for the selected RIC with `Close` and
`Daily Value Traded`, then export it to XLSX. The desk accepts the normal two-row Workspace
header: the first row may contain a RIC such as `AMPX.N (TRDPRC_1)` and the second row contains
`Close`; a second grouped column may contain `Daily Value Traded · NYS`. No Excel edit is needed.
Values with `K`, `M`, or `B` are converted to whole dollars. The reader selects the last completed
regular-session close before the saved release timestamp and uses only the prior 20 trading
observations for average daily dollar volume. It excludes post-release rows. If Daily Value Traded
is absent but daily share volume exists, it labels `close × daily share volume` as a calculated
fallback; it never calls that vendor Daily Value Traded.

Keep the proprietary export outside Git, then run:

```bash
.venv/bin/python one_desk.py AMPX --market-file /path/outside/repo/ampx.xlsx
```

Create a seeded copy before testing the refusal. Do not change the original output.

```bash
cp runs/ampx-YYYYMMDDTHHMMSSZ/worksheet.md /tmp/worksheet-seeded.md
# Change one marked dollar amount in /tmp/worksheet-seeded.md.
.venv/bin/python skills/spinoff-worksheet/worksheet_hook.py /tmp/worksheet-seeded.md
```

The team-owned project is the chapter-based factor check. Its fixed-before-results plan is in
`lab06/factor-check-plan.md`; its limits are recorded there and in `TEAM.md`.

Print the immutable live-run score table with:

```bash
.venv/bin/python hit_rate.py runs/live --closes-csv /path/outside/repo/closes.csv
```

## Lab 08 — one desk

`one_desk.py` uses a fixed code order: pick, agent team, worksheet, worksheet hook, and final
report hook. A model does not choose a part or its order. A new ticker runs from the ticker alone;
saved inputs may still be reused and manual peers, prices, LSEG files, and presentation overrides
remain available when supplied.

```bash
.venv/bin/python one_desk.py AMPX
.venv/bin/python one_desk.py screen
.venv/bin/python one_desk.py --replay runs/ampx-YYYYMMDDTHHMMSSZ
```

Replay copies saved files and makes no network request. It writes the same final report content
and runs both hooks.

Start the local Lab 05 page with the command below. It runs `one_desk.py` for a submitted ticker
and displays the saved `final_report.md`. For a new ticker, the page asks for comparable tickers,
the official close, close date, and close source. It does not publish a site.

```bash
.venv/bin/python lab05_page.py
```

## Fresh-clone test

On December 1, 2026, Brody Oliver, who did not write this README, independently completed the
fresh-clone test in a new empty folder. He cloned `origin/main`, created the virtual environment,
installed `requirements.txt`, and independently generated a new CPRT report. He separately
verified the saved Copart run. No credentials were copied into the clone or committed. The
retained record in [audits.md](audits.md) preserves the saved-run verification command and result;
the original command for the new CPRT run was not retained.

## Required public-work disclosure before submission

All three team members have reviewed and agreed with this disclosure.

This is a learning exercise, not financial advice.

AI assistance: Codex and Gemini. I verified the sources myself; the judgments are mine.

Any remaining errors are my own.
