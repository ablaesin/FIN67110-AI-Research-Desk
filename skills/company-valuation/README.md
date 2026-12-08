# Company-specific FCFF valuation

This is a deterministic Phase 2 engine for profitable nonfinancial companies. It does not replace `skills/spinoff-worksheet/worksheet.py`, which remains the course worksheet benchmark and its historical output remains unchanged.

Required inputs are all dated and sourced: operating income, a profitable-company effective tax rate, D&A, capex, two operating-working-capital balances, cash, total debt, noncontrolling interests, other material claims, diluted shares, beta, Treasury rate, equity risk premium, pre-tax cost of debt, and market equity value. Missing inputs stop the valuation. Zero is accepted only when a dated filing or market source explicitly reports zero.

Operating working capital is current operating assets less current operating liabilities. It excludes cash, debt, marketable financing assets, income taxes payable, customer financing, and other financing balances. A company with material mortgage or finance operations needs a reviewed operating/finance separation before use.

The engine calculates NOPAT + D&A − capex − change in operating working capital, then discounts FCFF to enterprise value. It adds cash and subtracts total debt, noncontrolling interests, and other claims before dividing by dated diluted shares. It does not silently use weighted-average EPS shares as current diluted shares.

Discount rate: cost of equity is CAPM. WACC uses dated market equity value and debt weights, an explicit cost of debt, and the sourced tax rate. `matched_return_beta` accepts only matched adjusted-close or total-return return series. A plain close series must not be mixed with a total-return benchmark.

Scenarios use three years of observed revenue, margin, and FCFF history, with bounded five-year growth and terminal growth of 1.5%, 2.0%, and 2.5%. A dated management guidance input can temper the base five-year growth rate; it cannot set terminal growth. These are forecast assumptions, not filing facts. The output also includes sensitivity values and a reverse-DCF diagnostic.

LSEG Workspace investigation: `TR.WACCBeta` is a calculated beta that LSEG describes as an input to CAPM/WACC. `TR.BETAWKLYADJ2Y` is a two-year adjusted weekly beta field. Export the field name, extraction date, benchmark and lookback definition with the value. Workspace also publishes a Company Beta Types - Historical template that calculates beta from historical company and index prices. If the reported-field metadata is incomplete, export one matched, adjusted-price or total-return series for the company and benchmark and calculate beta with `matched_return_beta`. The existing LSEG workbook import contains close and daily value traded, not the benchmark return history or beta needed for WACC, so it is not enough on its own.

Known Phase 2 limitation: TOL has a material mortgage subsidiary and large homebuilding inventory. The saved filing separates mortgage loans held for sale and mortgage-company debt, but an automated generic operating-working-capital classification must not assume these are ordinary nonfinancial balances. It needs an explicit reviewed classification before this engine produces a live TOL valuation. KO's 2025 working-capital cash-flow line also includes a large acquisition-contingent-consideration payment. It must be normalized with a dated filing note before it is used as a steady-state FCFF assumption.
