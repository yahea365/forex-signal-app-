#!/usr/bin/env python3
"""Audit a generated Capacitor web bundle and write a SHA-256 asset manifest."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

LOCAL_REF = re.compile(r'''(?:src|href)\s*=\s*["']([^"']+)["']''', re.I)
SECRET_PATTERNS = (
    # Only flag hard-coded quoted values; dynamic form fields such as new_password: newPassword are not secrets embedded in the bundle.
    re.compile(r'''(?i)(?:api[_-]?key|client[_-]?secret|access[_-]?token|password)\s*[=:]\s*["\']([^"\']{8,})["\']'''),
    re.compile(r'(?i)bearer\s+[a-z0-9._~+/-]{16,}'),
    re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
)


def audit_bundle(web_dir: Path, manifest_path: Path | None = None) -> dict:
    errors: list[str] = []
    web_dir = web_dir.resolve()
    if not web_dir.is_dir():
        return {"ok": False, "errors": ["webDir وجود ندارد."], "files": 0}
    index = web_dir / "index.html"
    runtime = web_dir / "static" / "runtime-config.js"
    if not index.is_file(): errors.append("index.html موجود نیست.")
    if not runtime.is_file(): errors.append("static/runtime-config.js موجود نیست.")
    files: list[dict[str, object]] = []
    for path in sorted(web_dir.rglob("*")):
        if path.is_symlink():
            errors.append(f"symlink در bundle مجاز نیست: {path.relative_to(web_dir)}")
            continue
        if not path.is_file():
            continue
        rel = path.relative_to(web_dir).as_posix()
        if PurePosixPath(rel).is_absolute() or ".." in PurePosixPath(rel).parts:
            errors.append(f"مسیر غیرمجاز: {rel}")
            continue
        data = path.read_bytes()
        if len(data) > 20 * 1024 * 1024:
            errors.append(f"فایل بیش از ۲۰ مگابایت است: {rel}")
        digest = hashlib.sha256(data).hexdigest()
        files.append({"path": rel, "size": len(data), "sha256": digest})
        if path.suffix.lower() in {".js", ".json", ".html", ".txt", ".xml", ".properties"}:
            text = data.decode("utf-8", errors="replace")
            for pattern in SECRET_PATTERNS:
                if pattern.search(text):
                    errors.append(f"الگوی credential/secret در {rel} شناسایی شد.")
                    break
    if index.is_file():
        html = index.read_text(encoding="utf-8", errors="replace")
        for ref in LOCAL_REF.findall(html):
            parsed = urlsplit(ref)
            if parsed.scheme or ref.startswith("//") or ref.startswith("#"):
                if parsed.scheme.lower() == "http":
                    errors.append(f"منبع HTTP ناامن در index.html: {ref}")
                continue
            clean = parsed.path.lstrip("/")
            if not clean:
                continue
            candidate = (web_dir / clean).resolve()
            try:
                candidate.relative_to(web_dir)
            except ValueError:
                errors.append(f"ارجاع خارج از webDir: {ref}")
                continue
            # Capacitor directory routes resolve through their index.html entrypoint.
            if candidate.is_dir():
                candidate = candidate / "index.html"
            if not candidate.is_file():
                errors.append(f"فایل محلی ارجاع‌شده موجود نیست: {ref}")
    if runtime.is_file():
        config_text = runtime.read_text(encoding="utf-8", errors="replace")
        match = re.search(r'"apiBaseUrl"\s*:\s*"([^"]*)"', config_text)
        offline = re.search(r'"offlineMode"\s*:\s*true', config_text) is not None
        if offline:
            if not match or match.group(1) or '"backendStatus":"not_configured"' not in config_text.replace(" ", ""):
                errors.append("Offline runtime config باید بدون API origin و با backendStatus=not_configured باشد.")
        elif not match or urlsplit(match.group(1)).scheme != "https":
            errors.append("apiBaseUrl در runtime config باید HTTPS معتبر باشد.")
        elif urlsplit(match.group(1)).path not in ("", "/") or urlsplit(match.group(1)).query or urlsplit(match.group(1)).fragment:
            errors.append("apiBaseUrl باید bare origin باشد.")
    result = {"ok": not errors, "errors": errors, "files": len(files), "assets": files}
    if manifest_path is not None and not errors:
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"schema": 1, "algorithm": "sha256", "assets": files}
        tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(manifest_path)
        result["manifest"] = str(manifest_path)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-dir", type=Path, default=Path("build/native/www"))
    parser.add_argument("--manifest", type=Path, default=Path("build/native/native-bundle.sha256.json"))
    args = parser.parse_args()
    report = audit_bundle(args.web_dir, args.manifest)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["ok"] else 2)
