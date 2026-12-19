"""Normalize central-brain decisions into auditable shadow lifecycle events.

This adapter is intentionally pure: it never emits/trades signals and does not
mutate the central brain. Unknown or incomplete provenance is marked explicitly
rather than filled with guessed market metadata.
"""
from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from typing import Any, Iterable, Mapping

FAMILIES = {"SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT"}


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _first(mapping: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        value = mapping.get(key)
        if value is not None and value != "":
            return value
    return None


def _iso_timestamp(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat()


def _candidate_sources(result: Mapping[str, Any]) -> Iterable[tuple[str, Mapping[str, Any]]]:
    """Yield candidate-shaped records without assuming one private schema."""
    engine = _mapping(result.get("final_decision_engine"))
    collections = (
        ("final_decision_engine.decisions", engine.get("decisions")),
        ("final_decision_engine.candidates", engine.get("candidates")),
        ("decisions", result.get("decisions")),
        ("candidates", result.get("candidates")),
    )
    for source, records in collections:
        if isinstance(records, Mapping):
            records = records.values()
        if isinstance(records, (list, tuple)) or hasattr(records, "__iter__") and not isinstance(records, (str, bytes, Mapping)):
            for item in records:
                if isinstance(item, Mapping):
                    yield source, item


def normalize_central_result(
    result: Mapping[str, Any],
    *,
    snapshot_id: str | None = None,
    snapshot_timestamp: str | None = None,
    symbol: str | None = None,
    session: str | None = None,
    regime: str | None = None,
) -> list[dict[str, Any]]:
    """Convert actual central decision records to shadow events.

    Candidate-specific metadata takes precedence over explicitly supplied
    snapshot context. Missing timestamps/symbol/session/regime remain null.
    Records are deduplicated by stable candidate ID or a content fingerprint.
    """
    engine = _mapping(result.get("final_decision_engine"))
    context = _mapping(result.get("context"))
    engine_context = _mapping(engine.get("context"))
    seen: set[str] = set()
    events: list[dict[str, Any]] = []

    for source_path, raw in _candidate_sources(result):
        family = str(_first(raw, "family", "signal_family", "horizon") or "").upper()
        if family not in FAMILIES:
            continue
        candidate_id = _first(raw, "candidate_id", "signal_id", "id")
        side = str(_first(raw, "side", "direction", "action") or "").upper()
        if side not in {"BUY", "SELL", "LONG", "SHORT"}:
            side = None
        disposition = str(_first(raw, "disposition", "status", "decision", "verdict") or "UNSPECIFIED").upper()
        reason = _first(raw, "reason", "rejection_reason", "audit_reason")
        sym = _first(raw, "symbol", "pair", "instrument") or symbol
        sess = _first(raw, "session", "market_session") or session or _first(context, "session") or _first(engine_context, "session")
        reg = _first(raw, "regime", "market_regime") or regime or _first(context, "regime") or _first(engine_context, "regime")
        ts = _iso_timestamp(_first(raw, "snapshot_timestamp", "timestamp", "as_of") or snapshot_timestamp)
        snap = _first(raw, "snapshot_id", "market_snapshot_id") or snapshot_id

        identity = str(candidate_id) if candidate_id is not None else sha256(
            repr((family, sym, side, disposition, reason, ts, snap, raw)).encode("utf-8")
        ).hexdigest()[:24]
        if identity in seen:
            continue
        seen.add(identity)
        events.append({
            "event_id": sha256(f"{identity}|{source_path}|{disposition}".encode()).hexdigest(),
            "candidate_id": identity,
            "family": family,
            "symbol": sym,
            "session": sess,
            "regime": reg,
            "snapshot_id": snap,
            "snapshot_timestamp": ts,
            "event_time": ts,
            "source_ids": tuple(str(x) for x in (_first(raw, "source_ids", "sources") or ())),
            # Preserve only explicit source-level observation timestamps. Never infer
            # these from the candidate event/snapshot timestamp.
            "source_observations": tuple(
                dict(item) for item in (_first(raw, "source_observations", "evidence_records") or ())
                if isinstance(item, Mapping)
            ),
            "news_state": str(_first(raw, "news_state", "economic_news_state") or
                               _first(context, "news_state", "economic_news_state") or "UNKNOWN").upper(),
            "timeframe": _first(raw, "timeframe", "chart_timeframe", "interval"),
            "candle_open_time": _first(raw, "candle_open_time", "bar_open_time"),
            "candle_close_time": _first(raw, "candle_close_time", "bar_close_time"),
            "side": side,
            "disposition": disposition,
            "reason": reason,
            "source_path": source_path,
            "source": "CENTRAL_BRAIN_SHADOW_ADAPTER",
            "shadow_only": True,
            "delivery_enabled": False,
            "execution_enabled": False,
            "metadata_complete": all((sym, sess, reg, ts, snap)),
            "context_complete": all((sym, sess, reg, ts, snap, _first(raw, "timeframe", "chart_timeframe", "interval"))),
        })
    return events
