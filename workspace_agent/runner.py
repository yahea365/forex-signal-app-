"""One-cycle orchestration for the isolated research agent."""
from __future__ import annotations
import logging, json, os, hashlib
from .config import Settings
from .backtest import evaluate_ema_baseline
from .data_provider import EliaQuantReadOnlyClient, DataProviderError
from .engines import run_engines
from .cards import build_workspace_cards
from .report import build_report
from .store import ResearchStore
from .telegram_delivery import send_research_report, TelegramDeliveryError
from .signal_sink import fetch_elia_quant_signals
from .card_sink import publish_workspace_cards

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
        store.save_engine_results(run_id,all_results)
        if settings.card_sink_enabled:
            try:
                card_publication = publish_workspace_cards(
                    settings.card_sink_url, settings.card_sink_token,
                    run_id=run_id, cards=workspace_cards,
                    status="PARTIAL" if warnings or errors else "COMPLETED",
                )
            except Exception as exc:
                warnings.append(f"card_publication:{type(exc).__name__}")
                card_publication={"status":"failed","error":type(exc).__name__}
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
        if app_scan_result:
            discovered = ((app_scan_result.get("audit") or {}).get("created_signals") or [])
            store.enqueue_signal_cards(discovered)
            store.reconcile_pending_signal_cards([
                str(card.get("signal_id")) for card in discovered
                if isinstance(card, dict) and card.get("signal_id")
            ])
            pending_signal_cards = store.pending_signal_cards(limit=3)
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
        stable_report="\\n".join(report.splitlines()[1:])
        report_digest=hashlib.sha256(stable_report.encode("utf-8")).hexdigest()
        new_signal_events=int(((app_scan_result or {}).get("audit") or {}).get("new_signal_events") or 0)
        active_signals=int(((app_scan_result or {}).get("summary") or {}).get("signals") or 0)
        signal_ids=[str(card.get("signal_id")) for card in pending_signal_cards if card.get("signal_id")]
        if settings.dry_run:
            delivery={"status":"dry_run","pending_signal_events":len(pending_signal_cards)}
        elif not settings.telegram_enabled:
            delivery={"status":"disabled","pending_signal_events":len(pending_signal_cards)}
        elif not pending_signal_cards:
            delivery={"status":"no_new_signal","active_signals":active_signals}
        else:
            try:
                delivery=sender(report)
                store.mark_signal_cards_delivered(signal_ids)
                delivery={**(delivery if isinstance(delivery,dict) else {}),"status":"sent","signal_count":len(signal_ids)}
            except Exception as exc:
                error=str(exc)[:180] if isinstance(exc,TelegramDeliveryError) else type(exc).__name__
                store.record_signal_delivery_failure(signal_ids,error)
                errors.append(f"telegram_delivery:{type(exc).__name__}")
                delivery={"status":"failed","error":error,"pending_signal_events":len(signal_ids)}
        store.save_report(run_id,delivery.get("status","unknown"),report,report_digest)
        status="PARTIAL" if errors or warnings else "COMPLETED"
        store.finish_run(run_id,status,{"errors":errors,"warnings":warnings,"result_count":len(all_results),"backtest_count":len(backtest_results),"workspace_card_count":len(workspace_cards),"card_publication":card_publication,"app_scan":app_scan_result,"delivery":delivery})
        journal=store.summary()
        return {"run_id":run_id,"status":status,"errors":errors,"warnings":warnings,"result_count":len(all_results),"backtest_count":len(backtest_results),"workspace_card_count":len(workspace_cards),"workspace_cards":workspace_cards,"card_publication":card_publication,"app_scan":app_scan_result,"delivery":delivery,"journal":journal,"report":report}
    except Exception as exc:
        store.finish_run(run_id,"FAILED",{"error":type(exc).__name__})
        raise

def run_forever(settings: Settings | None=None) -> None:
    import time
    settings=settings or Settings()
    settings.validate()
    log.info("Starting ELIA research worker; dry_run=%s interval=%ss",settings.dry_run,settings.interval_seconds)
    while True:
        try:
            result=run_once(settings)
            log.info("Research run %s status=%s results=%s backtests=%s delivery=%s errors=%s warnings=%s journal=%s",result["run_id"],result["status"],result["result_count"],result["backtest_count"],result["delivery"]["status"],result["errors"],result.get("warnings",[]),result["journal"])
        except Exception:
            log.exception("Research cycle failed")
        time.sleep(settings.interval_seconds)
