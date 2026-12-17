"""Configuration for the isolated ELIA research worker."""
from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class Settings:
    readonly_base_url: str = os.getenv("ELIA_QUANT_READONLY_BASE_URL", "").strip().rstrip("/")
    readonly_token: str = os.getenv("ELIA_QUANT_READONLY_TOKEN", "").strip()
    database_path: str = os.getenv("ELIA_AGENT_DB_PATH", "/data/elia_research.sqlite3")
    interval_seconds: int = max(60, int(os.getenv("ELIA_AGENT_INTERVAL_SECONDS", "300")))
    request_timeout_seconds: float = min(30.0, max(2.0, float(os.getenv("ELIA_AGENT_TIMEOUT_SECONDS", "10"))))
    telegram_enabled: bool = os.getenv("TELEGRAM_ENABLED", "").strip().lower() == "true"
    dry_run: bool = os.getenv("ELIA_AGENT_DRY_RUN", "true").strip().lower() != "false"
    symbols: tuple[str, ...] = ("EURUSD", "GBPUSD")
    timeframes: tuple[str, ...] = ("M5", "M15", "H1", "H4", "D1")

    def validate(self) -> None:
        if not self.readonly_base_url:
            raise ValueError("ELIA_QUANT_READONLY_BASE_URL is required; no public feed fallback is allowed.")
        from urllib.parse import urlsplit
        parsed = urlsplit(self.readonly_base_url)
        if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1"}:
            raise ValueError("Read-only ELIA QUANT endpoint must use HTTPS.")
        if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("Invalid ELIA_QUANT_READONLY_BASE_URL.")
        if not self.readonly_token:
            raise ValueError("ELIA_QUANT_READONLY_TOKEN is required.")
        if self.interval_seconds < 60:
            raise ValueError("Agent interval must be at least 60 seconds.")
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
