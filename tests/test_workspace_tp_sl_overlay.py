from app.workspace_tp_sl_overlay import apply_workspace_tp_sl_overlay


def candidate(direction="BUY", symbol="EURUSD"):
    entry = 1.1 if symbol != "USDJPY" else 150.0
    unit = 0.0001 if symbol != "USDJPY" else 0.01
    sign = 1 if direction == "BUY" else -1
    return {"candidate_id":"workspace-1","direction":direction,"entry":entry,
            "stop_loss":entry-sign*5*unit,
            "take_profits":[entry+sign*4*unit,entry+sign*8*unit,entry+sign*12*unit]}


def payload(item, symbol="EURUSD"):
    unit = 0.0001 if symbol != "USDJPY" else 0.01
    return {"run_id":1,"execution_enabled":False,"cards":[
        {"symbol":symbol,"card_type":"SCALP","facts":{"atr14":8*unit,"candidate":item}}
    ]}


def test_buy_widens_only_and_keeps_identity_entry():
    original = candidate()
    result = apply_workspace_tp_sl_overlay(payload(original))
    updated = result["cards"][0]["facts"]["candidate"]
    assert updated["candidate_id"] == original["candidate_id"]
    assert updated["direction"] == original["direction"] and updated["entry"] == original["entry"]
    assert updated["stop_loss"] <= original["stop_loss"]
    assert all(a >= b for a,b in zip(updated["take_profits"], original["take_profits"]))
    assert updated["tp_sl_adjustment"]["scope"] == "WORKSPACE_AGENT_ONLY"


def test_sell_widens_only():
    original = candidate("SELL")
    updated = apply_workspace_tp_sl_overlay(payload(original))["cards"][0]["facts"]["candidate"]
    assert updated["stop_loss"] >= original["stop_loss"]
    assert all(a <= b for a,b in zip(updated["take_profits"], original["take_profits"]))


def test_already_wider_levels_are_never_tightened():
    original = candidate()
    original["stop_loss"] = 1.098
    original["take_profits"] = [1.105,1.11,1.115]
    updated = apply_workspace_tp_sl_overlay(payload(original))["cards"][0]["facts"]["candidate"]
    assert updated["stop_loss"] == original["stop_loss"]
    assert updated["take_profits"] == original["take_profits"]


def test_confirmed_support_pivot_adds_buffer():
    original = candidate()
    data = payload(original)
    data["cards"][0]["facts"]["recent_support_zone_low"] = 1.099
    updated = apply_workspace_tp_sl_overlay(data)["cards"][0]["facts"]["candidate"]
    assert updated["stop_loss"] < 1.099


def test_missing_atr_preserves_original_levels():
    original = candidate()
    data = payload(original)
    data["cards"][0]["facts"].pop("atr14")
    updated = apply_workspace_tp_sl_overlay(data)["cards"][0]["facts"]["candidate"]
    assert updated["stop_loss"] == original["stop_loss"]
    assert updated["take_profits"] == original["take_profits"]
    assert "tp_sl_adjustment" not in updated


def test_usdjpy_uses_three_decimal_precision():
    original = candidate(symbol="USDJPY")
    updated = apply_workspace_tp_sl_overlay(payload(original,"USDJPY"))["cards"][0]["facts"]["candidate"]
    assert updated["stop_loss"] < original["stop_loss"]
    assert all(round(x,3)==x for x in updated["take_profits"])


def test_input_payload_is_not_mutated():
    original = candidate()
    data = payload(original)
    old_stop = data["cards"][0]["facts"]["candidate"]["stop_loss"]
    result = apply_workspace_tp_sl_overlay(data)
    assert data["cards"][0]["facts"]["candidate"]["stop_loss"] == old_stop
    assert result["cards"][0]["facts"]["candidate"]["stop_loss"] < old_stop


def test_unsupported_more_than_three_targets_are_preserved():
    original = candidate()
    original["take_profits"].append(1.1020)
    updated = apply_workspace_tp_sl_overlay(payload(original))["cards"][0]["facts"]["candidate"]
    assert updated["stop_loss"] == original["stop_loss"]
    assert updated["take_profits"] == original["take_profits"]
    assert "tp_sl_adjustment" not in updated
