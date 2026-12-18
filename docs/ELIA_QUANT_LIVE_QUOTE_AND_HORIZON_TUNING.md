# ELIA QUANT — live quote review and horizon tuning

This change is isolated from the production service until reviewed and explicitly deployed.

## Live outcome review

Workspace signal history is refreshed from the latest validated quote snapshot when the history endpoint is read.

- BUY exits/targets are checked against Bid.
- SELL exits/targets are checked against Ask.
- A quote without a usable timestamp, with invalid Bid/Ask, or older than the configured maximum age is ignored. Missing/stale data is never recorded as a no-touch.
- Default maximum quote age is 90,000 ms. It can be adjusted with `ELIA_SIGNAL_REVIEW_MAX_QUOTE_AGE_MS` (bounded to 5,000–180,000 ms).
- TP1/TP2/TP3 touches and SL touches are timestamped and retained. A later stop after TP1/TP2 is recorded as a partial-stop outcome, not erased or misreported as a clean win.
- The method is `LIVE_BID_ASK_QUOTE`. A touch is not proof of a broker fill or realized P/L; execution remains disabled.

## Independent Swing and Multi-Day sensitivity

Only the additive FX MoE Swing and Multi-Day overlay is tuned here. The Scalp engine and its entry filters are not modified.

| Environment variable | Default | Meaning |
|---|---:|---|
| `ELIA_QUANT_SWING_MIN_BARS` | 30 | Minimum H1 and H4 bars |
| `ELIA_QUANT_SWING_SCORE_MIN` | 0.10 | Minimum absolute cost-adjusted Swing score |
| `ELIA_QUANT_MULTI_DAY_MIN_BARS` | 30 | Minimum H4 and D1 bars |
| `ELIA_QUANT_MULTI_DAY_SCORE_MIN` | 0.10 | Minimum absolute cost-adjusted Multi-Day score |

The minimum bar setting is bounded to 30–500 and the score threshold to 0.00–0.95. A zero score is always ignored because it has no directional information. Defaults reduce the previous 35-bar / 0.20-score cutoffs; this is intentionally more permissive, not stricter. Missing DXY, news, or volume experts remain non-veto conditions.

These settings are independent per horizon. Changing Swing does not change Multi-Day, and neither changes Scalp. The diagnostics response reports the active settings. Tuning must be evaluated against historical and out-of-sample results before any production change.

## Horizon-specific Meta-Controller promotion

The promotion gate also has independent settings so a Swing/Multi-Day candidate is not generated permissively and then hidden by the Scalp promotion threshold.

| Environment variable | Default | Meaning |
|---|---:|---|
| `ELIA_QUANT_SWING_ACTIVE_SCORE_THRESHOLD` | 2.30 | Swing promotion score |
| `ELIA_QUANT_SWING_ACTIVE_UNCERTAINTY_MAX` | 0.75 | Maximum Swing uncertainty |
| `ELIA_QUANT_SWING_REQUIRE_CORROBORATION` | false | Require a second technical engine for Swing |
| `ELIA_QUANT_MULTI_DAY_ACTIVE_SCORE_THRESHOLD` | 2.30 | Multi-Day promotion score |
| `ELIA_QUANT_MULTI_DAY_ACTIVE_UNCERTAINTY_MAX` | 0.75 | Maximum Multi-Day uncertainty |
| `ELIA_QUANT_MULTI_DAY_REQUIRE_CORROBORATION` | false | Require a second technical engine for Multi-Day |

Scalp continues to use the existing `ELIA_QUANT_ACTIVE_SCORE_THRESHOLD` and `ELIA_QUANT_ACTIVE_UNCERTAINTY_MAX` settings (defaults 3.50 and 0.50) and retains its original two-engine corroboration requirement unchanged. No automatic execution is enabled by promotion; this only affects visibility/state in the signal review workflow. Existing hard integrity checks remain in force for every horizon.

The quote review runs whenever the validated market snapshot refreshes (default market poll interval: 60 seconds, subject to provider freshness) and again when the history endpoint is read. It is current-quote based, not closed-candle based, but it is not a broker tick-by-tick fill feed. Stale or undated quotes are ignored.
