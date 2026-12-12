from pathlib import Path

from app.quant_lab import auto_signal_history, observer


def test_signal_history_and_observer_share_wal_with_busy_timeout(tmp_path):
    db = str(Path(tmp_path) / "shared-signals.sqlite3")
    for module in (auto_signal_history, observer):
        connection = module._connect(db)
        try:
            assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
            assert connection.execute("PRAGMA busy_timeout").fetchone()[0] >= 30000
        finally:
            connection.close()
