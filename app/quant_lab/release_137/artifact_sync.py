"""Download the public, versioned ELIA QUANT model release into the Railway volume."""
from __future__ import annotations
import hashlib
import json
import os
import shutil
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

DEFAULT_REPO = "yahea365/forex-signal-app-"
DEFAULT_PREFIX = "elia-quant-models-"

def _request(url: str, *, timeout: int = 30):
    request = urllib.request.Request(url, headers={
        "User-Agent": "ELIA-QUANT-artifact-sync/1.3.7",
        "Accept": "application/vnd.github+json",
    })
    return urllib.request.urlopen(request, timeout=timeout)

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def validate_bundle(directory: str | Path) -> dict[str, Any]:
    root = Path(directory).resolve()
    report_path = root / "training_report.json"
    manifest_path = root / "artifact_manifest.json"
    if not report_path.is_file() or not manifest_path.is_file():
        return {"ok": False, "reason": "REPORT_OR_MANIFEST_MISSING"}
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = manifest.get("files")
        version = report.get("model_version")
        if not isinstance(files, dict) or not version or manifest.get("model_version") != version:
            return {"ok": False, "reason": "MANIFEST_SCHEMA_OR_VERSION_INVALID"}
        if not files:
            return {"ok": False, "reason": "NO_MODEL_FILES_IN_MANIFEST"}
        checked = 0
        for filename, expected in files.items():
            name = Path(str(filename))
            if name.name != str(filename) or str(filename) in {"", ".", ".."}:
                return {"ok": False, "reason": "UNSAFE_ARTIFACT_PATH"}
            if not isinstance(expected, str) or len(expected) != 64:
                return {"ok": False, "reason": "INVALID_ARTIFACT_HASH"}
            artifact = (root / str(filename)).resolve()
            if root not in artifact.parents or not artifact.is_file():
                return {"ok": False, "reason": "ARTIFACT_FILE_MISSING"}
            if _sha256(artifact) != expected.lower():
                return {"ok": False, "reason": "ARTIFACT_CHECKSUM_MISMATCH"}
            checked += 1
        return {"ok": True, "model_version": version, "checked_files": checked}
    except Exception as exc:
        return {"ok": False, "reason": "BUNDLE_VALIDATION_FAILED", "detail": type(exc).__name__}

def _extract_safe(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.infolist():
            if member.is_dir():
                continue
            name = Path(member.filename)
            if name.name != member.filename or member.filename in {"", ".", ".."}:
                raise ValueError("unsafe archive member")
            mode = (member.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise ValueError("symbolic links are not allowed")
            target = destination / member.filename
            with bundle.open(member) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)

def sync_latest_release(model_dir: str | None = None) -> dict[str, Any]:
    """Fetch only tagged ELIA QUANT model releases and atomically replace stale weights."""
    repo = os.environ.get("ELIA_QUANT_MODEL_RELEASE_REPO", DEFAULT_REPO).strip()
    prefix = os.environ.get("ELIA_QUANT_MODEL_RELEASE_PREFIX", DEFAULT_PREFIX).strip()
    root = Path(model_dir or os.environ.get("ELIA_QUANT_MODEL_DIR", "/data/models")).resolve()
    try:
        with _request(f"https://api.github.com/repos/{repo}/releases?per_page=20") as response:
            releases = json.loads(response.read().decode("utf-8"))
        release = next((item for item in releases if isinstance(item, dict)
                        and str(item.get("tag_name", "")).startswith(prefix)
                        and not item.get("draft") and not item.get("prerelease")), None)
        if not release:
            return {"state": "NO_MODEL_RELEASE", "reason": "NO_PUBLISHED_MODEL_RELEASE", "execution_enabled": False}
        tag = str(release.get("tag_name"))
        info_path = root / "release_info.json"
        if info_path.is_file():
            try:
                current = json.loads(info_path.read_text(encoding="utf-8"))
                if current.get("tag") == tag and validate_bundle(root).get("ok"):
                    return {"state": "UP_TO_DATE", "tag": tag, "execution_enabled": False}
            except (OSError, ValueError, TypeError):
                pass
        assets = release.get("assets") or []
        asset = next((item for item in assets if item.get("name") == "elia-quant-models.zip"), None)
        if not asset or not asset.get("browser_download_url"):
            return {"state": "MODEL_RELEASE_ASSET_MISSING", "tag": tag, "execution_enabled": False}
        root.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".elia-quant-sync-", dir=str(root.parent)) as temporary:
            work = Path(temporary)
            archive = work / "models.zip"
            stage = work / "stage"
            with _request(str(asset["browser_download_url"]), timeout=120) as response, archive.open("wb") as output:
                shutil.copyfileobj(response, output)
            _extract_safe(archive, stage)
            validation = validate_bundle(stage)
            if not validation.get("ok"):
                return {"state": "MODEL_BUNDLE_REJECTED", "tag": tag, "validation": validation, "execution_enabled": False}
            (stage / "release_info.json").write_text(json.dumps({
                "tag": tag, "model_version": validation["model_version"],
                "checked_files": validation["checked_files"], "execution_enabled": False
            }, ensure_ascii=False), encoding="utf-8")
            backup = root.with_name(root.name + ".previous")
            if backup.exists():
                shutil.rmtree(backup)
            if root.exists():
                os.replace(root, backup)
            try:
                os.replace(stage, root)
            except Exception:
                if backup.exists() and not root.exists():
                    os.replace(backup, root)
                raise
            if backup.exists():
                shutil.rmtree(backup)
        return {"state": "UPDATED", "tag": tag, **validation, "execution_enabled": False}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, zipfile.BadZipFile) as exc:
        return {"state": "SYNC_FAILED", "reason": type(exc).__name__, "execution_enabled": False}
