"""One-cycle orchestration for the isolated research agent."""
from __future__ import annotations
import logging
from .config import Settings
from .data_provider import EliaQuantReadOnlyClient, DataProviderError
from .engines import run_engines
from .report import build_report
from .store import ResearchStore
from .telegram_delivery import send_research_report

log=logging.getLogger("elia.workspace_agent")

def run_once(settings: Settings | None=None, *, client=None, store=None, sender=send_research_report) -> dict:
    settings=settings or Settings()
    settings.validate()
    client=client or EliaQuantReadOnlyClient(settings.readonly_base_url,settings.readonly_token,settings.request_timeout_seconds)
    store=store or ResearchStore(settings.database_path)
    run_id=store.start_run({"symbols":list(settings.symbols),"timeframes":list(settings.timeframes),"dry_run":settings.dry_run})
    all_results=[]
    errors=[]
    try:
        try:
            context=client.market_context()
        except Exception as exc:
            context={"dxy":{"valid":False},"news":{"status":"unknown"}}
            errors.append(f"market_context:{type(exc).__name__}")
        for symbol in settings.symbols:
            bars={}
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
        report=build_report(run_id,all_results,context)
        delivery={"status":"dry_run" if settings.dry_run else "not_attempted"}
        if not settings.dry_run:
            delivery=sender(report)
        store.save_report(run_id,delivery.get("status","unknown"),report)
        status="PARTIAL" if errors else "COMPLETED"
        store.finish_run(run_id,status,{"errors":errors,"result_count":len(all_results),"delivery":delivery})
        return {"run_id":run_id,"status":status,"errors":errors,"result_count":len(all_results),"delivery":delivery,"report":report}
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
            log.info("Research run %s status=%s results=%s delivery=%s",result["run_id"],result["status"],result["result_count"],result["delivery"]["status"])
        except Exception:
            log.exception("Research cycle failed")
        time.sleep(settings.interval_seconds)
