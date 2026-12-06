"""Step 47: fail-closed EURUSD/GBPUSD pair-quality supervisor."""
from __future__ import annotations
from typing import Any
from independent_quote_ingress_step44 import IndependentQuoteIngress
from live_quote_pair_gate_step45 import LiveQuotePairGate


class MultiSymbolQuoteSupervisor:
    def __init__(self, *, max_sources_per_symbol: int = 3):
        self._ingress = {s: IndependentQuoteIngress(symbol=s, max_sources=max_sources_per_symbol)
                         for s in ("EURUSD", "GBPUSD")}
        self._gates = {s: LiveQuotePairGate(symbol=s) for s in ("EURUSD", "GBPUSD")}

    def add(self, observation: dict[str, Any]) -> dict[str, Any]:
        symbol = observation.get("symbol") if isinstance(observation, dict) else None
        if not isinstance(symbol, str) or symbol.strip().upper() not in self._ingress:
            raise ValueError("observation symbol must be EURUSD or GBPUSD")
        return self._ingress[symbol.strip().upper()].add(observation)

    def remove(self, *, symbol: str, source: str) -> bool:
        normalized = symbol.strip().upper() if isinstance(symbol, str) else ""
        if normalized not in self._ingress:
            raise ValueError("symbol must be EURUSD or GBPUSD")
        return self._ingress[normalized].remove(source)

    def evaluate(self, *, now_utc_ms: int) -> dict[str, Any]:
        reports = {}
        for symbol in ("EURUSD", "GBPUSD"):
            reports[symbol] = self._gates[symbol].evaluate(
                self._ingress[symbol].observations(), now_utc_ms=now_utc_ms)
        return {"schema_version": "1.0", "symbols": reports,
                "overall_status": "HEALTHY" if all(r["status"] == "HEALTHY" for r in reports.values()) else "WAIT",
                "signal_eligible": False, "execution_enabled": False,
                "provider_identity_verified": False, "independence_verified": False}
