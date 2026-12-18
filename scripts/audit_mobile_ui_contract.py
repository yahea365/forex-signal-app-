from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/quant_lab/mobile/index.html").read_text(encoding="utf-8")
JS = (ROOT / "app/quant_lab/mobile/static/quant.js").read_text(encoding="utf-8")
CSS = (ROOT / "app/quant_lab/mobile/static/quant.css").read_text(encoding="utf-8")
HISTORY_SOURCE = (ROOT / "app/workspace_agent_signal_history.py").read_text(encoding="utf-8")

checks = {
    "history tab exists": 'data-tab="history"' in HTML and 'id="panel-history"' in HTML,
    "home history shortcut exists": 'data-home-tab="history"' in HTML and 'id="historyQuickButton"' in HTML,
    "server history output exists": 'id="signalHistoryList"' in HTML and 'id="workspaceAgentHistoryPage"' in HTML,
    "Workspace history container exists": 'id="workspaceAgentHistoryPage"' in HTML,
    "history tab loads server history": "if(name==='history'){loadSignalHistory()" in JS,
    "Workspace history loads separately": "if(name==='workspace-history')loadWorkspaceAgent(true)" in JS,
    "Workspace TP/SL ledger API is wired": "/api/quant/research-agent/signal-history?limit=100" in JS,
    "Workspace performance API is wired": "/api/quant/research-agent/performance" in JS and "renderWorkspaceAgentPerformance(performance)" in JS,
    "Workspace performance output exists": 'id="workspaceAgentPerformance"' in HTML,
    "scan history loads on navigation": "if(name==='scan-history')loadScanHistory()" in JS,
    "automatic archive waits five minutes": "AUTO_SIGNAL_ARCHIVE_DELAY_MS=300000" in JS,
    "server Workspace archive waits five minutes": "ARCHIVE_AFTER_MS = 300_000" in HISTORY_SOURCE,
    "dedicated Workspace history page exists": 'data-tab="workspace-history"' in HTML and 'id="panel-workspace-history"' in HTML,
    "Workspace page displays only new signal candidates": "const cards=sourceCards.filter(card=>" in JS and "AUTO_SIGNAL_ARCHIVE_DELAY_MS" in JS,
    "Workspace auto archive excludes core signals": "const hostIds=['workspaceAgentCards']" in JS and 'data-archive-kind="workspace-agent"' in JS,
    "live signal cards are tagged for archive": 'data-auto-archive="true"' in JS and "archiveLiveSignalCards" in JS,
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
