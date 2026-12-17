"""One-cycle orchestration for the isolated research agent."""
from __future__ import annotations
import logging, json, os, hashlib
from .config import Settings
from .backtest import evaluate_ema_baseline
from .data_provider import EliaQuantReadOnlyClient, DataProviderError
from .engines import run_engines
from .report import build_report
from .store import ResearchStore
from .telegram_delivery import send_research_report, TelegramDeliveryError
from .signal_sink import trigger_elia_quant_scan

log=logging.getLogger("elia.workspace_agent")

def run_once(settings: Settings | None=None, *, client=None, store=None, sender=send_research_report) -> dict:
    settings=settings or Settings()
    settings.validate()
    client=client or EliaQuantReadOnlyClient(settings.readonly_base_url,settings.readonly_token,settings.request_timeout_seconds)
    store=store or ResearchStore(settings.database_path)
    run_id=store.start_run({"symbols":list(settings.symbols),"timeframes":list(settings.timeframes),"dry_run":settings.dry_run})
    all_results=[]
    backtest_results=[]
    bars_by_symbol={}
    errors=[]
    try:
        try:
            context=client.market_context()
        except Exception as exc:
            context={"dxy":{"valid":False},"news":{"status":"unknown"}}
            errors.append(f"market_context:{type(exc).__name__}")
        for symbol in settings.symbols:
            bars={}
            bars_by_symbol[symbol]=bars
            if symbol == "USDJPY":
                errors.append("USDJPY:ELIA98_READONLY_CANDLE_ENDPOINT_NOT_SUPPORTED")
                all_results.extend([{
                    "engine_id":name,"symbol":symbol,"horizon":horizon,
                    "status":"DATA_UNAVAILABLE","evidence_state":"RESEARCH_ONLY",
                    "decision":"OBSERVE_ONLY",
                    "facts":{"reason":"The configured ELIA 98 read-only candle API does not expose USDJPY. No substitute or synthetic price is used; ELIA QUANT core may independently report WAIT until its own verified JPY feed is available."}
                } for name,horizon in (
                    ("TECH_SCALP","SCALP"),("TECH_SWING","SWING"),
                    ("TECH_MULTI_DAY","MULTI_DAY"),("TECH_REVERSAL","SCALP"),
                    ("FORECAST_STATISTICAL","SWING"),("FORECAST_AI","MULTI_DAY"),
                    ("CONTEXT_DXY","ALL"),("CONTEXT_NEWS_MACRO","ALL")
                )])
                continue
            for timeframe in settings.timeframes:
                try:
                    payload=client.candles(symbol,timeframe)
                    bars[timeframe]=payload["candles"]
                    store.save_candles(symbol,timeframe,payload["source"],payload["candles"])
                except Exception as exc:
                    errors.append(f"{symbol}_{timeframe}:{type(exc).__name__}")
            if bars:
                all_results.extend(run_engines(symbol,bars,context))
            else:
                all_results.extend([{"engine_id":name,"symbol":symbol,"horizon":horizon,"status":"NO_VERIFIED_DATA",
                    "evidence_state":"RESEARCH_ONLY","decision":"OBSERVE_ONLY","facts":{"reason":"No valid read-only candles were received."}}
                    for name,horizon in (("TECH_SCALP","SCALP"),("TECH_SWING","SWING"),("TECH_MULTI_DAY","MULTI_DAY"),("TECH_REVERSAL","SCALP"),("FORECAST_STATISTICAL","SWING"),("FORECAST_AI","MULTI_DAY"),("CONTEXT_DXY","ALL"),("CONTEXT_NEWS_MACRO","ALL"))])
        store.save_engine_results(run_id,all_results)
        app_scan_result = None
        if settings.signal_sink_enabled:
            try:
                app_scan_result = trigger_elia_quant_scan(
                    settings.signal_sink_url, settings.signal_sink_token,
                    timeout=settings.request_timeout_seconds + 10,
                )
            except Exception as exc:
                errors.append(f"elia_quant_scan:{type(exc).__name__}")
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
        report=build_report(run_id,all_results,context,backtest_results,app_scan_result=app_scan_result)
        stable_report="\\n".join(report.splitlines()[1:])
        report_digest=hashlib.sha256(stable_report.encode("utf-8")).hexdigest()
        min_interval=max(60,int(os.getenv("ELIA_AGENT_REPORT_MIN_INTERVAL_SECONDS","900")))
        new_signal_events=int(((app_scan_result or {}).get("audit") or {}).get("new_signal_events") or 0)
        active_signals=int(((app_scan_result or {}).get("summary") or {}).get("signals") or 0)
        if settings.dry_run:
            delivery={"status":"dry_run","new_signal_events":new_signal_events}
        elif not settings.telegram_enabled:
            delivery={"status":"disabled","new_signal_events":new_signal_events}
        elif new_signal_events <= 0:
            delivery={"status":"no_new_signal","active_signals":active_signals}
        elif store.should_deliver_report(report_digest,min_interval):
            try:
                delivery=sender(report)
            except Exception as exc:
                errors.append(f"telegram_delivery:{type(exc).__name__}")
                delivery={"status":"failed","error":str(exc)[:180] if isinstance(exc,TelegramDeliveryError) else type(exc).__name__}
        else:
            delivery={"status":"suppressed_unchanged_or_rate_limited","new_signal_events":new_signal_events}
        store.save_report(run_id,delivery.get("status","unknown"),report,report_digest)
        status="PARTIAL" if errors else "COMPLETED"
        store.finish_run(run_id,status,{"errors":errors,"result_count":len(all_results),"backtest_count":len(backtest_results),"app_scan":app_scan_result,"delivery":delivery})
        journal=store.summary()
        return {"run_id":run_id,"status":status,"errors":errors,"result_count":len(all_results),"backtest_count":len(backtest_results),"app_scan":app_scan_result,"delivery":delivery,"journal":journal,"report":report}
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
            log.info("Research run %s status=%s results=%s backtests=%s delivery=%s journal=%s",result["run_id"],result["status"],result["result_count"],result["backtest_count"],result["delivery"]["status"],result["journal"])
        except Exception:
            log.exception("Research cycle failed")
        time.sleep(settings.interval_seconds)
