import asyncio

import pytest
from fastapi import HTTPException


def test_manual_scan_rate_limit_returns_retry_after(monkeypatch):
    from app.quant_lab import api

    monkeypatch.setattr(
        api._manual_scan_limiter,
        "check",
        lambda *args, **kwargs: (False, 17),
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(api.quant_scan_now())

    assert exc.value.status_code == 429
    assert exc.value.headers["Retry-After"] == "17"
    assert "چرخه خودکار همچنان فعال است" in exc.value.detail
