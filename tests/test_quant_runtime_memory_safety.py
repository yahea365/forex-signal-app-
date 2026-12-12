import asyncio
import builtins
import importlib

import pytest


def test_optional_torch_is_not_imported_at_api_module_import(monkeypatch):
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name == "torch" or name.startswith("torch."):
            raise ImportError("torch intentionally unavailable in this test")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    module = importlib.import_module("app.quant_lab.predictive_models")
    module = importlib.reload(module)
    # The module and baseline feature toolkit remain importable without PyTorch.
    assert callable(module.build_cycle_features)
    with pytest.raises(RuntimeError, match="PyTorch"):
        module.CNNBiLSTM()


def test_manual_and_background_analysis_are_serialized(monkeypatch):
    from app.quant_lab import api

    active = 0
    peak = 0

    async def fake_analysis(snapshot, force=False):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1

    async def run():
        monkeypatch.setattr(api, "_run_automatic_analysis_unlocked", fake_analysis)
        await asyncio.gather(
            api._run_automatic_analysis({"id": 1}),
            api._run_automatic_analysis({"id": 2}, force=True),
        )

    asyncio.run(run())
    assert peak == 1
