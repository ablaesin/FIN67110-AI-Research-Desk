# Lab 09 — CRWV Three-Column Check

Partner-selected name: CoreWeave, Inc. (`CRWV`). The parts-alone column compares the saved
agent-team `report.md` and standalone `worksheet.md` in
`runs/crwv-20261119T134549Z`. The joined column is the saved `final_report.md` from the same
run. The filing check uses the FY 2025 10-K `0001769628-26-000104` and the documented LSEG
Workspace `CRWV.O` export. The raw vendor export is not in the repository. “Same” identifies
what the join did, not whether a filing supports the claim.

| Parts alone | Joined desk final report | Filing check and join change |
|---|---|---|
| **Revenue:** $5.13B | **Revenue:** $5.13B — same | 10-K `0001769628-26-000104`, XBRL `RevenueFromContractWithCustomerExcludingAssessedTax`: $5.131B; supported. The join did not change the figure. |
| **Operating income:** -$0.05B | **Operating income:** -$0.05B — same | 10-K, XBRL `OperatingIncomeLoss`: -$46M; supported. The join did not change the figure. |
| **Net income:** -$1.17B | **Net income:** -$1.17B — same | 10-K, XBRL `NetIncomeLoss`: -$1.167B; supported. The join did not change the figure. |
| **Operating margin:** -0.90% | **Operating margin:** -0.90% — same | Code calculation: -$46M / $5.131B = -0.8965%; supported. The join did not change the calculation. |
| **Cash from operations:** $3.06B; **capital expenditures:** $10.31B | **Free-cash-flow inputs:** $3.06B minus $10.31B — same inputs | 10-K, XBRL `NetCashProvidedByUsedInOperatingActivities`: $3.058B; `PaymentsToAcquirePropertyPlantAndEquipment`: $10.309B; supported. The join did not add a substituted owner-cash-flow figure. |
| **Owner cash flow:** not computed in the standalone worksheet | **Owner cash flow:** not computed — added by joining the unchanged worksheet | The historical evidence file does not preserve aligned income-tax expense and pre-tax income. The saved worksheet correctly did not substitute net income. This row records the limit; it is not a filing error. |
| **View:** not computed in the standalone worksheet | **View:** not computed — added by joining the unchanged worksheet | No annual owner-cash-flow value was available in the historical worksheet. The join made the limit visible and did not convert it into a valuation claim. |
| **Official pre-release close:** $60.77 on 2026-11-10 | **Official pre-release close:** $60.77 on 2026-11-10 — same | The worksheet names an LSEG Workspace `CRWV.O` Price History export. The earnings 8-K `0001769628-26-000461` was accepted at 4:05:53 PM Eastern, after the regular close. The raw export is unavailable for an independent recomputation; the join did not change the selected price. |
| **Liquidity:** median daily dollar volume $3.137B; purchase size allowed | **Liquidity:** same worksheet result — added by the joined worksheet | The historical worksheet names an LSEG export, but the raw file is unavailable for an independent recomputation. This run used a median measure, so it is not presented as the later 20-session average method. |
| **Peer operating margins:** VRT 17.89%; DELL 7.18%; EQIX 20.05% | **Peer operating margins:** same | The saved final-report verification table supports the three ratios with annual SEC facts. The join did not change peer periods or ratios. |
| **Recommendation:** Hold, provisional | **Recommendation:** Hold, provisional — same | The fallback report states that a qualitative review and audited valuation range were incomplete. The join preserved that limitation. |

## Result

The join preserved the filing-backed annual figures and the official close. It added the
standalone worksheet, including liquidity and its explicit owner-cash-flow and valuation limits.
It did not fill the missing tax inputs, replace owner cash flow with net income, or strengthen the
provisional recommendation.

## Current-method note

The current worksheet implementation derives after-tax operating income only when annual
operating income, income-tax expense, and pre-tax income come from the same annual filing. It
then calculates owner cash flow from after-tax operating income plus depreciation and amortization
minus capital expenditures. The historical CRWV run predates this implementation and does not
retain the two tax facts, so this review does not rewrite the saved run.
