import json
from pathlib import Path

from android_release_preflight_steps3011_3510 import (
    inspect_android_sdk, inspect_capacitor_setup, android_release_readiness,
    safety_invariants,
)


def _touch(path: Path, data=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def make_sdk(root: Path):
    _touch(root / "platform-tools/adb")
    _touch(root / "cmdline-tools/latest/bin/sdkmanager")
    _touch(root / "platforms/android-35/android.jar")
    for tool in ("aapt", "zipalign", "apksigner"):
        _touch(root / "build-tools/35.0.0" / tool)


def make_capacitor(root: Path):
    (root / "capacitor.config.json").write_text(json.dumps({
        "appId": "com.example.fxanalyst", "appName": "FX", "webDir": "app/static"
    }))
    (root / "package.json").write_text(json.dumps({"dependencies": {
        "@capacitor/core": "^7.0.0", "@capacitor/android": "^7.0.0"
    }, "devDependencies": {"@capacitor/cli": "^7.0.0"}}))
    _touch(root / "app/static/index.html", b"<html></html>")
    _touch(root / "android/gradlew")


def test_sdk_missing_root_is_incomplete(tmp_path):
    assert inspect_android_sdk(tmp_path / "missing")["status"] == "INCOMPLETE"


def test_sdk_requires_all_concrete_components(tmp_path):
    make_sdk(tmp_path)
    assert inspect_android_sdk(tmp_path)["status"] == "READY_FOR_BUILD_CHECK"
    (tmp_path / "build-tools/35.0.0/apksigner").unlink()
    assert inspect_android_sdk(tmp_path)["status"] == "INCOMPLETE"


def test_sdk_env_root_is_supported(tmp_path):
    make_sdk(tmp_path)
    result = inspect_android_sdk(env={"ANDROID_SDK_ROOT": str(tmp_path), "PATH": ""})
    assert result["status"] == "READY_FOR_BUILD_CHECK"


def test_capacitor_missing_config_waits(tmp_path):
    assert inspect_capacitor_setup(tmp_path)["status"] == "WAIT"


def test_capacitor_valid_setup_passes(tmp_path):
    make_capacitor(tmp_path)
    result = inspect_capacitor_setup(tmp_path)
    assert result["status"] == "PASS"


def test_capacitor_invalid_app_id_waits(tmp_path):
    make_capacitor(tmp_path)
    p = tmp_path / "capacitor.config.json"
    obj = json.loads(p.read_text()); obj["appId"] = "not-valid"
    p.write_text(json.dumps(obj))
    assert inspect_capacitor_setup(tmp_path)["status"] == "WAIT"


def test_capacitor_webdir_must_contain_index(tmp_path):
    make_capacitor(tmp_path)
    (tmp_path / "app/static/index.html").unlink()
    assert inspect_capacitor_setup(tmp_path)["status"] == "WAIT"


def test_capacitor_rejects_http_remote_url(tmp_path):
    make_capacitor(tmp_path)
    p = tmp_path / "capacitor.config.json"
    obj = json.loads(p.read_text()); obj["server"] = {"url": "http://example.test"}
    p.write_text(json.dumps(obj))
    assert inspect_capacitor_setup(tmp_path)["status"] == "WAIT"


def test_capacitor_accepts_https_remote_url_without_cleartext(tmp_path):
    make_capacitor(tmp_path)
    p = tmp_path / "capacitor.config.json"
    obj = json.loads(p.read_text()); obj["server"] = {"url": "https://staging.example.test"}
    p.write_text(json.dumps(obj))
    assert inspect_capacitor_setup(tmp_path)["status"] == "PASS"


def test_capacitor_rejects_cleartext_remote_mode(tmp_path):
    make_capacitor(tmp_path)
    p = tmp_path / "capacitor.config.json"
    obj = json.loads(p.read_text()); obj["server"] = {"url": "https://staging.example.test", "cleartext": True}
    p.write_text(json.dumps(obj))
    assert inspect_capacitor_setup(tmp_path)["status"] == "WAIT"


def test_capacitor_requires_core_cli_android_dependencies(tmp_path):
    make_capacitor(tmp_path)
    p = tmp_path / "package.json"; p.write_text('{"dependencies":{}}')
    assert inspect_capacitor_setup(tmp_path)["status"] == "WAIT"


def test_capacitor_requires_native_gradle_wrapper(tmp_path):
    make_capacitor(tmp_path)
    (tmp_path / "android/gradlew").unlink()
    assert inspect_capacitor_setup(tmp_path)["status"] == "WAIT"


def test_readiness_waits_without_sdk_or_capacitor(tmp_path):
    result = android_release_readiness(tmp_path, {"status": "INCOMPLETE"}, {"status": "WAIT"})
    assert result["status"] == "WAIT"
    assert "sdk_components" in result["missing_evidence"]
    assert "capacitor_native_setup" in result["missing_evidence"]


def test_readiness_does_not_infer_apk_from_evidence_ids(tmp_path):
    result = android_release_readiness(tmp_path, {"status": "READY_FOR_BUILD_CHECK"},
        {"status": "PASS"}, build_evidence_id="build-1", device_install_evidence_id="device-1")
    assert result["status"] == "WAIT" and not result["apk_candidate_present"]


def test_readiness_requires_build_and_device_evidence(tmp_path):
    (tmp_path / "android/app/build/outputs/apk/debug").mkdir(parents=True)
    _touch(tmp_path / "android/app/build/outputs/apk/debug/app-debug.apk", b"apk")
    sdk = {"status": "READY_FOR_BUILD_CHECK"}; cap = {"status": "PASS"}
    result = android_release_readiness(tmp_path, sdk, cap)
    assert result["status"] == "WAIT"
    assert "build_evidence" in result["missing_evidence"]
    assert "device_install_evidence" in result["missing_evidence"]


def test_readiness_requires_artifact_file_not_directory(tmp_path):
    (tmp_path / "android/app/build/outputs/apk/debug/app-debug.apk").mkdir(parents=True)
    result = android_release_readiness(tmp_path, {"status": "READY_FOR_BUILD_CHECK"}, {"status": "PASS"})
    assert not result["apk_candidate_present"]


def test_push_is_separate_from_apk_readiness(tmp_path):
    result = android_release_readiness(tmp_path, {}, {}, push_evidence_id=None)
    assert result["push_status"] == "NOT_TESTED"


def test_push_evidence_does_not_make_apk_ready(tmp_path):
    result = android_release_readiness(tmp_path, {}, {}, push_evidence_id="push-test-1")
    assert result["status"] == "WAIT"
    assert result["push_status"] == "EVIDENCED"


def test_safety_invariants_are_locked():
    assert safety_invariants() == {"execution_enabled": False, "deployment_allowed": False,
        "orders_sent": 0, "order_submission_capability": False}


def test_example_capacitor_config_is_not_active_config():
    root = Path(__file__).resolve().parent
    assert (root / "capacitor.config.json.example").is_file()
    assert not (root / "capacitor.config.json").exists()


def test_capacitor_rejects_webdir_path_traversal(tmp_path):
    make_capacitor(tmp_path)
    p = tmp_path / "capacitor.config.json"
    obj = json.loads(p.read_text()); obj["webDir"] = "../outside"
    p.write_text(json.dumps(obj))
    assert inspect_capacitor_setup(tmp_path)["status"] == "WAIT"
