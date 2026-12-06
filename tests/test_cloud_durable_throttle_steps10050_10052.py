from concurrent.futures import ThreadPoolExecutor
from app.durable_request_throttle import SQLiteSlidingWindowLimiter


def test_durable_throttle_survives_restart_and_hides_peer(tmp_path):
    path = tmp_path / "rate.sqlite3"
    clock = [1000.0]
    first = SQLiteSlidingWindowLimiter(path, clock=lambda: clock[0])
    assert first.check(("192.0.2.10", "/api/scan/now"), limit=2, window_seconds=60) == (True, 0)
    assert first.check(("192.0.2.10", "/api/scan/now"), limit=2, window_seconds=60) == (True, 0)
    second = SQLiteSlidingWindowLimiter(path, clock=lambda: clock[0])
    admitted, retry = second.check(("192.0.2.10", "/api/scan/now"), limit=2, window_seconds=60)
    assert admitted is False and retry >= 1
    assert "192.0.2.10" not in path.read_text(errors="ignore")
    metrics = second.metrics()
    assert metrics["routes"]["/api/scan/now"]["blocked_24h"] == 1
    assert metrics["client_identifiers_stored"] == "sha256_only"


def test_durable_throttle_serializes_concurrent_requests(tmp_path):
    limiter = SQLiteSlidingWindowLimiter(tmp_path / "rate.sqlite3")
    def attempt(_):
        return limiter.check(("198.51.100.4", "/api/scan/start"), limit=3, window_seconds=60)[0]
    with ThreadPoolExecutor(max_workers=12) as pool:
        outcomes = list(pool.map(attempt, range(12)))
    assert sum(outcomes) == 3


def test_durable_throttle_expires_old_window(tmp_path):
    now = [100.0]
    limiter = SQLiteSlidingWindowLimiter(tmp_path / "rate.sqlite3", clock=lambda: now[0])
    assert limiter.check(("peer", "/route"), limit=1, window_seconds=10)[0]
    assert not limiter.check(("peer", "/route"), limit=1, window_seconds=10)[0]
    now[0] += 11
    assert limiter.check(("peer", "/route"), limit=1, window_seconds=10)[0]


def test_durable_throttle_capacity_fails_closed(tmp_path):
    limiter = SQLiteSlidingWindowLimiter(tmp_path / "rate.sqlite3", max_events=100)
    for i in range(100):
        assert limiter.check((f"peer-{i}", "/route"), limit=10, window_seconds=60)[0]
    admitted, retry = limiter.check(("new-peer", "/route"), limit=10, window_seconds=60)
    assert admitted is False and retry == 60


def test_restore_drill_is_non_destructive(tmp_path, monkeypatch):
    import importlib.util
    import sqlite3
    script = __import__("pathlib").Path(__file__).resolve().parents[1] / "scripts" / "cloud_restore_drill.py"
    spec = importlib.util.spec_from_file_location("cloud_restore_drill_test", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = tmp_path / "production.sqlite3"
    with sqlite3.connect(source) as con:
        con.execute("CREATE TABLE sample(value TEXT)")
        con.execute("INSERT INTO sample VALUES ('preserve-me')")
    monkeypatch.setattr(module, "database_path", lambda: source)
    import operational_storage
    monkeypatch.setattr(operational_storage, "database_path", lambda: source)
    result = module.run()
    assert result["status"] == "PASS"
    assert result["source_modified"] is False
    with sqlite3.connect(source) as con:
        assert con.execute("SELECT value FROM sample").fetchone()[0] == "preserve-me"
