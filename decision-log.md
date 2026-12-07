# FIN 67110 AI Research Desk — decision log

| Date | Decision | Reason and evidence | Limit or follow-up |
|---|---|---|---|
| 2026-11-03 | Use a fixed LangGraph order with a final verifier. | The roles, saved node outputs, evidence file, and verifier tests are in `agent_team.py` and `runs/cost-*`. | The verifier can only check claims that the saved evidence and rules cover. |
| 2026-11-10 | Serve an absolute-return investor. | `lab06/worksheet-method.md` defines the worksheet method, $10,000 purchase-size rule, and conviction rule. | This does not make the output investment advice. |
| 2026-11-10 | Keep unknown facts blank and do not impute factor inputs. | `skills/spinoff-seeker/SKILL.md` and `lab06/factor-check-plan.md`. | The factor model remains an unvalidated hypothesis. |
| 2026-11-17 | Add a filing-grounded worksheet and a refusal hook. | `skills/spinoff-worksheet/worksheet.py` calculates values; `worksheet_hook.py` refuses altered marked claims. | A view is not computed when required facts are absent. |
| 2026-11-17 | Join the seeker, agent team, worksheet, and hooks in fixed code order. | `one_desk.py`; the diagram is in `lab08/desk-diagram.md`. | A model does not select or skip a workflow step. |
| 2026-11-19 | Record WMT as the Week 5 live report. | 8-K `0000104169-26-000168` was accepted at 6:58:52 AM Eastern; the repository commit is 9:07:40 AM Eastern. | This is one live report, not evidence of investment performance. |
| 2026-12-01 | Audit WMT and CPRT using the course's eleven fixed claims. | `audits.md` records WMT with 0 errors and 6 missing claims; CPRT with 8 Correct, 0 Wrong, 0 Unsupported, and 3 Missing core claims. | TDG is retained as supplemental work because it missed the 24-hour window. CPRT's separate additional checks record 6 Correct and 2 Unsupported. |
| 2026-12-01 | Record the fresh-clone README test as Brody Oliver's independent run. | Brody, who did not write the README, completed the full fresh-clone test, generated a new company report, and produced the saved Copart verified report. | Brody confirmed that he completed the test without assistance. The retained record does not identify the new-report ticker or its full-run command. |
| 2026-12-01 | Record CPRT as the Week 7 live report. | Item 2.02 8-K `0001193125-26-482831`, Exhibit 99.1, was accepted at 6:30:40 AM Eastern. The corrected LSEG-source run is commit `416c231`, at 9:03:49 AM Eastern. | The LSEG Summary of Value PDF has no Daily Value Traded field, so the worksheet has no liquidity result. |

## Required public-work disclosure before submission

This is a learning exercise, not financial advice.

AI assistance: Codex and Gemini. I verified the sources myself; the judgments are mine.

Any remaining errors are my own.
