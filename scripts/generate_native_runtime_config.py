#!/usr/bin/env python3
"""Generate a public, credential-free Capacitor runtime config for a build workspace."""
from __future__ import annotations
import argparse
import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit


def validate_native_config(env: dict[str, str]) -> tuple[dict[str, str] | None, list[str]]:
    errors: list[str] = []
    raw_url = env.get("FX_NATIVE_API_BASE_URL", "").strip()
    app_id = env.get("FX_ANDROID_APP_ID", "").strip()
    app_name = env.get("FX_ANDROID_APP_NAME", "تحلیلگر هوشمند فارکس").strip()
    offline_shell = env.get("FX_NATIVE_OFFLINE_SHELL", "").strip().lower() in {"1", "true", "yes"}
    origins = {x.strip() for x in env.get("FX_ALLOWED_ORIGINS", "").split(",") if x.strip()}
    api_origin = ""
    if offline_shell:
        if raw_url:
            errors.append("در حالت Offline Shell نباید FX_NATIVE_API_BASE_URL تنظیم شود.")
    else:
        try:
            parsed = urlsplit(raw_url)
            _ = parsed.port
            if (parsed.scheme.lower() != "https" or not parsed.hostname or parsed.username is not None
                    or parsed.password is not None or parsed.path not in ("", "/")
                    or parsed.query or parsed.fragment):
                raise ValueError
            host = parsed.hostname
            if ":" in host:
                host = f"[{host}]"
            else:
                host = host.encode("idna").decode("ascii").lower()
            api_origin = f"https://{host}"
            if parsed.port:
                api_origin += f":{parsed.port}"
        except (ValueError, UnicodeError):
            errors.append("FX_NATIVE_API_BASE_URL باید فقط یک مبدأ HTTPS معتبر باشد؛ یا برای بسته نمایشی بدون Backend، FX_NATIVE_OFFLINE_SHELL=true تنظیم شود.")
    if "capacitor://localhost" not in origins:
        errors.append("FX_ALLOWED_ORIGINS باید دقیقاً capacitor://localhost را برای WebView بومی مجاز کند.")
    for origin in origins:
        if origin == "capacitor://localhost":
            continue
        try:
            item = urlsplit(origin)
            _ = item.port
            valid = (item.scheme.lower() == "https" and bool(item.hostname)
                     and item.username is None and item.password is None
                     and item.path in ("", "/") and not item.query and not item.fragment)
        except ValueError:
            valid = False
        if not valid:
            errors.append("تمام originهای FX_ALLOWED_ORIGINS باید capacitor://localhost یا مبدأ HTTPS معتبر باشند.")
            break
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", app_id) or app_id.startswith("com.example."):
        errors.append("FX_ANDROID_APP_ID باید شناسه واقعی برنامه باشد و با com.example شروع نشود.")
    if not app_name or len(app_name) > 60 or any(ord(ch) < 32 for ch in app_name):
        errors.append("FX_ANDROID_APP_NAME خالی، بیش از ۶۰ نویسه یا دارای نویسه کنترلی است.")
    if errors:
        return None, errors
    if offline_shell:
        return {"apiBaseUrl": "", "offlineMode": True, "backendStatus": "not_configured"}, []
    return {"apiBaseUrl": api_origin}, []


def generate(output: Path, env: dict[str, str], source_dir: Path | None = None) -> dict[str, object]:
    config, errors = validate_native_config(env)
    if errors or config is None:
        return {"written": False, "errors": errors, "path": str(output), "secret_values_written": False}
    output.parent.mkdir(parents=True, exist_ok=True)
    # Capacitor bundles webDir as a self-contained directory. The old generator
    # wrote runtime-config.js beside capacitor.config.json, outside webDir, so
    # the native WebView could silently load an empty runtime configuration.
    # Mirror the FastAPI URL layout: www/index.html and www/static/* .
    source = source_dir or (Path(__file__).resolve().parents[1] / "app" / "static")
    if not source.is_dir() or not (source / "index.html").is_file():
        return {"written": False, "errors": ["پوشه منبع وب معتبر نیست یا index.html وجود ندارد."],
                "path": str(output), "secret_values_written": False}
    web_dir = output.parent / "www"
    managed_marker = output.parent / ".fx-native-web-bundle-managed"
    if web_dir.exists() and not managed_marker.is_file():
        return {"written": False, "errors": ["پوشه www از قبل وجود دارد و مالکیت تولیدکننده مشخص نیست؛ برای جلوگیری از حذف فایل‌ها متوقف شد."],
                "path": str(output), "secret_values_written": False}
    if web_dir.exists():
        shutil.rmtree(web_dir)
    web_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source / "index.html", web_dir / "index.html")
    for name in ("manifest.webmanifest", "sw.js"):
        candidate = source / name
        if candidate.is_file():
            shutil.copy2(candidate, web_dir / name)
    static_dir = web_dir / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    for candidate in source.iterdir():
        if candidate.is_file() and candidate.name != "index.html" and candidate.name not in ("manifest.webmanifest", "sw.js"):
            shutil.copy2(candidate, static_dir / candidate.name)
    payload = "/* Generated for native build. Public API origin only; no credentials. */\n"
    payload += "(function(root){'use strict';root.FX_RUNTIME_CONFIG=Object.freeze(" + json.dumps(config, ensure_ascii=False) + ");})(typeof window!=='undefined'?window:globalThis);\n"
    runtime_output = static_dir / "runtime-config.js"
    temp = runtime_output.with_suffix(runtime_output.suffix + ".tmp")
    temp.write_text(payload, encoding="utf-8")
    temp.replace(runtime_output)
    # Keep the requested output as a convenient copy for diagnostics, but the
    # authoritative file consumed by the packaged WebView is www/static/*.
    output_temp = output.with_suffix(output.suffix + ".tmp")
    output_temp.write_text(payload, encoding="utf-8")
    output_temp.replace(output)
    app_id = env["FX_ANDROID_APP_ID"].strip()
    app_name = env.get("FX_ANDROID_APP_NAME", "تحلیلگر هوشمند فارکس").strip()
    capacitor = {"appId": app_id, "appName": app_name, "webDir": "www", "bundledWebRuntime": False}
    capacitor_output = output.with_name("capacitor.config.json")
    cap_temp = capacitor_output.with_suffix(".json.tmp")
    cap_temp.write_text(json.dumps(capacitor, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    cap_temp.replace(capacitor_output)
    managed_marker.write_text("Generated by scripts/generate_native_runtime_config.py\n", encoding="utf-8")
    return {"written": True, "errors": [], "path": str(output), "web_dir": str(web_dir),
            "web_runtime_config_path": str(runtime_output), "capacitor_config_path": str(capacitor_output),
            "secret_values_written": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("build/native/runtime-config.js"))
    args = parser.parse_args()
    result = generate(args.output, dict(os.environ))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["written"] else 2)
