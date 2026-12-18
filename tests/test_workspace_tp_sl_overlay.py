import importlib


def _candidate(direction="BUY", symbol="EURUSD"):
    entry = 1.10000 if symbol != "USDJPY" else 150.000
    return {
        "candidate_id": "workspace-test-1",
        "direction": direction,
        "entry": entry,
        "stop_loss": entry - (0.0005 if direction == "BUY" else -0.0005) if symbol != "USDJPY" else entry - (0.05 if direction == "BUY" else -0.05),
        "take_profits": ([entry + 0.0004, entry + 0.0008, entry + 0.0012] if direction == "BUY" else
                         [entry - 0.0004, entry - 0.0008, entry - 0.0012]) if symbol != "USDJPY" else
                        ([entry + 0.04, entry + 0.08, entry + 0.12] if direction == "BUY" else
                         [entry - 0.04, entry - 0.08, entry - 0.12]),
    }


def _payload(candidate, symbol="EURUSD"):
    return {"run_id": 1, "cards": [{
        "symbol": symbol, "card_type": "SCALP",
        "facts": {"atr14": 0.0002 if symbol != "USDJPY" else 0.02,
                  "candidate": candidate}
    }]}


def test_workspace_overlay_widens_buy_only_and_keeps_identity_entry():
    from app.workspace_tp_sl_overlay import apply_workspace_tp_sl_overlay
    payload = _payload(_candidate("BUY"))
    result = apply_workspace_tp_sl_overlay(payload)
    before = payload["cards"][0]["facts"]["candidate"]
    after = result["cards"][0]["facts"]["candidate"]
    assert after["candidate_id"] == before["candidate_id"]
    assert after["entry"] == before["entry"]
    assert after["direction"] == "BUY"
    assert after["stop_loss"] <= before["stop_loss"]
    assert all(a >= b for a, b in zip(after["take_profits"], before["take_profits"]))
    assert after["tp_sl_adjustment"]["scope"] == "WORKSPACE_AGENT_ONLY"


def test_workspace_overlay_widens_sell_only():
    from app.workspace_tp_sl_overlay import apply_workspace_tp_sl_overlay
    payload = _payload(_candidate("SELL"))
    before = payload["cards"][0]["facts"]["candidate"]
    after = apply_workspace_tp_sl_overlay(payload)["cards"][0]["facts"]["candidate"]
    assert after["stop_loss"] >= before["stop_loss"]
    assert all(a <= b for a, b in zip(after["take_profits"], before["take_profits"]))


def test_workspace_overlay_preserves_already_wider_levels():
    from app.workspace_tp_sl_overlay import apply_workspace_tp_sl_overlay
    candidate = _candidate("BUY")
    candidate["stop_loss"] = 1.098
    candidate["take_profits"] = [1.105, 1.110, 1.115]
    after = apply_workspace_tp_sl_overlay(_payload(candidate))["cards"][0]["facts"]["candidate"]
    assert after["stop_loss"] == 1.098
    assert after["take_profits"] == candidate["take_profits"]


def test_workspace_overlay_uses_confirmed_support_pivot_when_available():
    from app.workspace_tp_sl_overlay import apply_workspace_tp_sl_overlay
    payload = _payload(_candidate("BUY"))
    payload["cards"][0]["facts"]["recent_support_zone_low"] = 1.0990
    after = apply_workspace_tp_sl_overlay(payload)["cards"][0]["facts"]["candidate"]
    assert after["stop_loss"] < 1.0990


def test_workspace_overlay_preserves_levels_without_atr():
    from app.workspace_tp_sl_overlay import apply_workspace_tp_sl_overlay
    payload = _payload(_candidate("BUY"))
    payload["cards"][0]["facts"].pop("atr14")
    after = apply_workspace_tp_sl_overlay(payload)["cards"][0]["facts"]["candidate"]
    assert "tp_sl_adjustment" not in after
    assert after["stop_loss"] == payload["cards"][0]["facts"]["candidate"]["stop_loss"]


def test_workspace_overlay_handles_usdjpy_three_decimal_pips():
    from app.workspace_tp_sl_overlay import apply_workspace_tp_sl_overlay
    candidate = _candidate("BUY", "USDJPY")
    after = apply_workspace_tp_sl_overlay(_payload(candidate, "USDJPY"))["cards"][0]["facts"]["candidate"]
    assert after["stop_loss"] < candidate["stop_loss"]
    assert all(round(x, 3) == x for x in after["take_profits"])


def test_workspace_overlay_does_not_change_payload_or_non_workspace_fields():
    from app.workspace_tp_sl_overlay import apply_workspace_tp_sl_overlay
    payload = _payload(_candidate("BUY"))
    result = apply_workspace_tp_sl_overlay(payload)
    assert payload["cards"][0]["facts"]["candidate"]["stop_loss"] == 1.0995
    assert result["execution_enabled"] is False if "execution_enabled" in result else True
    assert result["cards"][0]["facts"]["candidate"]["candidate_id"] == "workspace-test-1"
