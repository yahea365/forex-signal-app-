from app.research.context_tool_selector import ToolIdentity, ToolObservation, select_context_tool
import pytest

def obs(i, tool, net, session="EUROPE", news="NO_HIGH_IMPACT", family="SCALP"):
    identity=ToolIdentity(tool,"v1",family,"EURUSD",session,"TREND",news,"M5",
                          "hyp-"+tool,("source-feed",))
    return ToolObservation(identity,f"out-{tool}-{i}",f"2026-01-{i%20+1:02d}T10:00:00Z",
        f"2026-01-{i%20+1:02d}T10:05:00Z",net,True,True,"preregistered")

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
