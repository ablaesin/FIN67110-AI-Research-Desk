# Final stabilization validation record

This record separates live work from output-only checks. A replay does not collect
new SEC, WRDS, or model evidence. A resume reuses only validated saved evidence and
completed roles after a temporary failure.

AMC addendum: fresh run `amc-20261211T182158Z` passed both hooks. Its loss-maker
revenue-to-profitability valuation produced a non-positive equity value after the
reported net-debt bridge. The desk now records this as a valuation limitation and
completes the report. It does not fabricate a valuation or recommendation.

| Run | Type | Result | Notes |
|---|---|---|---|
| `cat-20261211T165840Z` | Fresh ticker-only | Both hooks passed | CAT valuation is $294.66 / $312.96 / $366.59 versus $713.38. The report records the large market-premium review. |
| `xom-20261211T171819Z` | Fresh ticker-only | Both hooks passed | SEC historical ticker resolution selected Exxon Mobil Corp, CIK 0000034088, after the current XOM issuer record had no usable annual history. |
| `wmt-20261211T173026Z` | Fresh ticker-only | Both hooks passed | Retail case. |
| `pfe-20261211T173250Z` | Fresh ticker-only | Both hooks passed | Healthcare case. The SEC filing history available to this run ended in 2023, so its valuation is a dated historical result, not a current-price target. |
| `f-20261211T173446Z` | Fresh ticker-only | Both hooks passed | Auto case. Its saved peer history is old and materially different across peers; treat its displayed relative-multiple result as a limitation requiring human review. |
| `amzn-20261211T155250Z-replay-20261211T165834Z` | Replay | Both hooks passed | Rebuilt only from saved evidence. A formula-labelled capex/operating-cash-flow calculation now supports the previously rejected 94.48% statement. |
| `snow-20261211T150123Z-resumed-20261211T164124Z` | Resumed | Agent stages completed | The later replay `snow-20261211T150123Z-resumed-20261211T164124Z-replay-20261211T165225Z` passed both hooks. |

Checks performed after the stabilization commits:

- Full test suite: 85 tests passed.
- Fresh source clone: 85 tests passed using the tracked source and the existing local virtual environment.
- HTTP website smoke test: home page plus CAT and XOM Overview pages loaded; saved Overview and final-report ratings matched the structured valuation recommendation for CAT, XOM, WMT, PFE, F, and the AMZN replay.

The HTTP smoke test does not establish visual browser interaction, animation behavior, or Spotify behavior. Those need a human browser test before a final push.

## Remaining review items

- Do not treat a stale Compustat historical-multiple series as a current peer estimate. The report exposes the period range and the consistency-review trigger, but a reviewer must decide whether the available history is representative.
- The desk retains strict refusal where SEC cannot identify one exact historical issuer, where no verified Exhibit 99.1 exists, or where a required authorized market input is unavailable.
- Permanent GitHub links for the final stabilization commits cannot be written until the team approves and pushes those commits.
