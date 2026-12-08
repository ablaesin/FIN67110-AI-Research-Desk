# KO and TOL Phase 3 input register

This is a valuation-input register, not a new submitted report. All dollar amounts below are USD. Values must be available by the stated saved-run information cutoff before a future valuation uses them.

## KO

- Information cutoff and observed price: October 27, 2026. The saved LSEG export selected the October 26 regular-session close of `$92.70`.
- FY2025 operating income: `$13.762B`; effective tax rate: `17.8835%`; D&A: `$1.050B`; capex: `$2.112B`. Source: [2025 10-K](https://www.sec.gov/Archives/edgar/data/21344/000162828026010047/ko-20251231.htm), filed February 20, 2026.
- Fairlife normalization: exclude the `$6.173B` milestone liability from the 2024 accounts-payable comparison. The 10-K says it was paid in March 2025 and that the accounts-payable change was primarily the payment. It is acquisition consideration, not operating working capital.
- Debt: `$45.492B` at December 31, 2025, from loans and notes payable, current maturities, and long-term debt. The prior total was `$44.522B`. Interest expense of `$1.654B` divided by average reported debt gives a disclosed-data proxy for pre-tax cost of debt of `3.675%`. This proxy includes interest-rate effects and must be labeled as such.
- Current common shares: `4,300,723,069`, dated December 31, 2025. This is a current share count, not the annual weighted-average diluted EPS denominator. The saved price times this share count gives an observed market-equity proxy of `$398.677B`.
- Public market inputs: 10-year Treasury `5.00%` on October 26, 2026 from [FRED DGS10](https://fred.stlouisfed.org/series/DGS10). The nearest prior Damodaran US implied ERP is `3.70%` on October 1, 2026, using the trailing-12-month cash-flow method; it must remain dated separately from the daily Treasury observation.
- Open: beta with stated benchmark/return convention; a supportable excess-cash definition; a reviewed normalized working-capital balance after other nonrecurring items and assets held for sale are considered.

## TOL

- Information cutoff and observed price: December 7, 2026. The saved LSEG export selected the December 7 regular-session close of `$144.64`.
- FY2025 operating income: `$1.720614B`; reported effective tax rate: `24.8%`; D&A: `$82.085M`; capex: `$86.195M`. Source: [2025 10-K](https://www.sec.gov/Archives/edgar/data/794170/000079417025000112/tol-20251031.htm), filed December 19, 2025.
- Reviewed core operating working capital: `$8.136593B` at October 31, 2025 and `$7.569785B` at October 31, 2024. It includes inventory, receivables/prepaids/other operating assets, customer deposits, accounts payable, and accrued expenses. The change is a `$566.808M` cash use. This classification needs a human review before live use because aggregate receivables/prepaids includes several activities.
- Provisional core FCFF: `$722.984M` = `$1.720614B × (1 − 24.8%) + $82.085M − $86.195M − $566.808M`. This is not a completed intrinsic valuation.
- Captive-finance pair: exclude `$200.816M` mortgage loans held for sale and `$150.000M` mortgage-company facility from core working capital. Add the loan asset as a non-operating financial asset and subtract the facility as debt in the equity bridge. The net financial asset is `$50.816M`.
- Total reported debt: `$2.787913B`. The debt-maturity table reports `4.68%` on `$1.990612B` fixed-rate debt and `5.37%` on `$797.301M` variable-rate debt. Its amount-weighted pre-tax cost of debt is `4.877%`.
- Current shares outstanding: `102.937M` at October 31, 2025. The balance sheet reports that amount issued and no treasury shares. The saved price times that count gives an observed market-equity proxy of `$14.889B`.
- Public market inputs: the latest FRED DGS10 observation available before the December 7 cutoff was `5.01%` on December 4, 2026. Damodaran reported a US implied ERP of `4.62%` on December 1, 2026.
- Open: beta with stated benchmark/return convention; reviewed treatment of homebuilding inventory, customer deposits, and unconsolidated-entity interests; and a dated current share count if the valuation date is later than the annual balance-sheet date.

## Beta export for one LSEG Workspace session

For `KO.N` and `TOL.N`, export `TR.WACCBeta`, `TR.CompanyMarketCapitalization`, `TR.CommonSharesOutstanding`, and the applicable valuation-date close. Retain the Data Item Browser definition, date, lookback, benchmark, and extraction timestamp. If `TR.WACCBeta` lacks enough methodology metadata, export monthly adjusted-close or total-return histories for `KO.N`, `TOL.N`, and `.SPX` from October 1, 2021 through each valuation date. Use the same frequency and corporate-action convention for all three. The engine estimates beta as covariance of matched returns divided by benchmark-return variance; this is transparent but may differ from LSEG's `TR.WACCBeta`, which uses a hierarchy of available lookback methods.
