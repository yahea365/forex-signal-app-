"""Read-only artifact registry. Never unpickles arbitrary model files."""
from __future__ import annotations
import hashlib, json
from pathlib import Path
from typing import Any
from .config import ReleaseConfig

class ArtifactRegistry:
    def __init__(self, config: ReleaseConfig | None = None):
        self.config = config or ReleaseConfig()
        self.root = Path(self.config.artifact_dir).resolve()

    @staticmethod
    def _sha256(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    def inspect(self) -> dict[str, Any]:
        report_path = self.root / "training_report.json"
        manifest_path = self.root / "artifact_manifest.json"
        if not self.root.is_dir():
            return {"state":"ARTIFACTS_UNAVAILABLE","reason":"MODEL_DIRECTORY_MISSING","artifact_dir":str(self.root),"ready":False,"models":{}}
        if not report_path.is_file():
            return {"state":"ARTIFACTS_UNAVAILABLE","reason":"TRAINING_REPORT_MISSING","artifact_dir":str(self.root),"ready":False,"models":{}}
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            if not isinstance(report, dict) or not isinstance(report.get("results"), list):
                raise ValueError("invalid training report schema")
        except Exception as exc:
            return {"state":"ARTIFACTS_INVALID","reason":"TRAINING_REPORT_INVALID","detail":type(exc).__name__,"ready":False,"models":{}}
        policy_version = report.get("training_policy_version")
        if policy_version != "horizon-purged-wf-v2":
            return {"state":"ARTIFACTS_OUTDATED","reason":"TRAINING_POLICY_OUTDATED",
                    "training_policy_version":policy_version,"required_training_policy_version":"horizon-purged-wf-v2",
                    "artifact_dir":str(self.root),"ready":False,"models":{},"execution_enabled":False}
        manifest = {}
        manifest_state = "MISSING"
        if manifest_path.is_file():
            try:
                raw = json.loads(manifest_path.read_text(encoding="utf-8"))
                manifest = raw.get("files", {}) if isinstance(raw, dict) else {}
                hashes_valid = isinstance(manifest, dict) and all(
                    isinstance(digest, str) and len(digest) == 64
                    and all(char in "0123456789abcdefABCDEF" for char in digest)
                    for digest in manifest.values()
                )
                version_matches = isinstance(raw, dict) and raw.get("model_version") == report.get("model_version")
                report_digest = manifest.get("training_report.json") if isinstance(manifest, dict) else None
                report_matches = (isinstance(report_digest, str) and
                                  self._sha256(report_path) == report_digest.lower())
                manifest_state = "VALID" if hashes_valid and version_matches and report_matches else "INVALID"
                if not isinstance(manifest, dict): manifest = {}
            except Exception:
                manifest_state = "INVALID"
        entries = {(str(x.get("symbol","")).upper(),str(x.get("cycle","")).upper()):x
                   for x in report.get("results",[]) if isinstance(x,dict)}
        models: dict[str, Any] = {}
        ready_count = 0
        expected_count = len(self.config.symbols)*len(self.config.cycles)*len(self.config.models)
        for symbol in self.config.symbols:
            models[symbol] = {}
            for cycle in self.config.cycles:
                entry = entries.get((symbol,cycle))
                cycle_result = {"state":"MODEL_NOT_FOUND","models":{}}
                if entry:
                    cycle_result["state"] = str(entry.get("status") or "UNVALIDATED")
                    for model_name in self.config.models:
                        meta = entry.get(model_name) or {}
                        filename = meta.get("artifact") if isinstance(meta,dict) else None
                        item = {"state":"NOT_TRAINED_OR_NOT_VALIDATED","eligible":False,"artifact":filename}
                        if isinstance(meta, dict):
                            item["state"] = str(meta.get("state") or ("MODEL_NOT_APPROVED_FOR_INFERENCE" if meta.get("trained") else "NOT_TRAINED_OR_NOT_VALIDATED"))
                            if meta.get("warning"):
                                item["reason"] = str(meta.get("warning"))
                        if isinstance(meta,dict) and meta.get("inference_eligible") is True and filename:
                            candidate = (self.root / str(filename)).resolve()
                            if self.root not in candidate.parents:
                                item["state"] = "INVALID_ARTIFACT_PATH"
                            elif not candidate.is_file():
                                item["state"] = "ARTIFACT_FILE_MISSING"
                            elif manifest_state != "VALID" or filename not in manifest:
                                item["state"] = "CHECKSUM_UNVERIFIED"
                            else:
                                try:
                                    actual = self._sha256(candidate)
                                except OSError:
                                    item["state"] = "ARTIFACT_READ_FAILED"
                                    cycle_result["models"][model_name] = item
                                    continue
                                expected = str(manifest[filename]).lower()
                                if actual != expected:
                                    item["state"] = "CHECKSUM_MISMATCH"
                                else:
                                    item.update({"state":"VALIDATED_ARTIFACT_PRESENT","eligible":True,"sha256":actual})
                                    ready_count += 1
                        cycle_result["models"][model_name] = item
                models[symbol][cycle] = cycle_result
        ready = ready_count == expected_count and expected_count > 0
        state = "READY" if ready else "PARTIAL" if ready_count else "ARTIFACTS_UNAVAILABLE"
        return {"state":state,"ready":ready,"reason":None if ready else "MODEL_COVERAGE_INCOMPLETE" if ready_count else "NO_CHECKSUM_VERIFIED_ELIGIBLE_MODEL",
                "ready_model_count":ready_count,"expected_model_count":expected_count,
                "manifest_state":manifest_state,"artifact_dir":str(self.root),"models":models,
                "training_report_version":report.get("model_version"),"execution_enabled":False}
