#!/usr/bin/env python3
"""Install and launch a verified debug APK on exactly one explicitly connected ADB device."""
from __future__ import annotations
import argparse
import json
import subprocess
from pathlib import Path


def device_acceptance(apk: Path, app_id: str, adb: Path, install: bool = False) -> dict:
    result = {"status": "NOT_RUN", "device_install_verified": False, "launch_verified": False, "steps": []}
    if not apk.is_file():
        result.update(status="BLOCKED", error="APK پیدا نشد.")
        return result
    def call(args: list[str], timeout: int = 30):
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        result["steps"].append({"command": args, "returncode": proc.returncode,
                                "stdout": proc.stdout[-2000:], "stderr": proc.stderr[-2000:]})
        return proc
    devices = call([str(adb), "devices"])
    if devices.returncode != 0:
        result.update(status="BLOCKED", error="ADB devices ناموفق بود.")
        return result
    connected = [line.split("\t")[0] for line in devices.stdout.splitlines()
                 if "\tdevice" in line and not line.startswith("List of")]
    if len(connected) != 1:
        result.update(status="BLOCKED", error=f"دقیقاً یک دستگاه مجاز لازم است؛ تعداد دستگاه آماده: {len(connected)}")
        return result
    serial = connected[0]
    result["device_serial"] = serial
    if not install:
        result.update(status="DEVICE_READY_INSTALL_NOT_REQUESTED")
        return result
    installed = call([str(adb), "-s", serial, "install", "-r", str(apk)], timeout=180)
    if installed.returncode != 0:
        result.update(status="BLOCKED", error="نصب APK روی دستگاه ناموفق بود.")
        return result
    result["device_install_verified"] = True
    launch = call([str(adb), "-s", serial, "shell", "monkey", "-p", app_id, "1"], timeout=60)
    if launch.returncode != 0 or "No activities found" in launch.stdout + launch.stderr:
        result.update(status="INSTALLED_LAUNCH_FAILED", error="نصب انجام شد اما اجرای برنامه تأیید نشد.")
        return result
    result.update(status="DEVICE_INSTALL_AND_LAUNCH_VERIFIED", launch_verified=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    parser.add_argument("--app-id", required=True)
    parser.add_argument("--adb", type=Path, required=True)
    parser.add_argument("--install", action="store_true", help="بدون این گزینه فقط وجود یک دستگاه را بررسی می‌کند")
    args = parser.parse_args()
    report = device_acceptance(args.apk, args.app_id, args.adb, args.install)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["status"] in {"DEVICE_READY_INSTALL_NOT_REQUESTED", "DEVICE_INSTALL_AND_LAUNCH_VERIFIED"} else 2)
