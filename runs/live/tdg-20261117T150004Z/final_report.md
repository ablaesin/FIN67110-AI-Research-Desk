Filings read: latest_10k 0001260221-26-000077; latest_10q 0001260221-26-000053; earnings_release 0001260221-26-000073

TDG — filings: 10-K 0001260221-26-000077; 10-Q 0001260221-26-000053; earnings release 8-K 0001260221-26-000073

## Code verifier marks
| Claim | Mark | Correction and source |
|---|---|---|
| revenue | Correct | — |

## Model semantic marks
| Claim / Figure | Reported Value | Source | Status | Correction / Notes |
| :--- | :--- | :--- | :--- | :--- |
| Net sales (FY 2026) | $10,557,000,000 | `us-gaap:Revenues` (10-K) | Correct | Matches saved facts ($10,557 million). |
| EBITDA As Defined margin (Q4) | 53.0% | `EX-99.1` | Correct | Matches Table 2 of earnings release. |
| Organic growth (Q4) | 14% | `EX-99.1` | Correct | Matches earnings release text. |
| Acquisition of Prince & Izant | $1.07 billion | `EX-99.1` | Correct | Matches earnings release text ("approximately $1.07 billion in cash"). |
| Acquisition date (Prince & Izant) | September 28, 2026 | `EX-99.1` | Correct | Matches earnings release text. |
| Stock price | $1,218.85 | LSEG Workspace TDG.N | Correct | Matches `saved_facts.price`. |
| Operating Margin | 45.57% | `us-gaap:OperatingIncomeLoss` / `us-gaap:Revenues` | Correct | Calculation ($4,811M / $10,557M = 45.57%). |
| Free Cash Flow | $1,913,000,000 | Calculated ($2,187M - $274M) | Correct | Matches `ratios_calculated_in_code.free_cash_flow`. |
| Stockholders' equity | -$10,000,000,000 | `us-gaap:StockholdersEquity` (10-K) | Correct | Matches annual numbers equity (-$10,000 million). |
| Total liabilities | $37,921,000,000 | `us-gaap:Liabilities` (10-K) | Correct | Matches annual numbers liabilities ($37,921 million). |
| Current ratio | 2.90 | Calculated ($7,652M / $2,638M) | Correct | Matches calculated code ratio (2.90). |
| Current assets | $7,652,000,000 | `us-gaap:AssetsCurrent` (10-K) | Correct | Matches annual numbers current assets. |
| Current liabilities | $2,638,000,000 | `us-gaap:LiabilitiesCurrent` (10-K) | Correct | Matches annual numbers current liabilities. |
| Senior Secured Notes refinancing | $3.0 billion, 6.75%, 2035 | `EX-99.1` | Correct | Matches earnings release text. |
| Repurchase of existing notes | $1.8 billion, 6.75%, 2028 | `EX-99.1` | Correct | Matches earnings release text. |
| Capital return (Q4 share repurchases) | $943 million | `EX-99.1` | Correct | Matches earnings release text. |
| Shares repurchased (Q4) | 820,000 shares | `EX-99.1` | Correct | Matches earnings release text ("820 thousand shares"). |
| Average price per share (Q4 repurchases) | $1,150 | `EX-99.1` | Correct | Matches earnings release text. |


# Overview

TransDigm Group Incorporated (NYSE: TDG) is a leading global designer, producer, and supplier of highly engineered aircraft components for commercial and defense aerospace markets. In the fiscal year ended September 30, 2026, the company reported net sales of $10,557,000,000 (`us-gaap:Revenues`), representing a 20% increase from the prior year. The company's business model relies on proprietary aerospace components with high cost-of-failure applications.

# Market Positioning and Growth Outlook

TransDigm maintains strong competitive positioning, evidenced by a fourth-quarter EBITDA As Defined margin of 53.0% (`EX-99.1`). Growth is supported by both organic expansion—which reached 14% in the fourth quarter—and strategic acquisitions, such as the $1.07 billion purchase of Prince & Izant (“P&I”) on September 28, 2026 (`EX-99.1`). While the company shows strong top-line performance, future outlook is subject to potential risks, including unexpected deceleration in aerospace end markets or margin compression resulting from integration costs.

# Valuation Insights

As of the latest reporting, the company's stock price is $1,218.85. Financial metrics reflect a high-valuation profile:
* **Operating Margin:** 45.57% (`us-gaap:OperatingIncomeLoss` / `us-gaap:Revenues`).
* **Free Cash Flow:** $1,913,000,000 (calculated as $2,187,000,000 in net cash from operations minus $274,000,000 in capital expenditures).
* **Capital Structure:** The company reports negative stockholders' equity of $10,000,000,000 (`us-gaap:StockholdersEquity`) against total liabilities of $37,921,000,000.
* **Liquidity:** A current ratio of 2.90 (calculated from $7,652,000,000 in current assets and $2,638,000,000 in current liabilities) indicates sufficient short-term liquidity despite the leveraged balance sheet.

# Future Developments and Strategic Recommendations

TransDigm continues to utilize debt-funded capital allocation strategies. Recent activities include:
* **Debt Refinancing:** Issuance of $3.0 billion in 6.75% Senior Secured Notes maturing in 2035 to repurchase $1.8 billion of existing 6.75% Senior Secured Notes due 2028 (`EX-99.1`).
* **Capital Return:** $943 million returned to shareholders in Q4 through the repurchase of 820,000 shares at an average price of $1,150 per share (`EX-99.1`).
* **Recommendation:** Monitor the impact of the $3 billion in new notes on future net income and cash flow, as debt service costs remain a primary risk to long-term solvency.

# Investment Recommendation

**Recommendation:** Hold.

The investment case for TransDigm is characterized by a conflict between robust operational efficiency and financial risk. While the company demonstrates exceptional profit margins and strong revenue growth, its capital structure is highly leveraged, evidenced by $10 billion in negative stockholders' equity. Investors are advised to weigh the high profitability and pricing power against the inherent risks associated with a debt-heavy balance sheet.

## Worksheet view
# TDG worksheet

Run: tdg-20261117T150004Z
Method: lab06/worksheet-method.md

## Spinoff facts
parent: not applicable; not applicable
distribution ratio: not applicable; not applicable
distribution dates: not applicable
debt raised and cash to parent: not applicable
parent liabilities and restrictions: not applicable
Form 4 purchases, code P only: not applicable

## Filing facts
net income: $2,107,000,000; historic; 10-K 0001260221-26-000077; XBRL NetIncomeLoss, period 2026-09-30 [claim: annual_numbers.net_income]
capital expenditures: $274,000,000; historic; 10-K 0001260221-26-000077; XBRL PaymentsToAcquirePropertyPlantAndEquipment, period 2026-09-30 [claim: annual_numbers.capital_expenditures]
liabilities: $37,921,000,000; historic; 10-K 0001260221-26-000077; XBRL Liabilities, period 2026-09-30 [claim: annual_numbers.liabilities]
cash from operations: $2,187,000,000; historic; 10-K 0001260221-26-000077; XBRL NetCashProvidedByUsedInOperatingActivities, period 2026-09-30 [claim: annual_numbers.cash_from_operations]
depreciation and amortization: $445,000,000; historic; 10-K 0001260221-26-000077; XBRL DepreciationDepletionAndAmortization, period 2026-09-30 [claim: annual_numbers.depreciation_and_amortization]
diluted weighted-average shares: $57,600,000; historic; 10-K 0001260221-26-000077; XBRL WeightedAverageNumberOfDilutedSharesOutstanding, period 2026-09-30 [claim: annual_numbers.diluted_weighted_average_shares]

## Owner cash flow and value
owner cash flow: not computed; the method requires after-tax operating income, and net income is not substituted for that measure.
historical owner cash flow: not known
low case: not computed
middle case: not computed
price against low case: not computed
price: $1218.85 on 2026-11-09; LSEG Workspace TDG.N regular-close export; last close before the Nov. 10, 2026 pre-market release [price]

## Liquidity
median daily dollar volume: not known; purchase size: not determined; supply an official LSEG close-and-value-traded export with --market-file.

## Judgment
Offline test: no model call. Filing facts do not support a judgment.

## Release view
view: not computed; an annual owner-cash-flow value is not available.
conviction: Low / no action; worksheet-method conviction rule.

## Not known
- after-tax operating income
- median daily dollar volume
