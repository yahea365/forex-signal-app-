#!/usr/bin/env python3
"""Audit every HTML/CSS asset reference in a generated Capacitor web bundle."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

CSS_URL = re.compile(r"""url\(\s*(['"]?)(.*?)\1\s*\)""", re.I)
CSS_IMPORT = re.compile(r"""@import\s+(?:url\(\s*)?(['"])(.*?)\1\s*\)?""", re.I)
SECRET_PATTERNS = (
    re.compile(r'''(?i)(?:api[_-]?key|client[_-]?secret|access[_-]?token|password)\s*[=:]\s*["\']([^"\']{8,})["\']'''),
    re.compile(r'(?i)bearer\s+[a-z0-9._~+/-]{16,}'),
    re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
)


class _AssetParser(HTMLParser):
    """Collect URL-bearing HTML attributes, including lazy-loaded iframe URLs."""
    URL_ATTRIBUTES = {"src", "href", "data-src", "poster", "action"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.references: list[str] = []
        self._inside_style = False

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() == "style":
            self._inside_style = True
        for key, value in attrs:
            if value is None:
                continue
            key = key.lower()
            if key in self.URL_ATTRIBUTES:
                self.references.append(value.strip())
            elif key == "srcset":
                for candidate in value.split(","):
                    item = candidate.strip().split()
                    if item:
                        self.references.append(item[0])
            elif key == "style":
                self.references.extend(_css_references(value))

    def handle_data(self, data: str) -> None:
        if self._inside_style:
            self.references.extend(_css_references(data))

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "style":
            self._inside_style = False


def _strip_css_comments(source: str) -> str:
    """Remove CSS comments while preserving comment-like text inside strings."""
    output: list[str] = []
    index = 0
    quote: str | None = None
    while index < len(source):
        char = source[index]
        if quote:
            output.append(char)
            if char == "\\" and index + 1 < len(source):
                index += 1
                output.append(source[index])
            elif char == quote:
                quote = None
            index += 1
            continue
        if char in ("\\\"", "'"):
            quote = char
            output.append(char)
            index += 1
            continue
        if source.startswith("/*", index):
            end = source.find("*/", index + 2)
            index = len(source) if end < 0 else end + 2
            output.append(" ")
            continue
        output.append(char)
        index += 1
    return "".join(output)


def _css_references(source: str) -> list[str]:
    source = _strip_css_comments(source)
    refs = [match.group(2).strip() for match in CSS_URL.finditer(source)]
    refs.extend(match.group(2).strip() for match in CSS_IMPORT.finditer(source))
    return [ref for ref in refs if ref]


def _local_path(ref: str) -> bool:
    parsed = urlsplit(ref)
    return not (
        not ref or ref.startswith("#") or parsed.scheme or ref.startswith("//")
        or parsed.scheme.lower() in {"data", "blob", "mailto", "tel", "javascript"}
    )


def _resolve_reference(web_dir: Path, owner: Path, ref: str, errors: list[str]) -> None:
    parsed = urlsplit(ref)
    if parsed.scheme.lower() == "http":
        errors.append(f"منبع HTTP ناامن در {owner.relative_to(web_dir)}: {ref}")
        return
    if not _local_path(ref):
        return
    raw_path = unquote(parsed.path)
    if not raw_path:
        return
    candidate = (web_dir / raw_path.lstrip("/")) if raw_path.startswith("/") else (owner.parent / raw_path)
    candidate = candidate.resolve()
    try:
        candidate.relative_to(web_dir)
    except ValueError:
        errors.append(f"ارجاع خارج از webDir در {owner.relative_to(web_dir)}: {ref}")
        return
    if candidate.is_dir():
        candidate = candidate / "index.html"
    if not candidate.is_file():
        errors.append(f"فایل محلی ارجاع‌شده موجود نیست در {owner.relative_to(web_dir)}: {ref}")


def _audit_html(web_dir: Path, path: Path, errors: list[str]) -> None:
    parser = _AssetParser()
    try:
        source = path.read_text(encoding="utf-8")
        parser.feed(source)
        parser.close()
    except (OSError, UnicodeError) as exc:
        errors.append(f"خواندن HTML ناموفق بود: {path.relative_to(web_dir)} ({exc})")
        return
    for ref in parser.references:
        _resolve_reference(web_dir, path, ref, errors)


def _audit_css(web_dir: Path, path: Path, errors: list[str]) -> None:
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        errors.append(f"خواندن CSS ناموفق بود: {path.relative_to(web_dir)} ({exc})")
        return
    for ref in _css_references(source):
        _resolve_reference(web_dir, path, ref, errors)


def audit_bundle(web_dir: Path, manifest_path: Path | None = None) -> dict:
    errors: list[str] = []
    web_dir = web_dir.resolve()
    if not web_dir.is_dir():
        return {"ok": False, "errors": ["webDir وجود ندارد."], "files": 0}
    index = web_dir / "index.html"
    runtime = web_dir / "static" / "runtime-config.js"
    if not index.is_file():
        errors.append("index.html موجود نیست.")
    if not runtime.is_file():
        errors.append("static/runtime-config.js موجود نیست.")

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
        files.append({"path": rel, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        if path.suffix.lower() in {".js", ".json", ".html", ".txt", ".xml", ".properties"}:
            content = data.decode("utf-8", errors="replace")
            for pattern in SECRET_PATTERNS:
                if pattern.search(content):
                    errors.append(f"الگوی credential/secret در {rel} شناسایی شد.")
                    break
        if path.suffix.lower() == ".html":
            _audit_html(web_dir, path, errors)
        elif path.suffix.lower() == ".css":
            _audit_css(web_dir, path, errors)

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
