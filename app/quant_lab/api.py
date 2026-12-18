"""Standalone ELIA QUANT research API; intentionally isolated from production ELIA routes.

Ledger routes require X-Elia-Ledger-Key and durable deployments should mount the
SQLite path configured by ELIA_QUANT_LEDGER_DB.
"""
# Staging release audit: memory-bounded history ingestion, advisory-only scalp publication, and throttled manual scans.
from __future__ import annotations

import asyncio
import json
import math
import time
from contextlib import suppress
from fastapi import FastAPI, HTTPException, Header
from ..request_throttle import SlidingWindowLimiter
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from typing import Any
from pathlib import Path
import sys
import os
import secrets
import hashlib
import logging

ROOT = Path(__file__).resolve().parents[2]
APP_DIR = ROOT / "app"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from .engine import forecast_snapshot, MODEL_VERSION
from app.workspace_agent_signal_history import (record_workspace_agent_signals, get_workspace_agent_signal_history, get_workspace_agent_signal_performance)
from .forward_ledger import record_forecast, resolve_forecast, ledger_metrics
from .predictive_models import predict_from_trained_artifacts
from .market_bridge import build_readonly_snapshot
from .auto_signal_history import (update_signal_history, list_signal_history, record_scan,
                                    list_scan_history, record_signal_decisions)
from .observer import (record_candidates as observer_record_candidates,
                       update_counterfactuals as observer_update_counterfactuals,
                       observer_report, recalibrate as observer_recalibrate)
from .news.news_engine import evaluate_news_intelligence
# Quality governance remains advisory; only Meta-Controller ACTIVE signals enter the MT4 queue.
from .quality_governance import (VetoBalancer, DirectionDiagnostic, PairEngineCheck,
    SignalResolver, dedupe_signals, format_score)
from .release_137 import ArtifactRegistry, ReleaseConfig, DecisionTrace, evaluate_candidate
from .release_137.artifact_sync import sync_latest_release
from .scalping import (ScalpConfig, ScalpDecisionEngine, ScalpTracker,
                      ScalpMetrics, ScalpBacktest, ScalpLogger, frame_from_snapshot,
                      evaluate_scalp_snapshot)
from .mt4_bridge import router as mt4_execution_router, enqueue_active_signals


_RELEASE_CONFIG = ReleaseConfig()
_ARTIFACT_REGISTRY = ArtifactRegistry(_RELEASE_CONFIG)
_DECISION_TRACE = DecisionTrace()
_SCALP_CONFIG = ScalpConfig()
_SCALP_ENGINE = ScalpDecisionEngine(_SCALP_CONFIG)
_SCALP_TRACKER = ScalpTracker(_SCALP_CONFIG)
_SCALP_LOGGER = ScalpLogger()
_scalp_latest: dict[str, Any] = {"state":"WAITING_FOR_SCAN","execution_enabled":False}

_artifact_sync_task: asyncio.Task | None = None
_artifact_sync_state: dict[str, Any] = {"state":"NOT_STARTED","execution_enabled":False}

app = FastAPI(title="ELIA QUANT Research API", version=MODEL_VERSION,
              description="ELIA QUANT analysis with separately authenticated MT4 execution bridge.")
app.include_router(mt4_execution_router)

# Server-side market polling: keeps the latest validated read-only snapshot fresh
# even when no phone/browser is currently open.
MARKET_POLL_SECONDS = max(30, int(os.environ.get("ELIA_QUANT_MARKET_POLL_SECONDS", "60")))
MARKET_CACHE_PATH = Path(os.environ.get("ELIA_QUANT_MARKET_CACHE", "/data/elia_quant_market_snapshot.json"))
AUTO_SIGNAL_PATH = Path(os.environ.get("ELIA_QUANT_AUTO_SIGNAL_CACHE", "/data/elia_quant_auto_signals.json"))
_auto_signal_cache: dict[str, Any] = {"state": "WAITING", "analysis": None, "updated_at_ms": None, "snapshot_signature": None}
_market_cache: dict[str, Any] = {"state": "WAITING", "snapshot": None, "report": None,
                                 "updated_at_ms": None, "last_error": None}
_market_refresh_task: asyncio.Task | None = None
_observer_last_fit_ms = 0
# Bound expensive manual scans on the single-replica research service.
_manual_scan_limiter = SlidingWindowLimiter(max_keys=8)
logger = logging.getLogger('elia_quant.automatic')


def _persist_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


def _persist_market_cache(payload: dict[str, Any]) -> None:
    MARKET_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    _persist_json(MARKET_CACHE_PATH, payload)


def _attach_quality_diagnostics(analysis: dict[str, Any]) -> dict[str, Any]:
    """Dedupe repeated render rows and attach transparent non-probability score labels."""
    symbols = analysis.get("symbols") if isinstance(analysis, dict) else {}
    if isinstance(symbols, dict):
        now_ms = int(time.time() * 1000)
        for symbol, item in symbols.items():
            if not isinstance(item, dict):
                continue
            rows = item.get("signals") or []
            if not isinstance(rows, list):
                continue
            for signal in rows:
                if not isinstance(signal, dict):
                    continue
                signal.setdefault("symbol", symbol)
                signal.setdefault("created_ms", now_ms)
                if signal.get("score") is not None:
                    # Do not call an uncalibrated score a win probability.
                    signal["score_display"] = format_score(signal.get("score"), scale_max=5.0)
            item["signals"] = dedupe_signals(rows, time_window_minutes=15)
    try:
        analysis["quality_diagnostics"] = {
            "direction": DirectionDiagnostic().check(),
            "engine_direction_diagnostics": DirectionDiagnostic().diagnose_engines(),
            "veto_health": VetoBalancer().check_veto_health(),
            "pair_engine_coverage": PairEngineCheck().verify_all_pairs(analysis),
            "promotion": {
                "active": sum(1 for item in (analysis.get("meta_governance") or {}).get("decisions", [])
                              if item.get("decision") == "ACTIVE"),
                "watchlist": sum(1 for item in (analysis.get("meta_governance") or {}).get("decisions", [])
                                 if item.get("decision") == "WATCHLIST"),
                "rejected": sum(1 for item in (analysis.get("meta_governance") or {}).get("decisions", [])
                                if item.get("decision") == "REJECTED"),
                "execution_enabled": False,
            },
            "counterfactual": SignalResolver(max_age_hours=192).counterfactual_full_report(),
            "pending_counterfactuals": len(SignalResolver(max_age_hours=192).get_pending_signals()),
            "pending_items": SignalResolver(max_age_hours=192).get_pending_signals()[:100],
            "execution_enabled": False,
        }
    except Exception as quality_exc:
        analysis["quality_diagnostics"] = {
            "state": "PARTIAL", "reason": type(quality_exc).__name__,
            "execution_enabled": False,
        }
    return analysis


async def _run_automatic_analysis_unlocked(snapshot: dict[str, Any], force: bool = False) -> None:
    """Run the independent eight-core research stack after each changed snapshot."""
    global _auto_signal_cache
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    signature = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if not force and signature == _auto_signal_cache.get("snapshot_signature") and _auto_signal_cache.get("state") != "ERROR":
        return
    _auto_signal_cache["last_attempt_ms"] = int(time.time() * 1000)
    try:
        try:
            from app.elia_v3_adapter import run_v3
        except ImportError:
            from elia_v3_adapter import run_v3
        analysis = await asyncio.to_thread(run_v3, snapshot)
        analysis = _attach_quality_diagnostics(analysis)
        # Attach CNN-BiLSTM and XGBoost as independently marked research motors.
        # Missing/untrained models remain WAIT and never veto or rewrite baseline signals.
        model_statuses = {}
        artifact_report = _ARTIFACT_REGISTRY.inspect()
        model_dir = os.environ.get("ELIA_QUANT_MODEL_DIR", _RELEASE_CONFIG.artifact_dir).strip()
        for symbol in ("EURUSD", "GBPUSD", "USDJPY"):
            model_statuses[symbol] = {}
            for cycle in ("SCALP", "SWING", "MULTI_DAY"):
                cycle_artifacts = (((artifact_report.get("models") or {}).get(symbol) or {}).get(cycle) or {})
                verified_models = [name for name, item in (cycle_artifacts.get("models") or {}).items()
                                   if isinstance(item, dict) and item.get("eligible") is True]
                prediction = ({"state": cycle_artifacts.get("state") or artifact_report.get("state", "ARTIFACTS_UNAVAILABLE"),
                               "reason": artifact_report.get("reason") or "NO_CHECKSUM_VERIFIED_ELIGIBLE_MODEL",
                               "models": {}, "trade_vote": False}
                              if not model_dir or not verified_models else await asyncio.to_thread(
                                  predict_from_trained_artifacts, snapshot, symbol, cycle, model_dir,
                                  verified_models=verified_models))
                models = prediction.get("models") or {}
                errors = prediction.get("model_errors") or {}
                model_artifact_states = cycle_artifacts.get("models") or {}
                def _research_direction(model_name: str) -> dict[str, Any]:
                    values = models.get(model_name)
                    if not isinstance(values, dict):
                        artifact_state = (model_artifact_states.get(model_name) or {}).get("state")
                        state = ("ERROR_" + str(errors[model_name])) if model_name in errors else (artifact_state or "NOT_TRAINED_OR_NOT_VALIDATED")
                        return {"state": state, "direction": "WAIT", "probabilities": None,
                                "confidence": None, "trade_vote": False}
                    try:
                        down, flat, up = (float(values[k]) for k in ("DOWN", "FLAT", "UP"))
                        if not all(0.0 <= v <= 1.0 for v in (down, flat, up)):
                            raise ValueError("invalid probabilities")
                        total = down + flat + up
                        if total <= 0 or abs(total - 1.0) > 0.03:
                            raise ValueError("probabilities are not normalized")
                        probs = {"DOWN": down / total, "FLAT": flat / total, "UP": up / total}
                        winner = max(probs, key=probs.get)
                        direction = ("BUY" if winner == "UP" and probs["UP"] >= 0.40 else
                                     "SELL" if winner == "DOWN" and probs["DOWN"] >= 0.40 else "WAIT")
                        return {"state": "READY", "direction": direction,
                                "probabilities": probs, "confidence": round(probs[winner], 4),
                                "trade_vote": False}
                    except (TypeError, ValueError, OverflowError):
                        return {"state": "INVALID_OUTPUT", "direction": "WAIT",
                                "probabilities": None, "confidence": None, "trade_vote": False}
                cnn_output = _research_direction("cnn_bilstm")
                xgb_output = _research_direction("xgboost")
                model_statuses[symbol][cycle] = {
                    "state": prediction.get("state", "WAIT"),
                    "reason": prediction.get("reason") or artifact_report.get("reason"),
                    "artifact_cycle_state": cycle_artifacts.get("state", "ARTIFACTS_UNAVAILABLE"),
                    "verified_models": verified_models,
                    "cnn_bilstm": cnn_output["state"],
                    "xgboost": xgb_output["state"],
                    "outputs": {
                        "CNN-BiLSTM": cnn_output,
                        "XGBoost": xgb_output,
                    },
                    "probabilities": prediction.get("ensemble") or models,
                    "trade_vote": False,
                }
        analysis["quant_predictive_models"] = model_statuses
        # Independent scalp engine: uses only checksum-approved model probabilities.
        # Missing models yield an explicit WAIT and never veto the baseline motors.
        try:
            global _scalp_latest
            _scalp_latest = await asyncio.to_thread(
                evaluate_scalp_snapshot, snapshot, analysis, model_statuses,
                _SCALP_TRACKER, _SCALP_ENGINE, _SCALP_LOGGER
            )
            analysis["scalping"] = _scalp_latest
        except Exception as scalp_exc:
            logger.exception("scalping_research_unavailable")
            _scalp_latest = {"state":"UNAVAILABLE","reason":type(scalp_exc).__name__,
                             "execution_enabled":False,"broker_orders_enabled":False}
            analysis["scalping"] = _scalp_latest

        # 1.3.7: explicit artifact readiness, independent from baseline signal eligibility.
        analysis["artifact_registry"] = artifact_report
        # Persist an auditable trace for emitted candidates and silent engines.
        for trace_symbol, trace_item in (analysis.get("symbols") or {}).items():
            if not isinstance(trace_item, dict):
                continue
            bars_by_tf = ((snapshot.get("bars") or {}).get(trace_symbol) or {})
            for candidate in (trace_item.get("signals") or []):
                if not isinstance(candidate, dict):
                    continue
                cycle = str(candidate.get("cycle") or candidate.get("engine") or "SCALP").upper()
                tf = _RELEASE_CONFIG.timeframe(cycle) or "M15"
                cycle_model_status = ((model_statuses.get(trace_symbol) or {}).get(cycle) or {})
                cycle_artifact_state = "READY" if cycle_model_status.get("verified_models") else artifact_report.get("state", "ARTIFACTS_UNAVAILABLE")
                trace = evaluate_candidate(candidate, symbol=trace_symbol, cycle=cycle,
                    candle_count=len(bars_by_tf.get(tf) or []), min_candles=_RELEASE_CONFIG.min_candles,
                    artifact_state=cycle_artifact_state)
                _DECISION_TRACE.record({"kind":"SIGNAL_CANDIDATE", **trace,
                    "engine":candidate.get("engine"), "motor_id":candidate.get("motor_id"),
                    "entry":candidate.get("entry"), "stop_loss":candidate.get("stop_loss"),
                    "take_profits":candidate.get("take_profits")})
            for engine_name, engine_diag in (trace_item.get("engine_diagnostics") or {}).items():
                if isinstance(engine_diag, dict) and str(engine_diag.get("status", "WAIT")).upper() in {"WAIT","BLOCKED","SILENCE"}:
                    _DECISION_TRACE.record({"kind":"ENGINE_NON_SIGNAL", "symbol":trace_symbol,
                        "engine":engine_name, "decision":str(engine_diag.get("status","WAIT")).upper(),
                        "reason_codes":engine_diag.get("reasons") or [], "research_models_can_veto":False})
            for core in ((trace_item.get("eight_core") or {}).get("cores") or []):
                if not isinstance(core, dict):
                    continue
                core_status = str(core.get("status", "WAIT")).upper()
                if core_status in {"WAIT","BLOCKED","SILENCE","NO_DATA"}:
                    _DECISION_TRACE.record({"kind":"CORE_NON_SIGNAL","symbol":trace_symbol,
                        "engine":core.get("id") or core.get("name") or "UNKNOWN",
                        "decision":core_status,
                        "reason_codes":core.get("reasons") or core.get("reason_codes") or [],
                        "research_models_can_veto":False})
        # Shadow-only diagnostics: never modify, suppress, or rewrite baseline signals.
        try:
            from .shadow_quality import evaluate_shadow_quality
            shadow_quality = await asyncio.to_thread(evaluate_shadow_quality, analysis, snapshot)
            analysis["shadow_quality"] = shadow_quality
        except Exception as shadow_exc:
            analysis["shadow_quality"] = {"state": "UNAVAILABLE", "reason": type(shadow_exc).__name__,
                                          "execution_enabled": False}
        # Swing-core HMM regime diagnostics are shadow-only. Triple-barrier and
        # meta-label dataset construction remain offline until historical base
        # signal candidates are available; this layer cannot gate baseline signals.
        try:
            from .swing_research import evaluate_swing_shadow
            analysis["swing_research"] = await asyncio.to_thread(
                evaluate_swing_shadow, analysis, snapshot
            )
        except Exception as swing_exc:
            analysis["swing_research"] = {
                "state": "UNAVAILABLE", "reason": type(swing_exc).__name__,
                "execution_enabled": False, "can_block_or_modify_signals": False
            }
        # Three-stage news intelligence: shadow-only, no baseline signal gating.
        try:
            analysis["news_intelligence"] = await asyncio.to_thread(evaluate_news_intelligence, snapshot)
        except Exception as news_exc:
            logger.exception("news_intelligence_unavailable")
            analysis["news_intelligence"] = {"state":"UNAVAILABLE","reason":type(news_exc).__name__,
                "execution_enabled":False,"can_block_or_modify_signals":False}
        # Economic event-impact research: event study + standardized surprise
        # regression. Shadow-only by contract; it cannot change signal decisions.
        try:
            from .economic_impact import evaluate_economic_event_impact
            analysis["economic_event_impact"] = await asyncio.to_thread(
                evaluate_economic_event_impact, snapshot
            )
            # Diagnostic engines are attached as compact provenance labels only.
            # They never create, veto, or rewrite the baseline signal.
            impact_state = analysis.get("economic_event_impact") or {}
            swing_by_symbol = (analysis.get("swing_research") or {}).get("symbols") or {}
            for symbol, symbol_item in (analysis.get("symbols") or {}).items():
                if not isinstance(symbol_item, dict):
                    continue
                swing_item = swing_by_symbol.get(symbol) or {}
                research = symbol_item.get("research_forecasts") or {}
                context = symbol_item.get("context") or {}
                observers = [
                    {"motor_id": "STAT-FORECAST", "role": "STATISTICAL_FORECAST_OBSERVER",
                     "status": (research.get("probabilistic") or {}).get("state", "WAIT")},
                    {"motor_id": "PREDICTIVE-AI", "role": "PREDICTIVE_AI_OBSERVER",
                     "status": (research.get("predictive_ai") or {}).get("state", "WAIT")},
                    {"motor_id": "DXY-CONTEXT", "role": "DXY_MACRO_OBSERVER",
                     "status": "READY" if context.get("dxy_ready") else "WAIT"},
                    {"motor_id": "NEWS-CONTEXT", "role": "NEWS_CALENDAR_OBSERVER",
                     "status": (context.get("news_state") or {}).get("status", "WAIT")},
                    {"motor_id": "HMM-SWING", "role": "REGIME_OBSERVER",
                     "status": (swing_item.get("hmm") or {}).get("state", "RESEARCH_ONLY")},
                    {"motor_id": "FM-CANDLE", "role": "CANDLE_STRUCTURE_OBSERVER",
                     "status": (symbol_item.get("forward_math_research") or {}).get("state", "RESEARCH_ONLY")},
                    {"motor_id": "NEWS-IMPACT", "role": "ECONOMIC_EVENT_OBSERVER",
                     "status": impact_state.get("state", "RESEARCH_ONLY"),
                     "events_evaluated": impact_state.get("events_evaluated", 0)},
                    {"motor_id": "SHADOW-QUALITY", "role": "SIGNAL_QUALITY_OBSERVER",
                     "status": (analysis.get("shadow_quality") or {}).get("state", "RESEARCH_ONLY")},
                ]
                for signal in (symbol_item.get("signals") or []):
                    cycle = str(signal.get("cycle") or signal.get("engine") or "SCALP").upper()
                    model_status = (model_statuses.get(symbol) or {}).get(cycle, {})
                    signal["motor_observers"] = [
                        *observers,
                        {"motor_id": "CNN-BiLSTM", "role": "DEEP_SEQUENCE_PREDICTOR",
                         "status": model_status.get("cnn_bilstm", "NOT_TRAINED_OR_NOT_VALIDATED")},
                        {"motor_id": "XGBoost", "role": "GRADIENT_BOOSTED_PREDICTOR",
                         "status": model_status.get("xgboost", "NOT_TRAINED_OR_NOT_VALIDATED")},
                    ]
                    signal["motor_labels"] = ["NEWS-IMPACT", "CNN-BiLSTM", "XGBoost"]
                    signal["motor_id"] = ("Q-MOE" if signal.get("source") == "QUANT_FX_MOE"
                                           else "CORE-" + str(signal.get("cycle") or signal.get("engine") or "SCALP").upper())
        except Exception as impact_exc:
            analysis["economic_event_impact"] = {
                "state": "UNAVAILABLE", "reason": type(impact_exc).__name__,
                "can_block_or_modify_signals": False, "execution_enabled": False
            }
        try:
            forecast = await asyncio.to_thread(forecast_snapshot, snapshot)
        except Exception as forecast_exc:
            forecast = {"state": "UNAVAILABLE", "reason": type(forecast_exc).__name__,
                        "execution_enabled": False}
        payload = {
            "state": "READY", "analysis": analysis, "forecast": forecast,
            "updated_at_ms": int(time.time() * 1000),
            "snapshot_signature": signature,
            "execution_enabled": False,
            "mode": "AUTOMATIC_RESEARCH_ONLY",
        }
        # Signal Ledger records accepted, review and vetoed candidates independently.
        decision_ledger = await asyncio.to_thread(record_signal_decisions, analysis, signature)
        lifecycle = await asyncio.to_thread(update_signal_history, analysis, snapshot)
        try:
            mt4_queue_state = await asyncio.to_thread(enqueue_active_signals, analysis)
        except Exception as mt4_exc:
            logger.exception("mt4_signal_queue_failed")
            mt4_queue_state = {"state":"ERROR","queued":0,"reason":type(mt4_exc).__name__}
        try:
            observer_record = await asyncio.to_thread(observer_record_candidates, analysis, signature)
            # Resolve the independent Auditor ledger itself, including REJECTED/WATCHLIST candidates.
            observer_counterfactual = await asyncio.to_thread(observer_update_counterfactuals, snapshot)
            observer_snapshot = await asyncio.to_thread(SignalResolver(max_age_hours=192).resolve_batch, snapshot)
            observer_state = await asyncio.to_thread(observer_report)
        except Exception as observer_exc:
            logger.exception("observer_feedback_unavailable")
            observer_record = {"state": "UNAVAILABLE", "reason": type(observer_exc).__name__}
            observer_counterfactual = {"state": "UNAVAILABLE", "execution_enabled": False}
            observer_snapshot = {"state": "UNAVAILABLE"}
            observer_state = {"state": "UNAVAILABLE", "execution_enabled": False}
        scan_record = await asyncio.to_thread(record_scan, analysis, snapshot, signature)
        payload["meta_governance"] = analysis.get("meta_governance") or {}
        payload["decision_ledger"] = decision_ledger
        payload["observer_record"] = observer_record
        payload["observer_counterfactual"] = observer_counterfactual
        payload["observer_snapshot"] = observer_snapshot
        payload["observer"] = observer_state
        payload["signal_lifecycle"] = lifecycle
        payload["mt4_execution_queue"] = mt4_queue_state
        payload["scan_record"] = scan_record
        payload["last_attempt_ms"] = int(time.time() * 1000)
        payload["last_error"] = None
        _auto_signal_cache = payload
        await asyncio.to_thread(_persist_json, AUTO_SIGNAL_PATH, payload)
        logger.info("automatic_analysis_complete signature=%s signals=%s new=%s transitions=%s",
                    signature[:12], analysis.get("summary", {}).get("signals"),
                    lifecycle.get("created_count"), lifecycle.get("transition_count"))
    except Exception as exc:
        _auto_signal_cache["state"] = "ERROR"
        _auto_signal_cache["last_error"] = f"{type(exc).__name__}: {str(exc)[:240]}"
        _auto_signal_cache["updated_at_ms"] = int(time.time() * 1000)
        logger.exception("automatic_analysis_failed signature=%s", signature[:12])


# One analysis at a time: the market poller and a manual phone scan must never
# run the full eight-core/research pipeline concurrently and double peak RAM.
_analysis_lock = asyncio.Lock()

async def _run_automatic_analysis(snapshot: dict[str, Any], force: bool = False) -> None:
    async with _analysis_lock:
        await _run_automatic_analysis_unlocked(snapshot, force=force)


async def _market_poll_loop() -> None:
    global _market_cache
    while True:
        started = int(time.time() * 1000)
        try:
            result = await asyncio.to_thread(build_readonly_snapshot)
            if result.get("snapshot") and result.get("report"):
                _market_cache = {
                    **result,
                    "updated_at_ms": int(time.time() * 1000),
                    "poll_interval_seconds": MARKET_POLL_SECONDS,
                    "last_error": None,
                }
                await asyncio.to_thread(_persist_market_cache, _market_cache)
                logger.info("market_snapshot_refreshed age_ms=%s report_ready=%s",
                            _market_cache.get("updated_at_ms"), _market_cache.get("report", {}).get("state"))
                # Evaluate existing open signals on every fresh quote cycle, independently
                # of the predictive-analysis pipeline; lifecycle must not wait for run_v3.
                try:
                    lifecycle_check = await asyncio.to_thread(
                        update_signal_history, {}, _market_cache["snapshot"]
                    )
                    if lifecycle_check.get("transition_count"):
                        logger.info("signal_lifecycle_quote_check transitions=%s",
                                    lifecycle_check.get("transition_count"))
                except Exception:
                    logger.exception("signal_lifecycle_quote_check_failed")
                try:
                    observer_check = await asyncio.to_thread(observer_update_counterfactuals, _market_cache["snapshot"])
                    # Keep the pre-existing lifecycle resolver alongside the independent Auditor.
                    await asyncio.to_thread(SignalResolver(max_age_hours=192).resolve_batch, _market_cache["snapshot"])
                    global _observer_last_fit_ms
                    if observer_check.get("resolved") and int(time.time() * 1000) - _observer_last_fit_ms >= 6 * 60 * 60 * 1000:
                        await asyncio.to_thread(observer_recalibrate)
                        _observer_last_fit_ms = int(time.time() * 1000)
                except Exception:
                    logger.exception("observer_counterfactual_quote_check_failed")
                await _run_automatic_analysis(_market_cache["snapshot"])
            else:
                _market_cache["last_error"] = result.get("reason", "منبع داده آماده نیست")
                _market_cache["last_attempt_ms"] = int(time.time() * 1000)
                logger.warning("market_snapshot_unavailable reason=%s", str(_market_cache["last_error"])[:240])
        except Exception as exc:
            _market_cache["last_error"] = f"{type(exc).__name__}: {str(exc)[:240]}"
            _market_cache["last_attempt_ms"] = int(time.time() * 1000)
            logger.exception("market_poll_failed")
        elapsed = max(0, (int(time.time() * 1000) - started) / 1000)
        await asyncio.sleep(max(5, MARKET_POLL_SECONDS - elapsed))


async def _artifact_sync_loop() -> None:
    """Refresh public, checksum-verified model assets into the persistent Railway volume."""
    try:
        interval = max(300, int(os.environ.get("ELIA_QUANT_ARTIFACT_SYNC_SECONDS", "300")) )
    except (TypeError, ValueError, OverflowError):
        interval = 300
    global _artifact_sync_state
    while True:
        try:
            result = await asyncio.to_thread(sync_latest_release, _RELEASE_CONFIG.artifact_dir)
            _artifact_sync_state = {**result, "last_checked_ms": int(time.time() * 1000)}
            logger.info("model_artifact_sync state=%s tag=%s", result.get("state"), result.get("tag"))
        except Exception as exc:
            _artifact_sync_state = {"state":"SYNC_FAILED","reason":type(exc).__name__,
                                    "last_checked_ms":int(time.time()*1000),"execution_enabled":False}
            logger.exception("model_artifact_sync_failed")
        await asyncio.sleep(interval)


@app.on_event("startup")
async def start_market_polling() -> None:
    global _market_refresh_task, _market_cache, _artifact_sync_task
    global _auto_signal_cache
    try:
        if AUTO_SIGNAL_PATH.is_file():
            saved_auto = json.loads(AUTO_SIGNAL_PATH.read_text(encoding="utf-8"))
            if isinstance(saved_auto, dict) and saved_auto.get("analysis"):
                _auto_signal_cache = saved_auto
                saved_symbols = (saved_auto.get("analysis") or {}).get("symbols") or {}
                brain_ready = bool(saved_symbols) and all(
                    ((item.get("predictive_brain") or {}).get("version") == "elia-composite-brain-v1.0")
                    for item in saved_symbols.values() if isinstance(item, dict)
                )
                if not brain_ready:
                    # Recompute the same cached snapshot once after deploying a new brain version.
                    _auto_signal_cache["snapshot_signature"] = None
    except (OSError, ValueError, TypeError):
        pass
    try:
        if MARKET_CACHE_PATH.is_file():
            saved = json.loads(MARKET_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict) and saved.get("snapshot"):
                _market_cache = saved
    except (OSError, ValueError, TypeError):
        pass
    if _artifact_sync_task is None or _artifact_sync_task.done():
        _artifact_sync_task = asyncio.create_task(_artifact_sync_loop())
    if _market_refresh_task is None or _market_refresh_task.done():
        _market_refresh_task = asyncio.create_task(_market_poll_loop())


@app.on_event("shutdown")
async def stop_market_polling() -> None:
    global _market_refresh_task, _artifact_sync_task
    if _artifact_sync_task is not None:
        _artifact_sync_task.cancel()
        with suppress(asyncio.CancelledError):
            await _artifact_sync_task
        _artifact_sync_task = None
    if _market_refresh_task is not None:
        _market_refresh_task.cancel()
        with suppress(asyncio.CancelledError):
            await _market_refresh_task
        _market_refresh_task = None


MOBILE_DIR = Path(__file__).resolve().parent / "mobile"
app.mount("/static", StaticFiles(directory=str(MOBILE_DIR / "static")), name="quant-static")


@app.get("/", include_in_schema=False)
def quant_dashboard():
    """Serve the dedicated ELIA QUANT mobile/web dashboard."""
    return FileResponse(MOBILE_DIR / "index.html")


class SnapshotRequest(BaseModel):
    snapshot: dict[str, Any] = Field(default_factory=dict)


class LedgerRecordRequest(BaseModel):
    payload: dict[str, Any] = Field(default_factory=dict)


class LedgerResolveRequest(BaseModel):
    outcome_return: float


class ModelPredictRequest(BaseModel):
    snapshot: dict[str, Any] = Field(default_factory=dict)
    symbol: str
    cycle: str


@app.post("/api/quant/eight-core")
def eight_core_analysis(request: SnapshotRequest) -> dict[str, Any]:
    """Run the copied eight-core signal/research stack in this isolated service.

    It consumes the same audited snapshot contract as ELIA TRADE, but remains
    research-only here: no broker access, no orders, and no production writes.
    """
    try:
        try:
            from app.elia_v3_adapter import run_v3
        except ImportError:
            from elia_v3_adapter import run_v3
        result = run_v3(request.snapshot)
        result["service"] = "ELIA_QUANT"
        result["comparison_mode"] = "SHADOW_ONLY"
        result["execution_enabled"] = False
        return result
    except Exception as exc:
        raise HTTPException(status_code=422,
                            detail=f"Eight-core analysis unavailable: {type(exc).__name__}") from exc


@app.get("/api/quant/market-data")
def quant_market_data() -> dict[str, Any]:
    """Fetch a fresh read-only mirror of ELIA TRADE market data for this session."""
    result = build_readonly_snapshot()
    if result.get("state") in ("NOT_CONFIGURED", "INVALID_CONFIGURATION"):
        raise HTTPException(status_code=503, detail=result.get("reason", "منبع داده تنظیم نشده است."))
    return result



@app.get("/api/quant/market-data/latest")
def quant_latest_market_data() -> dict[str, Any]:
    """Return the continuously refreshed server-side snapshot without polling providers."""
    if not _market_cache.get("snapshot"):
        raise HTTPException(status_code=503,
                            detail="داده خودکار هنوز دریافت نشده؛ سرویس در حال تلاش مجدد است.")
    age = max(0, int(time.time() * 1000) - int(_market_cache.get("updated_at_ms") or 0))
    return {**_market_cache, "cache_age_ms": age,
            "poll_interval_seconds": MARKET_POLL_SECONDS}


@app.get("/api/quant/scans/history")
def quant_scan_history(limit: int = 100) -> dict[str, Any]:
    """Return persistent automatic scan history."""
    return list_scan_history(limit=limit)


@app.get("/api/quant/signals/history")
def quant_signal_history(limit: int = 100, since_ms: int = 0) -> dict[str, Any]:
    """Return persistent automatic signal history and TP/SL lifecycle."""
    return list_signal_history(limit=limit, since_ms=since_ms)

@app.get("/api/quant/news-intelligence/latest")
def quant_news_intelligence_latest() -> dict[str, Any]:
    """Return latest shadow-only pre/post news phase analysis."""
    analysis = _auto_signal_cache.get("analysis") or {}
    return analysis.get("news_intelligence") or {"state":"WAITING_FOR_MARKET_SCAN",
        "execution_enabled":False,"can_block_or_modify_signals":False}


@app.get("/api/quant/observer/report")
def quant_observer_report() -> dict[str, Any]:
    """Return OBSERVER candidate, counterfactual and calibration diagnostics."""
    report = observer_report()
    resolver = SignalResolver(max_age_hours=192)
    report["counterfactual_full_report"] = resolver.counterfactual_full_report()
    report["pending_counterfactuals"] = len(resolver.get_pending_signals())
    report["execution_enabled"] = False
    return report

@app.get("/api/quant/quality/diagnostics")
def quant_quality_diagnostics() -> dict[str, Any]:
    """Expose direction, veto-balance, pair coverage and counterfactual health."""
    analysis = _auto_signal_cache.get("analysis") or {}
    return {
        "direction": DirectionDiagnostic().check(),
        "engine_direction_diagnostics": DirectionDiagnostic().diagnose_engines(),
        "veto_health": VetoBalancer().check_veto_health(),
        "pair_engine_coverage": PairEngineCheck().verify_all_pairs(analysis),
        "promotion": {
            "active": sum(1 for item in (analysis.get("meta_governance") or {}).get("decisions", [])
                          if item.get("decision") == "ACTIVE"),
            "watchlist": sum(1 for item in (analysis.get("meta_governance") or {}).get("decisions", [])
                             if item.get("decision") == "WATCHLIST"),
            "rejected": sum(1 for item in (analysis.get("meta_governance") or {}).get("decisions", [])
                            if item.get("decision") == "REJECTED"),
            "execution_enabled": False,
        },
        "counterfactual": SignalResolver(max_age_hours=192).counterfactual_full_report(),
        "pending_counterfactuals": len(SignalResolver(max_age_hours=192).get_pending_signals()),
        "pending_items": SignalResolver(max_age_hours=192).get_pending_signals()[:100],
        "execution_enabled": False,
    }

@app.get("/api/quant/portfolio/diagnostics")
def quant_portfolio_diagnostics() -> dict[str, Any]:
    """Expose regime, volatility, correlation and manual trade-management guidance."""
    analysis = _auto_signal_cache.get("analysis") or {}
    symbols = analysis.get("symbols") if isinstance(analysis.get("symbols"), dict) else {}
    per_symbol = {}
    for pair, item in symbols.items():
        if not isinstance(item, dict):
            continue
        per_symbol[pair] = {
            "portfolio_intelligence": item.get("portfolio_intelligence") or {},
            "signals": [{
                "direction": sig.get("direction"),
                "engine": sig.get("motor_id") or sig.get("engine") or sig.get("source"),
                "regime_routing": sig.get("regime_routing"),
                "volatility_filter": sig.get("volatility_filter"),
                "portfolio_correlation": sig.get("portfolio_correlation"),
                "adaptive_kelly": sig.get("adaptive_kelly"),
                "trade_management": sig.get("trade_management"),
            } for sig in (item.get("signals") or []) if isinstance(sig, dict)],
        }
    return {
        "state": "READY" if per_symbol else "WAITING_FOR_ANALYSIS",
        "modules": analysis.get("portfolio_intelligence") or {},
        "correlation_matrix": analysis.get("portfolio_correlation_matrix") or {},
        "open_position_management": analysis.get("open_position_management") or [],
        "symbols": per_symbol,
        "execution_enabled": False,
        "broker_orders_enabled": False,
    }


@app.get("/api/quant/exits/latest")
def quant_exit_committee_latest(limit: int = 100) -> dict[str, Any]:
    """Return current operational Exit Committee actions for open ELIA QUANT signals."""
    history = list_signal_history(limit=max(1, min(int(limit), 300)))
    active = [item for item in (history.get("items") or [])
              if str(item.get("status") or "").upper() in ("OPEN", "TP1", "TP2")]
    actions = [item for item in active
               if (item.get("exit_committee") or {}).get("action") not in (None, "HOLD")]
    recent_exit_events = [event for event in (history.get("events") or [])
                          if event.get("event") in ("EXIT_NOW", "EXIT_COMMITTEE_UPDATE")]
    return {
        "state": "READY" if active or recent_exit_events else "NO_OPEN_SIGNALS",
        "open_signals": len(active),
        "action_required": len([item for item in actions
                                if (item.get("exit_committee") or {}).get("manual_execution_required")]),
        "items": active,
        "recent_exit_events": recent_exit_events,
        "execution_enabled": False,
        "broker_order_sent": False,
    }


@app.post("/api/quant/scan-now")
async def quant_scan_now() -> dict[str, Any]:
    """Run an immediate research scan on the latest server-cached read-only snapshot."""
    admitted, retry_after = _manual_scan_limiter.check(
        ("service", "/api/quant/scan-now"), limit=4, window_seconds=60
    )
    if not admitted:
        raise HTTPException(
            status_code=429,
            detail="درخواست اسکن دستی بیش از حد تکرار شده است؛ چرخه خودکار همچنان فعال است.",
            headers={"Retry-After": str(retry_after)},
        )
    snapshot = _market_cache.get("snapshot")
    if not isinstance(snapshot, dict) or not snapshot.get("bars"):
        raise HTTPException(status_code=503, detail="داده بازار هنوز آماده نیست؛ دریافت خودکار ادامه دارد.")
    await _run_automatic_analysis(snapshot, force=True)
    if _auto_signal_cache.get("state") != "READY" or not _auto_signal_cache.get("analysis"):
        raise HTTPException(status_code=503, detail=_auto_signal_cache.get("last_error") or "تحلیل فوری آماده نشد.")
    return {**_auto_signal_cache, "execution_enabled": False, "trigger": "USER_REQUESTED_SCAN"}


@app.get("/api/quant/signals/latest")
def quant_latest_automatic_signals() -> dict[str, Any]:
    """Return the last server-generated eight-core analysis; never places orders."""
    if not _auto_signal_cache.get("analysis"):
        raise HTTPException(status_code=503, detail="تحلیل خودکار هنوز آماده نیست؛ سرور پس از دریافت snapshot آن را اجرا می‌کند.")
    return {**_auto_signal_cache, "execution_enabled": False}


def _require_research_agent(token: str | None, readonly_token: str | None = None) -> None:
    expected = os.environ.get("ELIA_RESEARCH_AGENT_TOKEN", "").strip()
    readonly_expected = os.environ.get("ELIA_QUANT_READONLY_TOKEN", "").strip()
    if not expected and not readonly_expected:
        raise HTTPException(status_code=503, detail="Research-agent service token is not configured.")
    agent_ok = bool(expected and token and secrets.compare_digest(expected, token.strip()))
    readonly_ok = bool(readonly_expected and readonly_token and secrets.compare_digest(readonly_expected, readonly_token.strip()))
    if not (agent_ok or readonly_ok):
        raise HTTPException(status_code=401, detail="Research-agent service authentication required.")


@app.get("/api/quant/research-agent/snapshot")
def quant_research_agent_snapshot(
    service_token: str | None = Header(default=None, alias="X-Elia-Research-Agent"),
    readonly_token: str | None = Header(default=None, alias="X-Elia-Quant-Readonly"),
) -> dict[str, Any]:
    """Narrow authenticated GET mirror for the separate research worker."""
    _require_research_agent(service_token, readonly_token)
    snapshot = _market_cache.get("snapshot")
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("bars"), dict):
        raise HTTPException(status_code=503, detail="Validated market snapshot is not ready.")
    bars = {
        symbol: {
            timeframe: rows[-300:]
            for timeframe, rows in (frames or {}).items()
            if isinstance(rows, list)
        }
        for symbol, frames in snapshot.get("bars", {}).items()
        if isinstance(frames, dict)
    }
    safe_snapshot = {
        "bars": bars,
        "quotes": snapshot.get("quotes") if isinstance(snapshot.get("quotes"), dict) else {},
        "dxy": snapshot.get("dxy") if isinstance(snapshot.get("dxy"), dict) else {},
        "news": snapshot.get("news") if isinstance(snapshot.get("news"), dict) else {},
        "now_ms": int(snapshot.get("now_ms") or time.time() * 1000),
        "source": "ELIA QUANT validated market snapshot",
    }
    return {
        "snapshot": safe_snapshot,
        "report": _market_cache.get("report") if isinstance(_market_cache.get("report"), dict) else {},
        "updated_at_ms": int(_market_cache.get("updated_at_ms") or 0),
        "poll_interval_seconds": MARKET_POLL_SECONDS,
        "execution_enabled": False,
    }


@app.get("/api/quant/research-agent/signals")
def quant_research_agent_signals(
    service_token: str | None = Header(default=None, alias="X-Elia-Research-Agent"),
    readonly_token: str | None = Header(default=None, alias="X-Elia-Quant-Readonly"),
) -> dict[str, Any]:
    """Read newly persisted ELIA QUANT signal lifecycle events; no scan or order action."""
    _require_research_agent(service_token, readonly_token)
    analysis = _auto_signal_cache.get("analysis")
    if not isinstance(analysis, dict):
        raise HTTPException(status_code=503, detail="Automatic ELIA QUANT analysis is not ready.")
    symbols = {}
    for symbol, item in (analysis.get("symbols") or {}).items():
        if isinstance(item, dict):
            symbols[symbol] = {"signals": [
                signal for signal in (item.get("signals") or []) if isinstance(signal, dict)
            ]}
    return {
        "state": _auto_signal_cache.get("state", "WAITING"),
        "updated_at_ms": _auto_signal_cache.get("updated_at_ms"),
        "summary": analysis.get("summary") if isinstance(analysis.get("summary"), dict) else {},
        "symbols": symbols,
        "signal_lifecycle": _auto_signal_cache.get("signal_lifecycle") if isinstance(_auto_signal_cache.get("signal_lifecycle"), dict) else {},
        "execution_enabled": False,
        "source": "ELIA QUANT automatic eight-core analysis",
    }


@app.get("/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "service": "elia-quant", "model_version": MODEL_VERSION,
            "execution_enabled": False}

@app.get("/health/artifacts")
def health_artifacts() -> dict[str, Any]:
    """Readiness of reviewed research weights; not used as Railway liveness check."""
    report = _ARTIFACT_REGISTRY.inspect()
    if not report.get("ready"):
        raise HTTPException(status_code=503, detail=report)
    return report

@app.get("/health/config")
def health_config() -> dict[str, Any]:
    """Expose non-secret runtime configuration for release diagnostics."""
    return {
        "artifact_dir": _RELEASE_CONFIG.artifact_dir,
        "log_dir": _RELEASE_CONFIG.log_dir,
        "min_candles": _RELEASE_CONFIG.min_candles,
        "symbols": list(_RELEASE_CONFIG.symbols),
        "cycles": list(_RELEASE_CONFIG.cycles),
        "timeframe_by_cycle": dict(_RELEASE_CONFIG.timeframe_by_cycle),
        "model_release_repo": os.environ.get("ELIA_QUANT_MODEL_RELEASE_REPO", "yahea365/forex-signal-app-"),
        "artifact_sync_state": _artifact_sync_state.get("state", "NOT_STARTED"),
        "execution_enabled": False,
    }



@app.get("/api/quant/scalping/latest")
def quant_scalping_latest() -> dict[str, Any]:
    """Latest additive scalp-engine decisions; probationary advisory only."""
    return {**_scalp_latest,
            "tracker_persistence_error": _SCALP_TRACKER.persistence_error,
            "logger_error": _SCALP_LOGGER.last_error,
            "execution_enabled": False, "broker_orders_enabled": False}


@app.get("/api/quant/scalping/health")
def quant_scalping_health() -> dict[str, Any]:
    return {**ScalpMetrics.health(_SCALP_TRACKER.closed_candidates()),
            "tracker_persistence_error": _SCALP_TRACKER.persistence_error,
            "logger_error": _SCALP_LOGGER.last_error,
            "execution_enabled": False}


@app.get("/api/quant/scalping/open")
def quant_scalping_open() -> dict[str, Any]:
    return {"items":[x.to_dict() for x in _SCALP_TRACKER.open_candidates()],
            "execution_enabled":False}


@app.get("/api/quant/scalping/closed")
def quant_scalping_closed(limit: int = 100) -> dict[str, Any]:
    limit = max(1, min(int(limit), 2000))
    return {"items":[x.to_dict() for x in _SCALP_TRACKER.closed_candidates()[-limit:]],
            "metrics":ScalpMetrics.summary(_SCALP_TRACKER.closed_candidates()),
            "execution_enabled":False}


@app.get("/api/quant/decision-trace/latest")
def decision_trace_latest(limit: int = 100) -> dict[str, Any]:
    return {"items": _DECISION_TRACE.tail(limit), "execution_enabled": False}


@app.post("/api/quant/forecast")
def forecast(request: SnapshotRequest) -> dict[str, Any]:
    try:
        return forecast_snapshot(request.snapshot)
    except Exception as exc:
        # Fail closed: API errors never turn into a trade instruction.
        raise HTTPException(status_code=422, detail=f"Forecast unavailable: {type(exc).__name__}") from exc

def _authorize_ledger(x_elia_ledger_key: str | None) -> None:
    expected = os.environ.get("ELIA_QUANT_LEDGER_KEY")
    if not expected or not x_elia_ledger_key or not secrets.compare_digest(expected, x_elia_ledger_key):
        raise HTTPException(status_code=401, detail="Ledger authorization required")


@app.post("/api/quant/ledger/record")
def ledger_record(request: LedgerRecordRequest,
                  x_elia_ledger_key: str | None = Header(default=None)) -> dict[str, Any]:
    """Persist a forecast issued by a caller; no forecast is auto-invented."""
    _authorize_ledger(x_elia_ledger_key)
    result = record_forecast(request.payload)
    if result.get("state") == "INVALID":
        raise HTTPException(status_code=422, detail=result.get("reason"))
    return result


@app.post("/api/quant/ledger/{forecast_id}/resolve")
def ledger_resolve(forecast_id: str, request: LedgerResolveRequest,
                   x_elia_ledger_key: str | None = Header(default=None)) -> dict[str, Any]:
    _authorize_ledger(x_elia_ledger_key)
    result = resolve_forecast(forecast_id, request.outcome_return)
    if result.get("state") == "NOT_FOUND":
        raise HTTPException(status_code=404, detail="Forecast not found")
    if result.get("state") == "INVALID":
        raise HTTPException(status_code=422, detail="Invalid outcome return")
    return result


@app.get("/api/quant/ledger/metrics")
def ledger_get_metrics(x_elia_ledger_key: str | None = Header(default=None)) -> dict[str, Any]:
    _authorize_ledger(x_elia_ledger_key)
    return ledger_metrics()


@app.post("/api/quant/models/predict")
def trained_model_predict(request: ModelPredictRequest) -> dict[str, Any]:
    """Run reviewed offline model artifacts as research-only probability outputs."""
    if request.symbol not in ("EURUSD","GBPUSD","USDJPY") or request.cycle not in ("SCALP","SWING","MULTI_DAY"):
        raise HTTPException(status_code=422,detail="Unsupported symbol or cycle")
    model_dir=os.environ.get("ELIA_QUANT_MODEL_DIR", _RELEASE_CONFIG.artifact_dir).strip()
    registry = _ARTIFACT_REGISTRY.inspect()
    cycle_report = (((registry.get("models") or {}).get(request.symbol) or {}).get(request.cycle) or {})
    verified = any(isinstance(item, dict) and item.get("eligible") is True
                   for item in (cycle_report.get("models") or {}).values())
    if not verified:
        raise HTTPException(status_code=503,detail={"state":cycle_report.get("state","ARTIFACTS_UNAVAILABLE"),
                                                    "artifact_registry":registry})
    result=predict_from_trained_artifacts(request.snapshot,request.symbol,
                                          request.cycle,model_dir)
    if result.get("state") in ("ARTIFACT_READ_FAILED","MODEL_NOT_FOUND"):
        raise HTTPException(status_code=503,detail=result.get("state"))
    return result

@app.get("/api/quant/diagnostics")
def quant_diagnostics() -> dict[str, Any]:
    """Expose a non-secret readiness report for the ELIA QUANT dashboard."""
    from .predictive_models import model_readiness
    model_dir = os.environ.get("ELIA_QUANT_MODEL_DIR", _RELEASE_CONFIG.artifact_dir).strip()
    model_report = Path(model_dir) / "training_report.json" if model_dir else None
    artifact_registry = _ARTIFACT_REGISTRY.inspect()
    artifacts_ready = bool(artifact_registry.get("ready"))
    training_summary = None
    if artifacts_ready:
        try:
            import json
            report = json.loads(model_report.read_text(encoding="utf-8"))
            training_summary = [
                {"symbol": item.get("symbol"), "cycle": item.get("cycle"),
                 "status": item.get("status"),
                 "cnn_bilstm_trained": bool((item.get("cnn_bilstm") or {}).get("trained")),
                 "cnn_bilstm_inference_eligible": bool((item.get("cnn_bilstm") or {}).get("inference_eligible")),
                 "xgboost_trained": bool((item.get("xgboost") or {}).get("trained")),
                 "xgboost_inference_eligible": bool((item.get("xgboost") or {}).get("inference_eligible"))}
                for item in report.get("results", [])
            ]
        except (OSError, ValueError, TypeError):
            artifacts_ready = False
    return {
        "service": "ELIA_QUANT",
        "api_version": MODEL_VERSION,
        "execution_enabled": False,
        "predictive_models": model_readiness(),
        "reviewed_model_artifacts_configured": artifacts_ready,
        "artifact_registry": artifact_registry,
        "artifact_sync": _artifact_sync_state,
        "trained_model_summary": training_summary,
        "ledger_db_configured": bool(os.environ.get("ELIA_QUANT_LEDGER_DB")),
        "elia_trade_readonly_source_configured": bool(os.environ.get("ELIA_TRADE_READONLY_BASE_URL")),
        "automatic_market_data": "read_only_GET_mirror",
        "market_polling_active": _market_refresh_task is not None and not _market_refresh_task.done(),
        "market_poll_interval_seconds": MARKET_POLL_SECONDS,
        "market_cache_available": bool(_market_cache.get("snapshot")),
        "market_cache_updated_at_ms": _market_cache.get("updated_at_ms"),
        "market_cache_last_error": _market_cache.get("last_error"),
        "automatic_eight_core_analysis": "enabled_on_changed_snapshot",
        "automatic_analysis_available": bool(_auto_signal_cache.get("analysis")),
        "automatic_analysis_updated_at_ms": _auto_signal_cache.get("updated_at_ms"),
        "automatic_analysis_state": _auto_signal_cache.get("state"),
        "automatic_analysis_last_attempt_ms": _auto_signal_cache.get("last_attempt_ms"),
        "automatic_analysis_last_error": _auto_signal_cache.get("last_error"),
        "signal_history_enabled": True,
        "observer_feedback_enabled": True,
        "observer_counterfactual_mode": "POST_ENTRY_OHLC_AND_EXECUTABLE_SIDE_QUOTES",
        "exit_committee_version": "elia-exit-committee-v2",
        "exit_committee_mode": "LIVE_SIGNAL_MANAGEMENT_ALERTS_NO_BROKER_ORDERS",
        "news_intelligence_version": "NEWS-INTELLIGENCE-2",
        "news_golden_retracement_window_minutes": [5, 20],
        "signal_history_database": "persistent_sqlite_on_data_volume",
        "rate_differential_live_feed_configured": False,
        "market_data_note": "Snapshot باید با timestamp معتبر و منبع داده تأییدشده به API ارسال شود.",
        "warning": "مدل‌های پژوهشی تا بررسی artifact، کالیبراسیون و آزمون زنده رأی معاملاتی نمی‌دهند."
    }



# Workspace Agent cards are stored in an isolated file, separate from ELIA QUANT
# operational signals, Meta-Controller history, and broker/execution queues.
_WORKSPACE_AGENT_CARDS_PATH = Path(os.environ.get(
    "ELIA_QUANT_WORKSPACE_CARDS_PATH", "/data/elia_workspace_agent_cards.json"
))
_WORKSPACE_AGENT_HISTORY_PATH = Path(os.environ.get(
    "ELIA_QUANT_WORKSPACE_HISTORY_PATH", "/data/elia_workspace_agent_history.json"
))
_WORKSPACE_AGENT_TIERS = {
    "ACTIVE": ("STRONG", 1),
    "READY_FOR_TEAM_REVIEW": ("VALID", 2),
    "WATCHLIST": ("VALID", 2),
    "RESEARCH_ONLY": ("FORMING", 3),
    "OBSERVE_ONLY": ("FORMING", 3),
}
_WORKSPACE_AGENT_ACTIVE_STATES = set(_WORKSPACE_AGENT_TIERS)


def _workspace_agent_read_history() -> dict[str, list]:
    try:
        value = json.loads(_WORKSPACE_AGENT_HISTORY_PATH.read_text(encoding="utf-8"))
        if isinstance(value, dict):
            return {
                "signals": value.get("signals") if isinstance(value.get("signals"), list) else [],
                "protection_alerts": value.get("protection_alerts") if isinstance(value.get("protection_alerts"), list) else [],
            }
    except (OSError, ValueError, TypeError):
        pass
    return {"signals": [], "protection_alerts": []}


def _workspace_agent_write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temporary.replace(path)


def _workspace_agent_update_history(
    generated_at_ms: int,
    signals: list[dict[str, Any]],
    reviews: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
    signal_feed_available: bool,
) -> dict[str, int]:
    history = _workspace_agent_read_history()
    signal_map = {
        str(item.get("signal_id")): item for item in history["signals"]
        if isinstance(item, dict) and item.get("signal_id")
    }
    present = {str(item.get("signal_id")) for item in signals if item.get("signal_id")}
    if signal_feed_available:
        for signal_id, item in signal_map.items():
            if item.get("status") in _WORKSPACE_AGENT_ACTIVE_STATES and signal_id not in present:
                item["status"] = "NO_LONGER_ACTIVE"
    for signal in signals:
        signal_id = str(signal.get("signal_id") or "")
        if not signal_id:
            continue
        previous = signal_map.get(signal_id, {})
        data = dict(signal)
        data["execution_enabled"] = False
        signal_map[signal_id] = {
            "signal_id": signal_id,
            "symbol": signal["symbol"],
            "direction": signal["direction"],
            "horizon": signal["horizon"],
            "status": signal["meta_state"],
            "first_seen_ms": int(previous.get("first_seen_ms") or generated_at_ms),
            "last_seen_ms": generated_at_ms,
            "data": data,
        }
    for review in reviews:
        signal_id = str(review.get("signal_id") or "")
        item = signal_map.get(signal_id)
        if item:
            item.setdefault("data", {})["review"] = review
    alert_map = {
        str(item.get("event_id")): item for item in history["protection_alerts"]
        if isinstance(item, dict) and item.get("event_id")
    }
    for alert in alerts:
        event_id = str(alert.get("event_id") or "")
        if not event_id:
            continue
        previous = alert_map.get(event_id, {})
        alert_map[event_id] = {
            "event_id": event_id,
            "signal_id": str(alert.get("signal_id") or ""),
            "symbol": str(alert.get("symbol") or "").upper(),
            "severity": str(alert.get("severity") or "RESEARCH").upper(),
            "action": str(alert.get("action") or "").upper(),
            "first_seen_ms": int(previous.get("first_seen_ms") or generated_at_ms),
            "last_seen_ms": generated_at_ms,
            "data": {**alert, "execution_enabled": False},
        }
    result = {
        "signals": sorted(signal_map.values(), key=lambda x: int(x.get("last_seen_ms") or 0), reverse=True)[:500],
        "protection_alerts": sorted(alert_map.values(), key=lambda x: int(x.get("last_seen_ms") or 0), reverse=True)[:500],
    }
    _workspace_agent_write_json(_WORKSPACE_AGENT_HISTORY_PATH, result)
    return {"stored_signals": len(signals), "stored_protection_alerts": len(alerts)}



def _workspace_agent_ingest_auth(token: str | None, readonly_token: str | None = None) -> None:
    expected = os.environ.get("ELIA_RESEARCH_INGEST_TOKEN", "").strip()
    readonly_expected = os.environ.get("ELIA_QUANT_READONLY_TOKEN", "").strip()
    if not expected and not readonly_expected:
        raise HTTPException(status_code=503, detail="Workspace Agent ingest credential is not configured.")
    ingest_ok = bool(expected and token and secrets.compare_digest(expected, token.strip()))
    readonly_ok = bool(readonly_expected and readonly_token and secrets.compare_digest(readonly_expected, readonly_token.strip()))
    if not (ingest_ok or readonly_ok):
        raise HTTPException(status_code=401, detail="Workspace Agent ingest authentication required.")


@app.post("/api/quant/research-agent/ingest")
def quant_workspace_agent_ingest(
    payload: dict[str, Any],
    service_token: str | None = Header(default=None, alias="X-Elia-Research-Ingest"),
    readonly_token: str | None = Header(default=None, alias="X-Elia-Quant-Readonly"),
) -> dict[str, Any]:
    """Persist isolated research cards and all demo signal tiers; never writes operational signals."""
    _workspace_agent_ingest_auth(service_token, readonly_token)
    try:
        run_id = int(payload.get("run_id"))
        generated_at_ms = int(payload.get("generated_at_ms"))
        cards = payload.get("cards")
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(status_code=422, detail="Workspace Agent batch metadata is invalid.")
    if payload.get("contract_version") != "elia-workspace-cards.v1":
        raise HTTPException(status_code=422, detail="Workspace Agent contract version is unsupported.")
    if payload.get("execution_enabled") is not False:
        raise HTTPException(status_code=422, detail="Workspace Agent execution must remain disabled.")
    if run_id <= 0 or generated_at_ms <= 0 or generated_at_ms > int(time.time() * 1000) + 60_000:
        raise HTTPException(status_code=422, detail="Workspace Agent run timestamp or ID is invalid.")
    if not isinstance(cards, list) or len(cards) != 12:
        raise HTTPException(status_code=422, detail="Workspace Agent must provide all 12 research card slots.")
    expected_slots = {(symbol, kind) for symbol in ("EURUSD", "GBPUSD", "USDJPY")
                      for kind in ("SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT")}
    seen_slots = set()
    for card in cards:
        if not isinstance(card, dict):
            raise HTTPException(status_code=422, detail="Workspace Agent card is malformed.")
        symbol = str(card.get("symbol") or "").upper()
        kind = str(card.get("card_type") or "").upper()
        if (symbol, kind) not in expected_slots or (symbol, kind) in seen_slots:
            raise HTTPException(status_code=422, detail="Workspace Agent card slot is unknown or duplicated.")
        seen_slots.add((symbol, kind))
        if (card.get("evidence_state") != "RESEARCH_ONLY"
                or card.get("decision") != "OBSERVE_ONLY"
                or card.get("execution_enabled") is not False):
            raise HTTPException(status_code=422, detail="Research cards cannot be promoted or execute orders.")
    if seen_slots != expected_slots:
        raise HTTPException(status_code=422, detail="Workspace Agent batch has missing card slots.")

    active_signals = payload.get("active_signals", [])
    protection_alerts = payload.get("protection_alerts", [])
    signal_reviews = payload.get("signal_reviews", [])
    if not isinstance(active_signals, list) or len(active_signals) > 36:
        raise HTTPException(status_code=422, detail="Workspace Agent signal list is invalid.")
    if not isinstance(protection_alerts, list) or len(protection_alerts) > 36:
        raise HTTPException(status_code=422, detail="Workspace Agent alert list is invalid.")
    if not isinstance(signal_reviews, list) or len(signal_reviews) > 100:
        raise HTTPException(status_code=422, detail="Workspace Agent review list is invalid.")

    clean_signals = []
    seen_signals = set()
    for raw in active_signals:
        if not isinstance(raw, dict):
            continue
        signal_id = str(raw.get("signal_id") or "").strip()
        symbol = str(raw.get("symbol") or "").upper()
        direction = str(raw.get("direction") or "").upper()
        horizon = str(raw.get("horizon") or raw.get("cycle") or "").upper()
        meta_state = str(raw.get("meta_state") or "ACTIVE").upper()
        if (not signal_id or signal_id in seen_signals or symbol not in {"EURUSD", "GBPUSD", "USDJPY"}
                or direction not in {"BUY", "SELL"}
                or horizon not in {"SCALP", "SWING", "MULTI_DAY", "REVERSAL"}
                or meta_state not in _WORKSPACE_AGENT_TIERS):
            continue
        entry = stop = None
        targets: list[float] = []
        raw_targets = raw.get("take_profits") if isinstance(raw.get("take_profits"), list) else []
        levels_complete = raw.get("entry") is not None and raw.get("stop_loss") is not None and bool(raw_targets)
        if levels_complete:
            try:
                entry = float(raw.get("entry"))
                stop = float(raw.get("stop_loss"))
                targets = [float(value) for value in raw_targets]
            except (TypeError, ValueError, OverflowError):
                levels_complete = False
            if levels_complete:
                levels_complete = (
                    math.isfinite(entry) and math.isfinite(stop) and 1 <= len(targets) <= 3
                    and all(math.isfinite(value) for value in targets)
                    and ((direction == "BUY" and stop < entry and all(value > entry for value in targets))
                         or (direction == "SELL" and stop > entry and all(value < entry for value in targets)))
                )
        if meta_state == "ACTIVE" and not levels_complete:
            continue
        if not levels_complete:
            # Forming/watchlist ideas remain visible but have no invented price levels.
            entry = stop = None
            targets = []
        tier, tier_index = _WORKSPACE_AGENT_TIERS[meta_state]
        clean_signals.append({
            **raw, "signal_id": signal_id, "symbol": symbol, "direction": direction,
            "horizon": horizon, "entry": entry, "stop_loss": stop, "take_profits": targets,
            "meta_state": meta_state, "tier": tier,
            "tier_index": int(raw.get("tier_index") or tier_index),
            "execution_enabled": False,
        })
        seen_signals.add(signal_id)

    clean_alerts = []
    for alert in protection_alerts:
        if not isinstance(alert, dict):
            continue
        event_id = str(alert.get("event_id") or "").strip()
        symbol = str(alert.get("symbol") or "").upper()
        if not event_id or symbol not in {"EURUSD", "GBPUSD", "USDJPY"}:
            continue
        clean_alerts.append({**alert, "event_id": event_id, "symbol": symbol, "execution_enabled": False})
    clean_reviews = [item for item in signal_reviews if isinstance(item, dict) and item.get("signal_id")]
    signal_feed_available = payload.get("signal_feed_available") is True
    stored = {
        "contract_version": "elia-workspace-cards.v1",
        "run_id": run_id,
        "generated_at_ms": generated_at_ms,
        "status": str(payload.get("status") or "PARTIAL")[:32],
        "cards": cards,
        "active_signals": clean_signals,
        "protection_alerts": clean_alerts,
        "signal_reviews": clean_reviews,
        "signal_feed_available": signal_feed_available,
        "execution_enabled": False,
        "state": "AVAILABLE",
        "source": "ELIA_WORKSPACE_AGENT",
    }
    encoded = json.dumps(stored, ensure_ascii=False, separators=(",", ":"))
    if len(encoded.encode("utf-8")) > 256_000:
        raise HTTPException(status_code=413, detail="Workspace Agent batch exceeds 256 KB.")
    _workspace_agent_write_json(_WORKSPACE_AGENT_CARDS_PATH, stored)
    history_counts = _workspace_agent_update_history(
        generated_at_ms, clean_signals, clean_reviews, clean_alerts, signal_feed_available
    )
    try:
        workspace_history_counts = record_workspace_agent_signals(stored)
    except (TypeError, ValueError, OverflowError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)[:180])
    return {"ok": True, "stored": len(cards), **history_counts,
            "workspace_history": workspace_history_counts,
            "run_id": run_id, "source": "ELIA_WORKSPACE_AGENT", "execution_enabled": False}


def _workspace_agent_card_created_ms(card: dict[str, Any], snapshot_ms: int) -> int:
    facts = card.get("facts") if isinstance(card.get("facts"), dict) else {}
    candidate = facts.get("candidate") if isinstance(facts.get("candidate"), dict) else {}
    raw = (
        candidate.get("generated_at_ms") or candidate.get("signal_created_ms")
        or candidate.get("created_ms") or candidate.get("source_candle_ts")
        or card.get("generated_at_ms") or card.get("created_at_ms")
        or facts.get("source_candle_ts") or facts.get("last_candle_ts") or snapshot_ms
    )
    try:
        stamp = int(float(raw))
        return stamp * 1000 if stamp < 10**12 else stamp
    except (TypeError, ValueError, OverflowError):
        try:
            from datetime import datetime, timezone
            parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return int(parsed.timestamp() * 1000)
        except (TypeError, ValueError, OverflowError):
            return snapshot_ms


@app.get("/api/quant/research-agent/cards")
def quant_workspace_agent_cards(symbol: str | None = None) -> dict[str, Any]:
    """Expose latest isolated research observations to the ELIA QUANT UI as read-only data."""
    if symbol and symbol.upper() not in {"EURUSD", "GBPUSD", "USDJPY"}:
        raise HTTPException(status_code=400, detail="Unsupported Workspace Agent symbol.")
    try:
        payload = json.loads(_WORKSPACE_AGENT_CARDS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"state": "WAIT", "cards": [], "execution_enabled": False,
                "source": "ELIA_WORKSPACE_AGENT"}
    if not isinstance(payload, dict) or not isinstance(payload.get("cards"), list):
        return {"state": "WAIT", "cards": [], "execution_enabled": False,
                "source": "ELIA_WORKSPACE_AGENT"}
    cards = payload["cards"]
    if symbol:
        cards = [card for card in cards if str(card.get("symbol") or "").upper() == symbol.upper()]
    generated_ms = int(payload.get("generated_at_ms") or 0)
    now_ms = int(time.time() * 1000)
    age_ms = max(0, now_ms - generated_ms)
    fresh_cards = [
        card for card in cards
        if isinstance(card, dict) and now_ms - _workspace_agent_card_created_ms(card, generated_ms or now_ms) < 180_000
    ]
    archived_count = max(0, len(cards) - len(fresh_cards))
    state = "STALE" if age_ms > 300_000 else ("AVAILABLE" if fresh_cards else "WAIT")
    if age_ms > 300_000:
        fresh_cards = []
    return {**payload, "cards": fresh_cards, "state": state, "age_ms": age_ms,
            "total_cards": len(cards), "fresh_card_count": len(fresh_cards),
            "archived_card_count": archived_count,
            "execution_enabled": False}


@app.get("/api/quant/research-agent/signal-history")
def quant_workspace_agent_signal_history(limit: int = 300, symbol: str | None = None) -> dict[str, Any]:
    """Return all fresh and archived Workspace cards with review status."""
    if symbol and symbol.upper() not in {"EURUSD", "GBPUSD", "USDJPY"}:
        raise HTTPException(status_code=400, detail="Unsupported Workspace Agent symbol.")
    try:
        return get_workspace_agent_signal_history(limit, symbol)
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(status_code=400, detail="Invalid Workspace Agent history parameters.")


@app.get("/api/quant/research-agent/performance")
def quant_workspace_agent_performance() -> dict[str, Any]:
    """Return only performance statistics for explicitly approved Workspace outputs."""
    try:
        return get_workspace_agent_signal_performance()
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(status_code=400, detail="Workspace Agent performance is unavailable.")


@app.get("/api/quant/research-agent/history")
def quant_workspace_agent_history(limit: int = 100) -> dict[str, Any]:
    """Read bounded Workspace Agent signal and protection history; no execution path."""
    bounded = max(1, min(200, int(limit)))
    history = _workspace_agent_read_history()
    return {
        "signals": history["signals"][:bounded],
        "protection_alerts": history["protection_alerts"][:bounded],
        "execution_enabled": False,
    }
