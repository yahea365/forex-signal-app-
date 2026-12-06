#!/usr/bin/env python3
"""Print a credential-free Android build readiness report; exit nonzero if blocked."""
from __future__ import annotations
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from android_build_preflight import android_build_preflight  # noqa: E402

if __name__ == "__main__":
    report = android_build_preflight(root=ROOT)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["status"] == "READY_FOR_BUILD" else 2)
