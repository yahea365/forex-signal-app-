import pytest

from workspace_agent.config import Settings


def test_signal_sink_accepts_only_the_existing_v4_scan_route(tmp_path):
    settings = Settings(
        signal_sink_enabled=True,
        signal_sink_url="https://elia-quant.example/api/research-agent/scan",
        signal_sink_token="service-token",
        database_path=str(tmp_path / "agent.sqlite3"),
        interval_seconds=60,
    )
    settings.validate()


def test_signal_sink_rejects_the_obsolete_get_route(tmp_path):
    settings = Settings(
        signal_sink_enabled=True,
        signal_sink_url="https://elia-quant.example/api/quant/research-agent/signals",
        signal_sink_token="service-token",
        database_path=str(tmp_path / "agent.sqlite3"),
        interval_seconds=60,
    )
    with pytest.raises(ValueError):
        settings.validate()


def test_card_sink_accepts_only_the_research_ingest_route(tmp_path):
    settings = Settings(
        card_sink_enabled=True,
        card_sink_url="https://elia-quant.example/api/quant/research-agent/ingest",
        card_sink_token="ingest-token",
        database_path=str(tmp_path / "agent.sqlite3"),
        interval_seconds=60,
    )
    settings.validate()
