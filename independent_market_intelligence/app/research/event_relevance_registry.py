"""Versioned, append-only registry for instrument-specific event exposure maps."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
import json
import sqlite3
from typing import Any

from .adaptive_market_intelligence import InstrumentEventRelevanceProfile


def _utc(value: str | datetime) -> datetime:
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(
            str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("EVENT_RELEVANCE_REGISTERED_AT_INVALID") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("EVENT_RELEVANCE_REGISTERED_AT_TIMEZONE_REQUIRED")
    return parsed.astimezone(timezone.utc)


class SQLiteEventRelevanceRegistry:
    """Persist exact profile versions; never overwrite or auto-select a newer version."""

    def __init__(self, database_path: str = ":memory:"):
        self._db = sqlite3.connect(database_path)
        self._db.row_factory = sqlite3.Row
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS instrument_event_relevance_profiles (
                profile_id TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                version TEXT NOT NULL,
                registered_at TEXT NOT NULL,
                profile_json TEXT NOT NULL,
                profile_sha256 TEXT NOT NULL,
                UNIQUE (symbol, version)
            )
        """)
        self._db.executescript("""
            CREATE TRIGGER IF NOT EXISTS instrument_event_profiles_no_update
            BEFORE UPDATE ON instrument_event_relevance_profiles
            BEGIN SELECT RAISE(ABORT, 'EVENT_RELEVANCE_REGISTRY_APPEND_ONLY'); END;
            CREATE TRIGGER IF NOT EXISTS instrument_event_profiles_no_delete
            BEFORE DELETE ON instrument_event_relevance_profiles
            BEGIN SELECT RAISE(ABORT, 'EVENT_RELEVANCE_REGISTRY_APPEND_ONLY'); END;
        """)
        self._db.commit()

    def register(self, profile: InstrumentEventRelevanceProfile,
                 registered_at: str | datetime) -> str:
        if not isinstance(profile, InstrumentEventRelevanceProfile):
            raise ValueError("EVENT_RELEVANCE_PROFILE_TYPE_INVALID")
        profile.validate(require_approval=True)
        timestamp = _utc(registered_at).isoformat()
        payload = asdict(profile)
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                               allow_nan=False)
        digest = sha256(canonical.encode("utf-8")).hexdigest()
        try:
            self._db.execute("""
                INSERT INTO instrument_event_relevance_profiles
                (profile_id, symbol, version, registered_at, profile_json, profile_sha256)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (profile.profile_id, profile.symbol, profile.version,
                  timestamp, canonical, digest))
            self._db.commit()
        except sqlite3.IntegrityError as exc:
            self._db.rollback()
            raise ValueError("EVENT_RELEVANCE_PROFILE_VERSION_ALREADY_REGISTERED") from exc
        return digest

    def profiles(self) -> tuple[InstrumentEventRelevanceProfile, ...]:
        rows = self._db.execute("""
            SELECT profile_id, profile_json, profile_sha256
            FROM instrument_event_relevance_profiles ORDER BY symbol, version
        """).fetchall()
        result = []
        for row in rows:
            canonical = row["profile_json"]
            if sha256(canonical.encode("utf-8")).hexdigest() != row["profile_sha256"]:
                raise ValueError("EVENT_RELEVANCE_PROFILE_HASH_MISMATCH")
            data = json.loads(canonical)
            for key in ("relevant_currencies", "impact_levels", "event_categories"):
                data[key] = tuple(data.get(key, ()))
            profile = InstrumentEventRelevanceProfile(**data)
            profile.validate(require_approval=True)
            if profile.profile_id != row["profile_id"]:
                raise ValueError("EVENT_RELEVANCE_PROFILE_ID_MISMATCH")
            result.append(profile)
        return tuple(result)

    def get(self, symbol: str, version: str) -> InstrumentEventRelevanceProfile:
        matches = [profile for profile in self.profiles()
                   if profile.symbol == symbol and profile.version == version]
        if len(matches) != 1:
            raise ValueError("EVENT_RELEVANCE_PROFILE_NOT_FOUND_OR_AMBIGUOUS")
        return matches[0]

    def close(self) -> None:
        self._db.close()
