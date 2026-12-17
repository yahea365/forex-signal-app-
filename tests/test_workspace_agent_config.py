import pytest
from workspace_agent.config import Settings

BASE="https://elia-quant.example"
def base(tmp_path):
    return dict(readonly_base_url=BASE,readonly_token="readonly-token",
        database_path=str(tmp_path/"agent.sqlite3"),interval_seconds=60)

def test_signal_sink_accepts_exact_existing_signal_get_route(tmp_path):
    settings=Settings(**base(tmp_path),signal_sink_enabled=True,
        signal_sink_url=BASE+"/api/quant/research-agent/signals",
        signal_sink_token="service-token")
    settings.validate()

def test_signal_sink_rejects_scan_post_route(tmp_path):
    settings=Settings(**base(tmp_path),signal_sink_enabled=True,
        signal_sink_url=BASE+"/api/research-agent/scan",signal_sink_token="service-token")
    with pytest.raises(ValueError): settings.validate()

def test_signal_sink_rejects_http_and_query_routes(tmp_path):
    for url in (BASE.replace("https","http")+"/api/quant/research-agent/signals",
                BASE+"/api/quant/research-agent/signals?run=1"):
        settings=Settings(**base(tmp_path),signal_sink_enabled=True,
            signal_sink_url=url,signal_sink_token="service-token")
        with pytest.raises(ValueError): settings.validate()

def test_card_sink_accepts_exact_research_ingest_route(tmp_path):
    settings=Settings(**base(tmp_path),card_sink_enabled=True,
        card_sink_url=BASE+"/api/quant/research-agent/ingest",card_sink_token="ingest-token")
    settings.validate()

def test_readonly_api_credentials_are_required(tmp_path):
    with pytest.raises(ValueError): Settings(database_path=str(tmp_path/"db.sqlite3")).validate()


def test_signal_sink_requires_separate_service_token(tmp_path):
    settings=Settings(**base(tmp_path),signal_sink_enabled=True,
        signal_sink_url=BASE+"/api/quant/research-agent/signals")
    with pytest.raises(ValueError): settings.validate()


def test_card_sink_requires_separate_ingest_token(tmp_path):
    settings=Settings(**base(tmp_path),card_sink_enabled=True,
        card_sink_url=BASE+"/api/quant/research-agent/ingest")
    with pytest.raises(ValueError): settings.validate()
