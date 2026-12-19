"""Context-keyed research tool registry and conservative selector.

Tools are identified and versioned by family/symbol/session/regime/news-state/
timeframe. Performance comparisons are based on closed OOS net outcomes only.
This selector proposes a research configuration; it never sends or trades.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Sequence

FAMILIES = {"SCALP", "SWING", "MULTI_DAY", "FUTURE_TURNING_POINT"}
NEWS_STATES = {"NO_HIGH_IMPACT", "PRE_NEWS", "DURING_NEWS", "POST_NEWS", "UNKNOWN"}

@dataclass(frozen=True)
class ToolIdentity:
    tool_id: str
    version: str
    family: str
    symbol: str
    session: str
    regime: str
    news_state: str
    timeframe: str
    hypothesis_id: str
    source_ids: tuple[str, ...]

    def validate(self) -> None:
        if self.family not in FAMILIES:
            raise ValueError("Invalid family scope")
        if self.news_state not in NEWS_STATES:
            raise ValueError("Invalid news-state scope")
        if not all((self.tool_id, self.version, self.symbol, self.session,
                    self.regime, self.timeframe, self.hypothesis_id, self.source_ids)):
            raise ValueError("Tool identity must be fully scoped and sourced")

@dataclass(frozen=True)
class ToolObservation:
    identity: ToolIdentity
    outcome_id: str
    entry_time: str
    exit_time: str
    net_return_bps: float
    closed: bool
    is_oos: bool
    preregistration_id: str

    def validate(self) -> None:
        self.identity.validate()
        if not all((self.outcome_id, self.entry_time, self.exit_time, self.preregistration_id)):
            raise ValueError("Outcome identity and preregistration required")
        if not self.closed or not self.is_oos:
            raise ValueError("Selector accepts closed OOS results only")
        if self.exit_time < self.entry_time:
            raise ValueError("Invalid temporal order")

def select_context_tool(observations: Sequence[ToolObservation], *,
                        family: str, symbol: str, session: str, regime: str,
                        news_state: str, timeframe: str, incumbent_tool_id: str,
                        minimum_n: int = 100, minimum_edge_bps: float = 1.0,
                        confidence_z: float = 1.96) -> dict:
    """Compare fully context-matched, preregistered OOS tool outcomes.

    Tool version and hypothesis remain visible in reports. If a candidate is
    tested in a different news state/session/family/timeframe, it is not pooled.
    """
    if family not in FAMILIES or news_state not in NEWS_STATES:
        raise ValueError("Unknown selector context")
    scoped=[]
    for row in observations:
        row.validate()
        i=row.identity
        if (i.family,i.symbol,i.session,i.regime,i.news_state,i.timeframe)==(
            family,symbol,session,regime,news_state,timeframe):
            scoped.append(row)
    by_tool={}
    for row in scoped:
        by_tool.setdefault(row.identity.tool_id,[]).append(row)
    base=by_tool.get(incumbent_tool_id,[])
    reports={}
    for tool,rows in by_tool.items():
        vals=[r.net_return_bps for r in rows]
        reports[tool]={"n":len(vals),"mean_net_bps":sum(vals)/len(vals) if vals else 0,
            "versions":sorted({r.identity.version for r in rows}),
            "hypotheses":sorted({r.identity.hypothesis_id for r in rows})}
    eligible=[]
    if len(base)>=minimum_n:
        base_vals=[r.net_return_bps for r in base]
        base_mean=sum(base_vals)/len(base_vals)
        def se(values):
            if len(values)<2:return float("inf")
            mean=sum(values)/len(values)
            return (sum((x-mean)**2 for x in values)/(len(values)-1)/len(values))**0.5
        for tool,rows in by_tool.items():
            if tool==incumbent_tool_id or len(rows)<minimum_n:continue
            vals=[r.net_return_bps for r in rows]
            delta=sum(vals)/len(vals)-base_mean
            lower=delta-confidence_z*(se(vals)**2+se(base_vals)**2)**0.5
            reports[tool].update({"delta_bps":delta,"ci_lower_bps":lower})
            if delta>=minimum_edge_bps and lower>0:eligible.append((lower,delta,tool))
    eligible.sort(reverse=True)
    recommendation=eligible[0][2] if eligible else None
    return {"scope":{"family":family,"symbol":symbol,"session":session,"regime":regime,
        "news_state":news_state,"timeframe":timeframe},
        "incumbent_tool_id":incumbent_tool_id,"tool_reports":reports,
        "research_challenger":recommendation,
        "status":"RESEARCH_CHALLENGER_FOUND" if recommendation else "KEEP_INCUMBENT_OR_COLLECT",
        "automatic_switch":False,"signal_delivery_enabled":False,
        "execution_enabled":False,"production_promotion":False,
        "limitations":["Normal CI is a preliminary screen; serial dependence needs block bootstrap",
        "Repeated tool invention/selection requires correction across the full preregistered test pool",
        "Selection results do not prove stable future performance"]}

