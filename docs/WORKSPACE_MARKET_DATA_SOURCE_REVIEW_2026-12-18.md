# Workspace Market Data Source Review
Date: 2026-12-18
Branch: research/workspace-four-family-lab-20261218
Purpose: identify data sources needed for rigorous, family-specific validation. No dataset was downloaded by this review and no source is treated as approved merely because it is publicly reachable.

## Candidate sources reviewed

### FXCM public MarketData repository
- GitHub repository: https://github.com/fxcm/MarketData
- TickData README: https://github.com/fxcm/MarketData/blob/master/TickData/README.md
- CandleData README: https://github.com/fxcm/MarketData/blob/master/CandleData/README.md
- Public historical candle sample URLs are documented for M1, H1 and D1, for a list including EURUSD, GBPUSD and USDJPY; the repository states timestamp convention UTC.
- Important qualification: the README describes price points as indicative and based on the lowest spreads available exclusively on Active Trader accounts. It is not automatically equivalent to the user's broker execution feed.
- Source code and EULA/use terms must be reviewed before integrating or redistributing data. Keep data local or in private research artifacts as appropriate.

### Dukascopy Node downloader
- Documentation: https://www.dukascopy-node.app/download-free-forex-tick-data
- Documentation: https://www.dukascopy-node.app/downloading-tick-data
- Describes historical tick data with bid/ask and volumes, and M1 candles downloadable to CSV/JSON; instruments include EURUSD, GBPUSD and USDJPY.
- Example timestamps are Unix milliseconds UTC. Download coverage varies by instrument and timeframe. Weekend gaps are expected; missing/empty periods must not be forward-filled into synthetic candles.
- This is a downloader wrapper and not proof that data is identical to a specific broker feed. Pin package version, record source URL, time of retrieval, instrument/date range and SHA-256, and test against known samples before use.
- No JForex account is assumed or required by this research plan.

### Commercial Tick Data
- Product page: https://www.tickdata.com/product/historical-forex-data/
- Vendor describes tick-by-tick bid/ask, millisecond timestamps, M1 bars, broad instrument coverage and data validation/cleaning.
- Likely paid; only consider if current free/open data fails QA or if research budget/user approval permits. Vendor claims need independent QA.

### FXCM real-time / premium market data
- Market data page: https://www.fxcm.com/markets/algorithmic-trading/market-data/
- Describes live aggregated bid/ask feeds and historical products, plus premium sentiment, order-flow and volume offerings.
- Availability, API authorization, plan and terms need direct verification. Do not assume the user's account is connected.

## Reproducible one-day Dukascopy probe (no JForex account assumed)
The current CLI reference documents `dukascopy-node` 1.52.0 and requires Node.js 20+. The tool can export CSV candles with UTC Unix-millisecond timestamps, and bid/ask are separate price types. For a first, deliberately small probe, pin the package and download one stable weekday for each symbol and side; do not begin with a multi-year bulk request.

Example commands (choose a date confirmed as a trading day and preserve the original outputs):
```bash
npx --yes dukascopy-node@1.52.0 -i eurusd -from 2026-11-03 -to 2026-11-04 -t m1 -f csv -v -p bid --directory ./probe
npx --yes dukascopy-node@1.52.0 -i eurusd -from 2026-11-03 -to 2026-11-04 -t m1 -f csv -v -p ask --directory ./probe
```
Repeat for `gbpusd` and `usdjpy`. Verify the CLI flags against the pinned version before automation. Keep flat-candle inclusion explicit: Dukascopy Node defaults to omitting zero-volume flat candles; `--flats` includes them. Do not silently mix data downloaded with different flat settings.

The probe acceptance output should record package version, command line, instrument, side, requested/actual date range, row count, first/last timestamp, timestamp monotonicity, duplicate count, OHLC validity, flat count, zero-volume count (if downloaded), median/p95 bid-ask spread, and SHA-256 for each original file. Compare the same dates with the current CSV only after provider provenance and price-side conventions are known. A one-day successful download is only a parser/source-access check, not strategy validation.

## One-day sample probe completed
A one-day M1 bid/ask download was completed with pinned `dukascopy-node@1.52.0` for 2026-11-03, without a JForex account. The successful workflow and immutable sample artifact are recorded in [run 50370224998](https://github.com/yahea365/forex-signal-app-/actions/runs/50370224998). The parser audit returned `PASS_SAMPLE_PARSE_ONLY`:
| Instrument | Matched M1 rows | Median close spread | P95 close spread | Flat rows (bid/ask) |
|---|---:|---:|---:|---:|
| EURUSD | 1,439 | 0.3 pips | 0.7 pips | 5 / 5 |
| GBPUSD | 1,437 | 0.6 pips | 1.3 pips | 2 / 2 |
| USDJPY | 1,437 | 0.4 pips | 0.9 pips | 2 / 5 |

All six files had zero malformed OHLC rows, zero duplicate timestamps, complete bid/ask timestamp matching per symbol, and zero crossed open/close quotes. Each side had one non-one-minute interval during the requested date. Zero-volume rows were absent in this sample despite the volume column being requested; the observed flat bars therefore were not identified as zero-volume rows by this export.

This establishes that the public M1 bid/ask download and parser work for all three symbols. A follow-up comparison aggregated the M1 sample into complete M15 bars: all 95 overlapping EURUSD M15 bars and all 95 GBPUSD M15 bars matched the repository's existing bid and ask OHLC values exactly (0.0-pip absolute difference on open/high/low/close). USDJPY had no repository M15 pair to compare. Exact agreement is strong one-day source-consistency evidence, but it does **not** establish multi-year coverage, broker-equivalent pricing, executable spreads, tick-value correctness, or strategy profitability. The data must still be checked over a longer overlapping interval before ingestion.

## Prioritized data acquisition for four families
1. SCALP: tick or M1 bid/ask, then aggregate to M1/M5; use M15 only as an initial coarse screen. Need session spreads, execution delay, slippage and quote update coverage.
2. SWING: M15/H1 bid/ask; H4 aggregation only from contiguous full bars. Add overnight gaps, rollover spread and financing.
3. MULTI_DAY: H4/D1 or a validated lower timeframe resample; include swap/financing, weekend gaps, news gap risk and long-duration position costs.
4. FUTURE_TURNING_POINT: multi-timeframe data, future-path labels, volatility/session context; label turning zones only after future bars are known but ensure all predictors use information available at signal time. Prevent target leakage and retrospective pivot repainting.

## Data quality acceptance
- Source and terms recorded; immutable original retained; normalized copy generated with deterministic code.
- Symbol-specific pip precision/tick size, timestamp units/timezone and bid/ask side conventions verified.
- Exact duplicate, malformed OHLC, crossed quotes, missing timestamps, flat runs, spread outliers, market closure and daylight-saving effects separately counted.
- Compare overlapping time windows across at least two sources and quantify differences; do not merge sources invisibly.
- Verify that M1 bar construction (bid, ask or midpoint) and intrabar high/low conventions match the simulator's fill model.
- A source with suspiciously many identical bars or implausibly low spread is blocked pending provenance investigation.

## Practical decision
First candidate to test for no-account/no-JForex requirement is a small Dukascopy Node CSV download for EURUSD/GBPUSD/ USDJPY, alongside the FXCM public sample for cross-check. Do not ingest a bulk multi-year dataset until a one-day sample passes parser, timestamp, spread, duplicate and flat-bar QA. Live market observations are separate and require a connected quote feed; GitHub alone cannot supply current executable quotes.

## Research references
- FXCM historical public datasets: https://github.com/fxcm/MarketData
- Dukascopy Node tick/M1 data guide: https://www.dukascopy-node.app/download-free-forex-tick-data
- Dukascopy Node tick CSV schema: https://www.dukascopy-node.app/downloading-tick-data
- Tick Data historical Forex data: https://www.tickdata.com/product/historical-forex-data/
- FXCM data/API overview: https://www.fxcm.com/markets/algorithmic-trading/market-data/
