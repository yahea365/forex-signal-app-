import json
from email.message import Message

import pytest

from workspace_agent.card_sink import CardSinkError, publish_workspace_cards


class FakeResponse:
    status = 200
    def __init__(self, payload):
        self.payload = payload
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, limit=-1):
        return json.dumps(self.payload).encode("utf-8")


def test_card_sink_posts_research_only_payload_to_exact_ingest_route():
    seen = {}
    def opener(request, timeout):
        seen["url"] = request.full_url
        seen["method"] = request.get_method()
        seen["headers"] = dict(request.header_items())
        seen["payload"] = json.loads(request.data.decode("utf-8"))
        seen["timeout"] = timeout
        return FakeResponse({"ok": True, "stored": 1, "run_id": 7, "execution_enabled": False})

    cards = [{"symbol": "EURUSD", "card_type": "SCALP",
              "evidence_state": "RESEARCH_ONLY", "decision": "OBSERVE_ONLY",
              "execution_enabled": False, "facts": {}}]
    result = publish_workspace_cards(
        "https://api.example.test/api/quant/research-agent/ingest",
        "secret", run_id=7, cards=cards, opener=opener,
    )
    assert result == {"status": "published", "stored": 1, "run_id": 7}
    assert seen["method"] == "POST"
    assert seen["headers"]["X-elia-research-ingest"] == "secret"
    assert seen["payload"]["execution_enabled"] is False
    assert seen["payload"]["cards"] == cards


@pytest.mark.parametrize("url", [
    "http://api.example.test/api/quant/research-agent/ingest",
    "https://api.example.test/api/scan/now",
    "https://user:pass@api.example.test/api/quant/research-agent/ingest",
    "https://api.example.test/api/quant/research-agent/ingest?token=bad",
])
def test_card_sink_rejects_noncanonical_urls(url):
    with pytest.raises(ValueError):
        publish_workspace_cards(url, "secret", run_id=1, cards=[])


def test_card_sink_rejects_api_that_does_not_confirm_disabled_execution():
    def opener(request, timeout):
        return FakeResponse({"ok": True, "stored": 1, "execution_enabled": True})
    with pytest.raises(CardSinkError):
        publish_workspace_cards(
            "https://api.example.test/api/quant/research-agent/ingest",
            "secret", run_id=1, cards=[], opener=opener,
        )
