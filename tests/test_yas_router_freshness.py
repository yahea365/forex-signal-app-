import pandas as pd
import pytest
from fastapi import HTTPException

from app.quant_lab.yas.router import _ensure_fresh_closed_frame


@pytest.mark.parametrize(
    ("timeframe", "duration_ms"),
    [("M5", 300_000), ("H1", 3_600_000), ("H4", 14_400_000)],
)
def test_yas_accepts_recent_confirmed_closed_bar(timeframe, duration_ms):
    start_ms = 1_800_000_000_000
    frame = pd.DataFrame(
        {"close": [1.1]},
        index=pd.to_datetime([start_ms], unit="ms", utc=True),
    )
    _ensure_fresh_closed_frame(frame, timeframe, start_ms + duration_ms + duration_ms)


def test_yas_rejects_bar_not_yet_closed():
    start_ms = 1_800_000_000_000
    frame = pd.DataFrame(
        {"close": [1.1]},
        index=pd.to_datetime([start_ms], unit="ms", utc=True),
    )
    with pytest.raises(HTTPException) as exc:
        _ensure_fresh_closed_frame(frame, "M5", start_ms + 299_999)
    assert exc.value.detail == "LATEST_M5_BAR_NOT_CONFIRMED_CLOSED"


def test_yas_rejects_stale_bar():
    start_ms = 1_800_000_000_000
    frame = pd.DataFrame(
        {"close": [1.1]},
        index=pd.to_datetime([start_ms], unit="ms", utc=True),
    )
    with pytest.raises(HTTPException) as exc:
        _ensure_fresh_closed_frame(frame, "H1", start_ms + 4 * 3_600_000 + 1)
    assert exc.value.detail == "LATEST_H1_BAR_STALE"
