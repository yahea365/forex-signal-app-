# ELIA QUANT NEWS INTELLIGENCE V1

Five research components: NEWS-DRIFT (pre-news OFI/candle/VWAP), NEWS-FREEZE (T-1 to T+3), NEWS-JUMP (2x ATR M5 jump), NEWS-RETRACE (OU/half-life/retracement), NEWS-CONTINUATION (Hawkes intensity and CUSUM).

The engine is shadow-only. It does not create orders, size positions, veto baseline signals, or change Meta-Controller decisions. Pre-news OFI requires genuine bid/ask quote sizes; the current read-only market bridge does not supply these, so the module reports MISSING_REAL_BID_ASK_SIZE and does not fabricate an OFI signal. M5 OHLCV may also lack volume, in which case volume-decline confirmation remains false. Historical hit rates in the proposal are hypotheses, not validated ELIA QUANT performance claims.

API output is attached to automatic analysis under `news_intelligence` and exposed at `GET /api/quant/news-intelligence/latest`. Events are filtered to high-impact USD/EUR/GBP and timestamps are interpreted in UTC. All price outcomes are research references; no live trade execution is enabled.
