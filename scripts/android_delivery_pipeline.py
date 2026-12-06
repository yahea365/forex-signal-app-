#!/usr/bin/env python3
"""End-to-end fail-closed Debug APK build, audit and optional ADB installation."""
from __future__ import annotations
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from run_android_debug_build import build  # noqa: E402
from audit_android_apk import audit_apk  # noqa: E402
from install_android_debug_apk import device_acceptance  # noqa: E402


def deliver(root: Path = ROOT, env: dict[str, str] | None = None,
            install: bool = False, execute_build: bool = True) -> dict:
    source_env = dict(os.environ if env is None else env)
    app_id = source_env.get("FX_ANDROID_APP_ID", "").strip()
    report: dict = {"status": "BLOCKED", "build": None, "apk_audit": None,
                    "device_acceptance": None, "installation_requested": install}
    built = build(root=root, env=source_env, execute=execute_build)
    report["build"] = built
    if built.get("status") != "DEBUG_APK_BUILT_UNVERIFIED" or not built.get("apk"):
        report["blockers"] = built.get("blockers", ["ساخت APK انجام نشد."])
        return report
    sdk_raw = source_env.get("ANDROID_SDK_ROOT") or source_env.get("ANDROID_HOME") or ""
    sdk = Path(sdk_raw).expanduser() if sdk_raw else None
    audited = audit_apk(Path(built["apk"]), app_id, sdk=sdk)
    report["apk_audit"] = audited
    if not audited.get("ok"):
        report["blockers"] = audited.get("errors", ["ممیزی APK ناموفق بود."])
        return report
    if not install:
        report["status"] = "APK_AUDITED_INSTALL_NOT_REQUESTED"
        report["blockers"] = ["برای نصب واقعی، دستگاه باید با ADB متصل و گزینه --install صریحاً انتخاب شود."]
        return report
    adb = (sdk / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")) if sdk else None
    if not adb or not adb.is_file():
        report["blockers"] = ["ADB در Android SDK پیدا نشد."]
        return report
    accepted = device_acceptance(Path(built["apk"]), app_id, adb, install=True)
    report["device_acceptance"] = accepted
    report["status"] = accepted.get("status")
    if report["status"] != "DEVICE_INSTALL_AND_LAUNCH_VERIFIED":
        report["blockers"] = [accepted.get("error", "نصب یا اجرای برنامه تأیید نشد.")]
    else:
        report["blockers"] = []
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="نصب واقعی روی دقیقاً یک دستگاه ADB؛ پیش‌فرض فقط ساخت و ممیزی")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()
    result = deliver(install=args.install, execute_build=not args.preflight_only)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["status"] in {"APK_AUDITED_INSTALL_NOT_REQUESTED", "DEVICE_INSTALL_AND_LAUNCH_VERIFIED"} else 2)
