"""Configuration for the isolated ELIA research worker."""
from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Settings:
    readonly_base_url: str = os.getenv("ELIA_QUANT_READONLY_BASE_URL", "").strip().rstrip("/")
    readonly_token: str = os.getenv("ELIA_QUANT_READONLY_TOKEN", "").strip()
    database_path: str = os.getenv("ELIA_AGENT_DB_PATH", "/data/elia_research.sqlite3")
    signal_sink_url: str = os.getenv("ELIA_QUANT_SIGNAL_SINK_URL", "").strip()
    # This is a separate capability token, scoped by the API to POST /api/research-agent/scan.
    signal_sink_token: str = os.getenv("ELIA_QUANT_SIGNAL_SINK_TOKEN", "").strip()
    signal_sink_enabled: bool = os.getenv("ELIA_AGENT_SIGNAL_SINK_ENABLED", "false").strip().lower() == "true"
    card_sink_url: str = os.getenv("ELIA_QUANT_CARDS_SINK_URL", "").strip()
    # This is a separate capability token, scoped by the API to POST /api/quant/research-agent/ingest.
    card_sink_token: str = os.getenv("ELIA_QUANT_CARDS_SINK_TOKEN", "").strip()
    card_sink_enabled: bool = os.getenv("ELIA_AGENT_CARDS_SINK_ENABLED", "false").strip().lower() == "true"
    interval_seconds: int = max(60, int(os.getenv("ELIA_AGENT_INTERVAL_SECONDS", "60")))
    request_timeout_seconds: float = min(30.0, max(2.0, float(os.getenv("ELIA_AGENT_TIMEOUT_SECONDS", "15"))))
    telegram_enabled: bool = os.getenv("TELEGRAM_ENABLED", "").strip().lower() == "true"
    dry_run: bool = os.getenv("ELIA_AGENT_DRY_RUN", "true").strip().lower() != "false"
    symbols: tuple[str, ...] = ("EURUSD", "GBPUSD", "USDJPY")
    timeframes: tuple[str, ...] = ("M5", "M15", "H1", "H4", "D1")

    def validate(self) -> None:
        if not self.readonly_base_url:
            raise ValueError("ELIA_QUANT_READONLY_BASE_URL is required; no public feed fallback is allowed.")
        parsed = urlsplit(self.readonly_base_url)
        if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1"}:
            raise ValueError("Read-only ELIA QUANT endpoint must use HTTPS.")
        if (not parsed.hostname or parsed.username or parsed.password or parsed.query
                or parsed.fragment or parsed.path not in ("", "/")):
            raise ValueError("ELIA_QUANT_READONLY_BASE_URL must be a bare HTTPS origin without a path.")
        if not self.readonly_token:
            raise ValueError("ELIA_QUANT_READONLY_TOKEN is required.")
        if self.interval_seconds < 60:
            raise ValueError("Agent interval must be at least 60 seconds.")
        if self.signal_sink_enabled:
            sink = urlsplit(self.signal_sink_url)
            if (sink.scheme != "https" or not sink.hostname or sink.username or sink.password
                    or sink.path != "/api/research-agent/scan" or sink.query or sink.fragment):
                raise ValueError("Signal sink must be the exact HTTPS ELIA QUANT POST /api/research-agent/scan route.")
            if not self.signal_sink_token:
                raise ValueError("ELIA_QUANT_SIGNAL_SINK_TOKEN is required when the signal sink is enabled.")
        if self.card_sink_enabled:
            sink = urlsplit(self.card_sink_url)
            if (sink.scheme != "https" or not sink.hostname or sink.username or sink.password
                    or sink.path != "/api/quant/research-agent/ingest" or sink.query or sink.fragment):
                raise ValueError("Card sink must be the exact HTTPS ELIA QUANT research-agent ingest route.")
            if not self.card_sink_token:
                raise ValueError("ELIA_QUANT_CARDS_SINK_TOKEN is required when the card sink is enabled.")
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
