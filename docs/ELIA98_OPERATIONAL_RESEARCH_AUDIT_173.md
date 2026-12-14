# ELIA98 Operational Research Audit — AUDIT-173

Date: 2026-12-14  
Branch: `feature/elia98-isolated-module-20261213`  
Scope: historical tick preservation and fail-closed replay preparation. No production merge or deployment.

## 173.1 — Dukascopy archive evidence

The existing Dukascopy BI5 decoder converted each record to a midpoint:
`(ask + bid) / 2`. That is acceptable for midpoint candle construction, but insufficient for executable-side replay and the AUDIT-160/162 label contract.

Added a separate decoder and iterator:
- `_decode_day_bid_ask` preserves bid, ask, provider event timestamp, volumes, symbol and stable per-record tick ID.
- `iter_dukascopy_bid_ask_ticks` downloads and yields one day at a time, keeping memory bounded.
- JPY point scaling is handled separately from non-JPY pairs.
- Ticks after the requested as-of timestamp are excluded.
- Existing midpoint candle builders remain unchanged.
- The archive's historical system-availability timestamp is explicitly `None`; the code marks it `UNKNOWN_ARCHIVE_RETRIEVAL_TIME`.

The archive iterator is not yet a live-data ingestion path and does not establish historical feed-arrival latency.

## 173.2 — Historical availability cannot be guessed

Added `app/quant_lab/elia98/tick_replay.py`.

Raw archive ticks can be converted into the existing Quote contract only when a per-tick availability map is supplied. Missing availability evidence raises `HISTORICAL_TICK_AVAILABILITY_UNRESOLVED`. Availability earlier than event time is rejected by Quote validation.

This deliberately prevents the common but invalid shortcut of setting historical availability equal to event time. The entry selector then chooses by observed availability order, not provider event-time order.

## 173.3 — First-touch replay on executable-side ticks

Added `first_touch_on_tick_stream`. It evaluates BUY barriers on Bid and SELL barriers on Ask, starts strictly after entry time, and reports a price-touch outcome only (never a fill). It distinguishes:
- `STOP_TOUCH`
- `TARGET_TOUCH`
- `NO_TOUCH`
- `NO_OBSERVATION`
- `AMBIGUOUS_SAME_TIMESTAMP` when opposing barriers are observed at the same millisecond without reliable within-timestamp ordering.

## 173.4 — Software tests and CI

Tests cover:
- raw bid and ask preservation;
- bid/ask volume fields;
- EURUSD and USDJPY point scaling;
- day-bounded iteration and future-tick exclusion;
- missing availability rejection;
- explicit availability conversion;
- selection by arrival/availability order;
- invalid availability-before-event rejection;
- BUY Bid / SELL Ask first-touch semantics;
- same-millisecond opposing barrier ambiguity;
- distinction between no observation and no touch.

The first iterator test failed because its fixture timestamp was noon while the second sample was only five seconds after midnight; both samples were correctly in the past. The fixture was corrected to 00:00:03. This was a test-fixture error, not a production timestamp bug. The corrected fixture commit `dbf4a8e44f16ed642bbf888061904253d2281710` reached the pytest step successfully; Docker image build was still running when checked. The expanded same-timestamp replay tests were added afterward and their CI run is pending.

## Status

- Raw historical Bid/Ask decoding: IMPLEMENTED on isolated branch.
- Bounded archive iterator: IMPLEMENTED on isolated branch.
- Availability evidence gate: IMPLEMENTED on isolated branch.
- Tick-based first-touch price labels: IMPLEMENTED on isolated branch; CI pending.
- Historical availability/latency reconstruction: NOT AVAILABLE / NOT EXECUTED.
- Fill probability, OOS, and economic evaluation: NOT EXECUTED.
- Scientific acceptance: NOT ACCEPTED.
- Existing midpoint candle path and ELIA QUANT core: unchanged.
