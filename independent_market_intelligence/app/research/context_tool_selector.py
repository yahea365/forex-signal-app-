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
    market_case_id: str | None = None

    def validate(self) -> None:
        self.identity.validate()
        if not all((self.outcome_id, self.entry_time, self.exit_time, self.preregistration_id)):
            raise ValueError("Outcome identity and preregistration required")
        if not self.closed or not self.is_oos:
            raise ValueError("Selector accepts closed OOS results only")
        if self.exit_time < self.entry_time:
            raise ValueError("Invalid temporal order")
        if not self.market_case_id:
            raise ValueError("Matched market-case identity required for paired comparison")

def select_context_tool(observations: Sequence[ToolObservation], *,
                        family: str, symbol: str, session: str, regime: str,
                        news_state: str, timeframe: str, incumbent_tool_id: str,
                        minimum_n: int = 100, minimum_edge_bps: float = 1.0,
                        confidence_z: float = 1.96) -> dict:
    """Compare preregistered OOS tools on the exact same market-case IDs.

    Each tool must have one immutable version, hypothesis and preregistration
    scope in this report. Unpaired outcomes or mixed versions are not pooled.
    The estimate is a paired difference; it remains a research screen only.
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

    reports={}
    clean_by_tool={}
    for tool,rows in by_tool.items():
        versions={r.identity.version for r in rows}
        hypotheses={r.identity.hypothesis_id for r in rows}
        preregistrations={r.preregistration_id for r in rows}
        cases=[r.market_case_id for r in rows]
        unique_cases=len(set(cases))==len(cases)
        homogeneous=len(versions)==len(hypotheses)==len(preregistrations)==1
        clean=unique_cases and homogeneous
        if clean:
            clean_by_tool[tool]={r.market_case_id:r for r in rows}
        vals=[r.net_return_bps for r in rows]
        reports[tool]={
            "n":len(vals),"mean_net_bps":sum(vals)/len(vals) if vals else 0,
            "versions":sorted(versions),"hypotheses":sorted(hypotheses),
            "preregistrations":sorted(preregistrations),
            "unique_market_cases":len(set(cases)),
            "comparison_eligible":clean,
            "ineligibility_reason":None if clean else
                ("DUPLICATE_MARKET_CASE" if not unique_cases else "MIXED_VERSION_HYPOTHESIS_OR_PREREGISTRATION"),
        }
    base=clean_by_tool.get(incumbent_tool_id,{})
    eligible=[]
    for tool,rows in clean_by_tool.items():
        if tool==incumbent_tool_id:
            continue
        shared=sorted(set(base).intersection(rows))
        if len(shared)<minimum_n:
            reports[tool].update({"paired_n":len(shared),"status":"INSUFFICIENT_MATCHED_CASES"})
            continue
        differences=[rows[key].net_return_bps-base[key].net_return_bps for key in shared]
        delta=sum(differences)/len(differences)
        if len(differences)<2:
            se=float("inf")
        else:
            variance=sum((x-delta)**2 for x in differences)/(len(differences)-1)
            se=(variance/len(differences))**0.5
        lower=delta-confidence_z*se
        reports[tool].update({"paired_n":len(shared),"paired_delta_bps":delta,
                              "ci_lower_bps":lower,"status":"PAIRED_OOS_RESEARCH_SCREEN"})
        if delta>=minimum_edge_bps and lower>0:
            eligible.append((lower,delta,tool))
    eligible.sort(reverse=True)
    recommendation=eligible[0][2] if eligible else None
    return {"scope":{"family":family,"symbol":symbol,"session":session,"regime":regime,
        "news_state":news_state,"timeframe":timeframe},
        "incumbent_tool_id":incumbent_tool_id,"tool_reports":reports,
        "research_challenger":recommendation,
        "status":"RESEARCH_CHALLENGER_FOUND" if recommendation else "KEEP_INCUMBENT_OR_COLLECT",
        "automatic_switch":False,"signal_delivery_enabled":False,
        "execution_enabled":False,"production_promotion":False,
        "limitations":["Paired normal CI is preliminary; serial dependence needs block bootstrap",
        "Unequal/unmatched market-case outcomes are excluded from paired estimates",
        "Multiple tools/hypotheses require correction across the full preregistered test pool",
        "Selection results do not prove stable future performance"]}
