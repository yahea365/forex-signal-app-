"""One-cycle orchestration for the isolated research agent."""
from __future__ import annotations
import logging, json, os, hashlib, html
from .config import Settings
from .backtest import evaluate_ema_baseline
from .data_provider import EliaQuantReadOnlyClient, DataProviderError
from .engines import run_engines
from .market_intelligence import build_market_intelligence
from .research_director import generate_research_hypotheses, select_methods
from .daily_audit import build_daily_audit
from .autonomous_evolution import build_autonomous_evolution_plan
from .specialist_panel import run_specialist_panel
from .daily_audit_schedule import due_audit_day
from .tool_inventor import invent_research_tools, evaluate_invented_tools
from .cards import build_workspace_cards
from .report import build_report
from .store import ResearchStore
from .telegram_delivery import send_research_report, verify_telegram_destination, TelegramDeliveryError
from .telegram_message_formatter import format_signal_message
from .signal_sink import fetch_elia_quant_signals
from .protection import evaluate_protection_alerts
from .card_sink import publish_workspace_cards


def _telegram_price(value, symbol: str) -> str:
    try:
        number = float(value)
        if not __import__("math").isfinite(number):
            return "—"
        return f"{number:.3f}" if symbol == "USDJPY" else f"{number:.5f}"
    except (TypeError, ValueError):
        return "—"


def _telegram_signal_card(item: dict) -> str:
    """Compatibility wrapper: every signal uses the canonical Telegram renderer."""
    return format_signal_message(item)

log=logging.getLogger("elia.workspace_agent")

def run_once(settings: Settings | None=None, *, client=None, store=None, sender=send_research_report) -> dict:
    settings=settings or Settings()
    settings.validate()
    client=client or EliaQuantReadOnlyClient(settings.readonly_base_url,settings.readonly_token,settings.request_timeout_seconds)
    store=store or ResearchStore(settings.database_path)
    run_id=store.start_run({"symbols":list(settings.symbols),"timeframes":list(settings.timeframes),"dry_run":settings.dry_run})
    all_results=[]
    workspace_cards=[]
    backtest_results=[]
    bars_by_symbol={}
    errors=[]
    warnings=[]
    card_publication={"status":"disabled"}
    protection_alerts=[]
    signal_reviews=[]
    pending_protection_alerts=[]
    try:
        try:
            context=client.market_context()
        except Exception as exc:
            context={"dxy":{"valid":False},"news":{"status":"unknown"}}
            errors.append(f"market_context:{type(exc).__name__}")
            log.warning("ELIA QUANT market context unavailable: %s", str(exc)[:180] if type(exc).__name__ == "DataProviderError" else type(exc).__name__)
        for symbol in settings.symbols:
            bars={}
            bars_by_symbol[symbol]=bars
            for timeframe in settings.timeframes:
                try:
                    payload=client.candles(symbol,timeframe)
                    bars[timeframe]=payload["candles"]
                    store.save_candles(symbol,timeframe,payload["source"],payload["candles"])
                except DataProviderError as exc:
                    message = str(exc)
                    if "Insufficient validated" in message or "Insufficient closed candles" in message:
                        warnings.append(f"{symbol}_{timeframe}:INSUFFICIENT_CANDLES")
                    else:
                        errors.append(f"{symbol}_{timeframe}:{type(exc).__name__}")
                except Exception as exc:
                    errors.append(f"{symbol}_{timeframe}:{type(exc).__name__}")
            if bars:
                all_results.extend(run_engines(symbol,bars,context))
            else:
                all_results.extend([{"engine_id":name,"symbol":symbol,"horizon":horizon,"status":"NO_VERIFIED_DATA",
                    "evidence_state":"RESEARCH_ONLY","decision":"OBSERVE_ONLY","facts":{"reason":"No valid read-only candles were received."}}
                    for name,horizon in (("TECH_SCALP","SCALP"),("TECH_SWING","SWING"),("TECH_MULTI_DAY","MULTI_DAY"),("TECH_REVERSAL","SCALP"),("FORECAST_STATISTICAL","SWING"),("FORECAST_AI","MULTI_DAY"),("CONTEXT_DXY","ALL"),("CONTEXT_NEWS_MACRO","ALL"))])
            symbol_cards=build_workspace_cards(symbol,bars,context)
            workspace_cards.extend(symbol_cards)
            store.save_engine_results(run_id,[{
                "engine_id":"WORKSPACE_CARD_"+card["card_type"],
                "symbol":symbol,
                "horizon":card["card_type"],
                "status":card["status"],
                "evidence_state":card["evidence_state"],
                "decision":card["decision"],
                "facts":card["facts"],
                "card":card,
            } for card in symbol_cards])
        # Cross-symbol and multi-timeframe intelligence runs after the complete read-only snapshot is assembled.
        intelligence_results = build_market_intelligence(bars_by_symbol, context)
        all_results.extend(intelligence_results)
        coverage = next((item.get("facts", {}) for item in intelligence_results
                         if item.get("engine_id") == "MARKET_INTELLIGENCE_CONTEXT_COVERAGE"), {})
        feed_gaps = list(coverage.get("external_feeds_not_connected") or [])
        if coverage.get("dxy_status") != "AVAILABLE":
            feed_gaps.append("DXY_VALIDATED_FEED")
        observed_regimes = [
            frame.get("regime")
            for item in intelligence_results
            if item.get("engine_id") == "MARKET_INTELLIGENCE_PRICE_ACTION"
            for frame in (item.get("facts", {}).get("timeframes") or {}).values()
            if frame.get("regime") in {"TRENDING", "RANGING", "TRANSITION"}
        ]
        regime_instability = "TRANSITION" in observed_regimes or len(set(observed_regimes)) > 1
        research_hypotheses = generate_research_hypotheses({
            "feed_gaps": feed_gaps,
            "regime_instability": regime_instability,
            "family": "ALL_FAMILIES",
            "session": "UNKNOWN",
            "regime": "MIXED_OR_UNKNOWN",
        })
        generated_research_tools = invent_research_tools(
            family="ALL_FAMILIES",
            context_gaps=feed_gaps,
            regime="TRANSITION" if regime_instability else "MIXED_OR_UNKNOWN",
        )
        evaluated_research_tools = evaluate_invented_tools(generated_research_tools, intelligence_results)
        method_selection = select_methods([], session=None, regime=None)
        all_results.append({
            "engine_id": "AUTONOMOUS_RESEARCH_DIRECTOR",
            "symbol": "FX_UNIVERSE",
            "horizon": "ALL",
            "status": "AVAILABLE",
            "evidence_state": "RESEARCH_ONLY",
            "decision": "OBSERVE_AND_PROPOSE_ONLY",
            "facts": {
                "method_selection": method_selection,
                "validated_candidate_registry_count": 0,
                "candidate_registry_state": "NOT_YET_CONNECTED",
                "research_hypotheses": research_hypotheses,
                "generated_research_tools": generated_research_tools,
                "generated_research_tool_count": len(generated_research_tools),
                "evaluated_research_tool_values": evaluated_research_tools,
                "evaluated_research_tool_value_count": sum(1 for item in evaluated_research_tools if item.get("value") is not None),
                "regime_instability_observed": regime_instability,
                "feed_gaps": sorted(set(feed_gaps)),
                "session_state": "UNKNOWN_UNTIL_UTC_SESSION_CLASSIFIER_IS_VALIDATED",
                "live_change_allowed": False,
                "execution_enabled": False,
            },
        })
        store.save_engine_results(run_id,all_results)
        app_scan_result = None
        if settings.signal_sink_enabled:
            try:
                app_scan_result = fetch_elia_quant_signals(
                    settings.signal_sink_url, settings.signal_sink_token,
                    timeout=settings.request_timeout_seconds + 10,
                )
            except Exception as exc:
                errors.append(f"elia_quant_scan:{type(exc).__name__}")
                log.warning("ELIA QUANT signal feed unavailable: %s", str(exc)[:180] if type(exc).__name__ == "SignalSinkError" else type(exc).__name__)
        if app_scan_result:
            log.info("ELIA QUANT signal feed OK: state=%s active=%s new_events=%s", app_scan_result.get("status"), (app_scan_result.get("summary") or {}).get("signals", 0), (app_scan_result.get("audit") or {}).get("new_signal_events", 0))
        pending_signal_cards = []
        active_signal_cards = list((app_scan_result or {}).get("signal_cards") or [])
        signal_reviews = store.review_signal_outcomes(
            active_signal_cards, bars_by_symbol, signal_feed_available=bool(app_scan_result)
        )
        review_by_id = {item.get("signal_id"): item for item in signal_reviews}
        for signal in active_signal_cards:
            signal["review"] = review_by_id.get(signal.get("signal_id"))
        reversal_alerts = evaluate_protection_alerts(active_signal_cards, bars_by_symbol, context) if active_signal_cards else []
        candidate_alerts = []
        for card in workspace_cards:
            facts = card.get("facts") if isinstance(card.get("facts"), dict) else {}
            candidate = facts.get("candidate") if isinstance(facts.get("candidate"), dict) else None
            if not candidate or not candidate.get("candidate_id"):
                continue
            card_type = str(card.get("card_type") or "").upper()
            is_reversal = card_type == "FUTURE_TURNING_POINT"
            alert_type = "TYPE4_RESEARCH_CANDIDATE" if is_reversal else "DEMO_SIGNAL_CANDIDATE"
            action = "TYPE4_RESEARCH_CANDIDATE" if is_reversal else "DEMO_SIGNAL_CANDIDATE"
            candidate_horizon = str(candidate.get("horizon") or ("REVERSAL" if is_reversal else card_type))
            candidate_alerts.append({
                "event_id": str(candidate["candidate_id"]),
                "signal_id": str(candidate["candidate_id"]),
                "workspace_project_id": os.environ.get("ELIA_WORKSPACE_PROJECT_ID", "ELIA_WORKSPACE_AGENT"),
                "source": "WORKSPACE_AGENT",
                "engine_id": str(candidate.get("engine_id") or card_type),
                "expires_at_ms": candidate.get("expires_at_ms") or candidate.get("valid_until_ms"),
                "alert_type": alert_type,
                "symbol": card["symbol"], "horizon": candidate_horizon,
                "direction": candidate["direction"], "severity": str(candidate.get("tier") or "FORMING"),
                "tier": str(candidate.get("tier") or "FORMING"),
                "tier_index": int(candidate.get("tier_index") or 3),
                "score": candidate.get("score"),
                "action": action,
                "recommendation": (
                    "نامزد آزمایشی برگشت احتمالی؛ خرید نزدیک کف/فروش نزدیک سقف."
                    if is_reversal else f"نامزد آزمایشی {candidate_horizon} بر پایه شواهد وزنی؛ نیازمند ارزیابی."
                ),
                "current_price": candidate.get("entry"), "entry": candidate.get("entry"),
                "stop_loss": candidate.get("stop_loss"),
                "take_profits": candidate.get("take_profits") or [],
                "profit_pips": None, "max_score": 100,
                "reason_codes": list((candidate.get("evidence") or {}).keys())[:6],
                "timeframes": [{"timeframe": candidate.get("timeframe") or facts.get("timeframe") or candidate_horizon}],
                "generated_at_ms": int(__import__("time").time()*1000),
                "signal_created_ms": candidate.get("source_candle_ts") or int(__import__("time").time()*1000),
                "timeframe": candidate.get("timeframe") or facts.get("timeframe"),
                "execution_enabled": False,
                "disclaimer": candidate.get("warning"),
            })
        # Review research candidates against subsequent validated closed candles too.
        # Ambiguous same-candle TP/SL touches remain explicitly ambiguous.
        candidate_reviews = store.review_signal_outcomes(
            candidate_alerts, bars_by_symbol, signal_feed_available=False
        ) if candidate_alerts else []
        candidate_review_by_id = {item.get("signal_id"): item for item in candidate_reviews}
        for candidate_alert in candidate_alerts:
            candidate_alert["review"] = candidate_review_by_id.get(candidate_alert.get("signal_id"))
        signal_reviews.extend(candidate_reviews)
        audit_timezone = os.getenv("WORKSPACE_AUDIT_TIMEZONE", "Europe/Berlin")
        due_day = due_audit_day(timezone_name=audit_timezone, completed_days=store.completed_daily_audit_days())
        daily_audit = build_daily_audit(
            signal_reviews,
            day=due_day,
            timezone_name=audit_timezone,
        ) if due_day else build_daily_audit(signal_reviews, timezone_name=audit_timezone)
        nightly_finalized = False
        if due_day and store.claim_daily_audit(due_day):
            try:
                store.complete_daily_audit(due_day, run_id, daily_audit)
                nightly_finalized = True
            except Exception:
                store.fail_daily_audit(due_day)
                raise
        daily_audit["nightly_cutoff_due"] = due_day is not None
        daily_audit["nightly_audit_persisted"] = nightly_finalized
        daily_audit["nightly_cutoff_local_time"] = "22:30"
        daily_audit_result = {
            "engine_id": "DAILY_FOUR_FAMILY_AUDIT",
            "symbol": "FX_UNIVERSE",
            "horizon": "ALL",
            "status": "AVAILABLE",
            "evidence_state": "RESEARCH_ONLY",
            "decision": "AUDIT_AND_PROPOSE_IMPROVEMENTS",
            "facts": daily_audit,
        }
        all_results.append(daily_audit_result)
        store.save_engine_results(run_id, [daily_audit_result])
        if nightly_finalized:
            evolution_plan = build_autonomous_evolution_plan(daily_audit)
            specialist_panel = run_specialist_panel(daily_audit)
            evolution_plan["specialist_panel"] = specialist_panel
            evolution_plan["specialist_panel_count"] = specialist_panel["specialist_count"]
            evolution_result = {
                "engine_id": "AUTONOMOUS_RESEARCH_EVOLUTION_DIRECTOR",
                "symbol": "FX_UNIVERSE",
                "horizon": "ALL",
                "status": "AVAILABLE",
                "evidence_state": "RESEARCH_ONLY",
                "decision": "GENERATE_AND_PRIORITIZE_FAMILY_RESEARCH_WITHOUT_LIVE_CHANGE",
                "facts": evolution_plan,
            }
            all_results.append(evolution_result)
            store.save_engine_results(run_id, [evolution_result])
        protection_alerts = reversal_alerts + candidate_alerts
        store.enqueue_protection_alerts(protection_alerts)
        pending_protection_alerts = store.pending_protection_alerts(limit=36)
        if settings.card_sink_enabled:
            try:
                card_publication = publish_workspace_cards(
                    settings.card_sink_url, settings.card_sink_token,
                    run_id=run_id, cards=workspace_cards,
                    protection_alerts=protection_alerts,
                    active_signals=active_signal_cards,
                    signal_feed_available=bool(app_scan_result),
                    signal_reviews=signal_reviews,
                    status="PARTIAL" if warnings or errors else "COMPLETED",
                )
                log.info("Workspace Agent card publication status=%s stored=%s run_id=%s",
                    card_publication.get("status"), card_publication.get("stored"), run_id)
            except Exception as exc:
                warnings.append(f"card_publication:{type(exc).__name__}")
                card_publication={"status":"failed","error":type(exc).__name__}
        if app_scan_result:
            discovered = ((app_scan_result.get("audit") or {}).get("created_signals") or [])
            store.enqueue_signal_cards(discovered)
            store.reconcile_pending_signal_cards([
                str(card.get("signal_id")) for card in discovered
                if isinstance(card, dict) and card.get("signal_id")
            ])
            pending_signal_cards = store.pending_signal_cards(limit=36)
            app_scan_result["audit"]["new_signal_events"] = len(pending_signal_cards)
            app_scan_result["signal_cards"] = pending_signal_cards
            app_scan_result["symbols"] = {}
            for card in pending_signal_cards:
                app_scan_result["symbols"].setdefault(card["symbol"], {"signals": []})["signals"].append(card)
        try:
            configured_costs=json.loads(os.getenv("ELIA_BACKTEST_COSTS_JSON","{}"))
            if not isinstance(configured_costs,dict):
                configured_costs={}
        except (TypeError,ValueError):
            configured_costs={}
            errors.append("backtest_costs:invalid_json")
        for symbol in settings.symbols:
            costs=configured_costs.get(symbol,{})
            if not isinstance(costs,dict): costs={}
            for timeframe in ("M15","H1"):
                if timeframe not in bars_by_symbol.get(symbol,{}):
                    continue
                try:
                    result=evaluate_ema_baseline(
                        bars_by_symbol[symbol][timeframe],
                        round_trip_cost_pips=costs.get("round_trip_cost_pips"),
                        swap_pips_per_bar=costs.get("swap_pips_per_bar"),
                    )
                    backtest_results.append({"symbol":symbol,"timeframe":timeframe,**result})
                except (TypeError,ValueError):
                    backtest_results.append({"symbol":symbol,"timeframe":timeframe,"status":"INVALID_COST_CONFIGURATION","evidence_state":"RESEARCH_ONLY"})
        store.save_backtests(run_id,backtest_results)
        report=build_report(run_id,all_results,context,backtest_results,app_scan_result=app_scan_result,workspace_cards=workspace_cards)
        stable_report="\n".join(report.splitlines()[1:])
        report_digest=hashlib.sha256(stable_report.encode("utf-8")).hexdigest()
        new_signal_events=int(((app_scan_result or {}).get("audit") or {}).get("new_signal_events") or 0)
        active_signals=int(((app_scan_result or {}).get("summary") or {}).get("signals") or 0)
        signal_ids=[str(card.get("signal_id")) for card in pending_signal_cards if card.get("signal_id")]
        protection_ids=[str(item.get("event_id")) for item in pending_protection_alerts if item.get("event_id")]
        if settings.dry_run:
            delivery={"status":"dry_run","pending_signal_events":len(pending_signal_cards),"pending_protection_alerts":len(pending_protection_alerts)}
        elif not settings.telegram_enabled:
            delivery={"status":"disabled","pending_signal_events":len(pending_signal_cards),"pending_protection_alerts":len(pending_protection_alerts)}
        elif not pending_signal_cards and not pending_protection_alerts and not nightly_finalized:
            delivery={"status":"no_new_signal","active_signals":active_signals}
        else:
            alert_blocks=[]
            # Deliver queued ELIA QUANT core signal events through Telegram as well.
            # Outbox acknowledgement remains gated on a successful send response.
            for item in pending_signal_cards:
                alert_blocks.append(_telegram_signal_card(item))
            for item in pending_protection_alerts:
                if item.get("alert_type") in {"TYPE4_RESEARCH_CANDIDATE", "DEMO_SIGNAL_CANDIDATE"}:
                    alert_blocks.append(_telegram_signal_card(item))
                else:
                    macro=item.get("macro_context") if isinstance(item.get("macro_context"),dict) else {}
                    nearby=macro.get("nearby_high_impact_events") if isinstance(macro.get("nearby_high_impact_events"),list) else []
                    macro_line=f"DXY: {macro.get('dxy_value','—')} (context only) | خبر HIGH نزدیک: {', '.join(str(x.get('currency'))+' '+str(x.get('name')) for x in nearby[:3]) or 'ندارد/داده موجود نیست'}"
                    plain_lines=[
                        f"⚠️ حفاظت سود | {item.get('severity')} | {item.get('symbol')} {item.get('direction')} ({item.get('horizon')})",
                        f"اقدام پیشنهادی: {item.get('recommendation')}",
                        f"ورود: {_telegram_price(item.get('entry'), str(item.get('symbol') or ''))} | حدضرر فعلی: {_telegram_price(item.get('stop_loss'), str(item.get('symbol') or ''))} | اهداف: {' / '.join(_telegram_price(x, str(item.get('symbol') or '')) for x in item.get('take_profits', []))}",
                        f"آخرین بسته‌شدن معتبر: {_telegram_price(item.get('current_price'), str(item.get('symbol') or ''))} | سود تقریبی نسبت به ورود: {item.get('profit_pips')} pip",
                        f"امتیاز شواهد: {item.get('score')}/{item.get('max_score')} | بازه‌ها: {', '.join(x.get('timeframe', '') for x in item.get('timeframes', []))}",
                        macro_line,
                        "این هشدار دستور بستن معامله نیست؛ تصمیم نهایی با کاربر است.",
                    ]
                    alert_blocks.append(html.escape("\n".join(plain_lines)))
            alert_text="\n\n".join(alert_blocks)
            if alert_text:
                message=alert_text + ("\n\n"+html.escape(report) if report else "")
            else:
                message=html.escape(report[:3900])
            try:
                delivery=sender(message)
                store.mark_signal_cards_delivered(signal_ids)
                store.mark_protection_alerts_delivered(protection_ids)
                delivery={**(delivery if isinstance(delivery,dict) else {}),"status":"sent",
                    "signal_count":len(signal_ids),"protection_alert_count":len(protection_ids)}
            except Exception as exc:
                error=str(exc)[:180] if isinstance(exc,TelegramDeliveryError) else type(exc).__name__
                store.record_signal_delivery_failure(signal_ids,error)
                store.record_protection_alert_failure(protection_ids,error)
                # The delivery exception is sanitized and never contains the bot token or chat credentials.
                log.warning("Telegram delivery failed: %s", error)
                errors.append(f"telegram_delivery:{type(exc).__name__}")
                delivery={"status":"failed","error":error,"pending_signal_events":len(signal_ids),
                    "pending_protection_alerts":len(protection_ids)}
        store.save_report(run_id,delivery.get("status","unknown"),report,report_digest)
        status="PARTIAL" if errors or warnings else "COMPLETED"
        store.finish_run(run_id,status,{"errors":errors,"warnings":warnings,"result_count":len(all_results),"backtest_count":len(backtest_results),"workspace_card_count":len(workspace_cards),"card_publication":card_publication,"app_scan":app_scan_result,"protection_alerts":protection_alerts,"signal_reviews":signal_reviews,"delivery":delivery})
        journal=store.summary()
        return {"run_id":run_id,"status":status,"errors":errors,"warnings":warnings,"result_count":len(all_results),"backtest_count":len(backtest_results),"workspace_card_count":len(workspace_cards),"workspace_cards":workspace_cards,"card_publication":card_publication,"app_scan":app_scan_result,"protection_alerts":protection_alerts,"signal_reviews":signal_reviews,"delivery":delivery,"journal":journal,"report":report}
    except Exception as exc:
        store.finish_run(run_id,"FAILED",{"error":type(exc).__name__})
        raise

def run_forever(settings: Settings | None=None) -> None:
    import time
    settings=settings or Settings()
    settings.validate()
    log.info("Starting ELIA research worker; dry_run=%s interval=%ss",settings.dry_run,settings.interval_seconds)
    if settings.telegram_enabled and not settings.dry_run:
        try:
            destination = verify_telegram_destination()
            log.info("Telegram destination preflight status=%s", destination.get("status"))
        except TelegramDeliveryError as exc:
            log.warning("Telegram destination preflight failed: %s", str(exc)[:180])
    while True:
        try:
            result=run_once(settings)
            log.info("Research run %s status=%s results=%s backtests=%s delivery=%s errors=%s warnings=%s journal=%s",result["run_id"],result["status"],result["result_count"],result["backtest_count"],result["delivery"]["status"],result["errors"],result.get("warnings",[]),result["journal"])
        except Exception:
            log.exception("Research cycle failed")
        time.sleep(settings.interval_seconds)
