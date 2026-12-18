from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/quant_lab/mobile/index.html").read_text(encoding="utf-8")
JS = (ROOT / "app/quant_lab/mobile/static/quant.js").read_text(encoding="utf-8")
CSS = (ROOT / "app/quant_lab/mobile/static/quant.css").read_text(encoding="utf-8")

checks = {
    "history tab exists": 'data-tab="history"' in HTML and 'id="panel-history"' in HTML,
    "dedicated Workspace history tab exists": 'data-tab="workspace-history"' in HTML and 'id="panel-workspace-history"' in HTML and "if(name==='workspace-agent'||name==='workspace-history')" in JS,
    "home history shortcut exists": 'data-home-tab="history"' in HTML and 'id="historyQuickButton"' in HTML,
    "server history output exists": 'id="signalHistoryList"' in HTML and 'id="workspaceAgentHistoryPage"' in HTML,
    "automatic archive container exists": 'id="autoArchivedSignalCards"' in HTML,
    "history tab loads server history": "if(name==='history'){loadSignalHistory()" in JS,
    "Workspace isolated history API is wired": "/api/quant/research-agent/history?limit=100" in JS and "/api/quant/research-agent/signal-history?limit=300" in JS,
    "Workspace performance API is wired": "/api/quant/research-agent/performance" in JS and "renderWorkspaceAgentPerformance(performance)" in JS,
    "Workspace performance output exists": 'id="workspaceAgentPerformance"' in HTML,
    "scan history loads on navigation": "if(name==='scan-history')loadScanHistory()" in JS,
    "automatic archive waits three minutes": "AUTO_SIGNAL_ARCHIVE_DELAY_MS=180000" in JS,
    "all Workspace cards are tagged for archive": 'data-auto-archive="true"' in JS and "archiveLiveSignalCards" in JS and "data-archive-created-ms" in JS,
    "Workspace history renders isolated ledger rows": "renderWorkspaceAgentHistory({...history,signals:undefined,items:Array.isArray(signalHistory?.items)" in JS,
    "observation-only cards are not treated as trades": "OBSERVATION_ONLY" in JS and "مشاهده پژوهشی" in JS,
    "signal diagnostics are wired": "function renderSignalDiagnostics" in JS and "renderSignalDiagnostics(analysis,lastAnalysisAtMs)" in JS and "engine_diagnostics" in JS,
    "signal cards are viewport constrained": ".signal-card,.card,.wa-signal-ticket{width:100%;overflow:hidden" in CSS,
    "small-screen signal grid collapses": "@media(max-width:520px)" in CSS and ".signal-grid{grid-template-columns:minmax(0,1fr)}" in CSS,
}

failed = [name for name, ok in checks.items() if not ok]
for name, ok in checks.items():
    print(("PASS" if ok else "FAIL") + " - " + name)
if failed:
    raise SystemExit("Mobile UI contract audit failed: " + ", ".join(failed))
print(f"Mobile UI contract audit passed ({len(checks)} checks).")
