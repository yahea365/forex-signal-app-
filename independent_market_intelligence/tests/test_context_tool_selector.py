from app.research.context_tool_selector import ToolIdentity, ToolObservation, select_context_tool
import pytest

def obs(i, tool, net, session="EUROPE", news="NO_HIGH_IMPACT", family="SCALP"):
    identity=ToolIdentity(tool,"v1",family,"EURUSD",session,"TREND",news,"M5",
                          "hyp-"+tool,("source-feed",))
    return ToolObservation(identity,f"out-{tool}-{i}",f"2026-01-{i%20+1:02d}T10:00:00Z",
        f"2026-01-{i%20+1:02d}T10:05:00Z",net,True,True,"preregistered",f"case-{i}")

def test_tool_id_is_scoped_to_session_news_and_family():
    rows=[obs(i,"base",1) for i in range(120)]
    rows += [obs(i,"news-tool",5,news="DURING_NEWS") for i in range(120)]
    result=select_context_tool(rows,family="SCALP",symbol="EURUSD",session="EUROPE",
        regime="TREND",news_state="NO_HIGH_IMPACT",timeframe="M5",
        incumbent_tool_id="base",minimum_n=100)
    assert result["research_challenger"] is None
    assert "news-tool" not in result["tool_reports"]

def test_context_matched_challenger_is_research_only():
    rows=[obs(i,"base",1) for i in range(120)]
    rows += [obs(i,"adaptive-v2",5) for i in range(120)]
    result=select_context_tool(rows,family="SCALP",symbol="EURUSD",session="EUROPE",
        regime="TREND",news_state="NO_HIGH_IMPACT",timeframe="M5",
        incumbent_tool_id="base",minimum_n=100)
    assert result["research_challenger"]=="adaptive-v2"
    assert result["automatic_switch"] is False
    assert result["production_promotion"] is False

def test_invalid_scope_and_in_sample_outcome_fail_closed():
    identity=ToolIdentity("x","v1","BAD","EURUSD","EUROPE","TREND","UNKNOWN","M5","h",("src",))
    row=ToolObservation(identity,"o","2026-01-01","2026-01-02",1,True,True,"pre")
    with pytest.raises(ValueError): row.validate()
    identity=ToolIdentity("x","v1","SCALP","EURUSD","EUROPE","TREND","UNKNOWN","M5","h",("src",))
    row=ToolObservation(identity,"o","2026-01-01","2026-01-02",1,True,False,"pre")
    with pytest.raises(ValueError): row.validate()

def test_selector_uses_paired_same_market_cases_not_unmatched_means():
    rows = [obs(i, "base", 1) for i in range(120)]
    rows += [obs(i, "adaptive-v2", 4) for i in range(100)]
    # Add 30 high-return observations only for cases absent from the incumbent.
    rows += [obs(i + 200, "adaptive-v2", 100) for i in range(30)]
    result = select_context_tool(rows, family="SCALP", symbol="EURUSD",
        session="EUROPE", regime="TREND", news_state="NO_HIGH_IMPACT",
        timeframe="M5", incumbent_tool_id="base", minimum_n=100)
    report = result["tool_reports"]["adaptive-v2"]
    assert report["paired_n"] == 100
    assert report["paired_delta_bps"] == 3
    assert result["research_challenger"] == "adaptive-v2"


def test_selector_rejects_mixed_versions_in_one_tool_summary():
    rows = [obs(i, "base", 1) for i in range(120)]
    rows += [obs(i, "challenger", 5) for i in range(120)]
    # Tool identity version is part of the evidence; don't pool v1 and v2.
    rows.append(ToolObservation(
        ToolIdentity("challenger", "v2", "SCALP", "EURUSD", "EUROPE",
                     "TREND", "NO_HIGH_IMPACT", "M5", "hyp-challenger",
                     ("source-feed",)),
        "out-v2-extra", "2026-01-01T10:00:00Z", "2026-01-01T10:05:00Z",
        5, True, True, "preregistered", "case-extra"))
    result = select_context_tool(rows, family="SCALP", symbol="EURUSD",
        session="EUROPE", regime="TREND", news_state="NO_HIGH_IMPACT",
        timeframe="M5", incumbent_tool_id="base", minimum_n=100)
    assert result["tool_reports"]["challenger"]["comparison_eligible"] is False
    assert result["research_challenger"] is None


def test_selector_requires_market_case_id_for_paired_validation():
    identity = ToolIdentity("x", "v1", "SCALP", "EURUSD", "EUROPE",
                             "TREND", "UNKNOWN", "M5", "h", ("src",))
    row = ToolObservation(identity, "o", "2026-01-01", "2026-01-02",
                          1, True, True, "pre")
    with pytest.raises(ValueError, match="Matched market-case"):
        row.validate()
