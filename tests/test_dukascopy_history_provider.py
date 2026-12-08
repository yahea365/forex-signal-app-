import lzma, struct
from datetime import datetime, timezone
from app.dukascopy_history_provider import _decode_day, _aggregate

def test_bi5_decoder_uses_big_endian_mid_price_and_day_offset():
    raw=struct.pack(">IIIff",1000,108010,108000,1.0,1.0)
    base=int(datetime(2026,1,1,tzinfo=timezone.utc).timestamp()*1000)
    ticks=_decode_day(lzma.compress(raw),base)
    assert ticks==[(base+1000,1.08005)]

def test_aggregate_returns_only_closed_candles():
    ticks=[(1000,1.0),(2000,1.1),(901000,1.2)]
    bars=_aggregate(ticks,900000,900000+900000-1)
    assert len(bars)==1
    assert bars[0]["open"]==1.0
    assert bars[0]["high"]==1.1
    assert bars[0]["close"]==1.1
    assert bars[0]["complete"] is True
