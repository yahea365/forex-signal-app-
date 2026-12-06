from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "scripts"))

from android_build_preflight import android_build_preflight  # noqa: E402
from generate_native_runtime_config import generate, validate_native_config  # noqa: E402


def test_build_preflight_is_fail_closed_in_current_environment():
    report = android_build_preflight(env={}, which=lambda _: None, root=ROOT)
    assert report["status"] == "BLOCKED"
    assert report["build_allowed"] is False
    assert report["apk_created"] is False
    assert "android_sdk_configured" in report["blockers"]
    assert "gradle_or_wrapper_available" in report["blockers"]


def test_native_config_requires_https_and_capacitor_allowlist():
    env = {
        "FX_NATIVE_API_BASE_URL": "https://api.example.test",
        "FX_ANDROID_APP_ID": "org.exampleproduct.fxanalyst",
        "FX_ALLOWED_ORIGINS": "https://app.example.test",
    }
    config, errors = validate_native_config(env)
    assert config is None
    assert any("capacitor://localhost" in item for item in errors)


def test_native_config_rejects_credentials_paths_and_non_https():
    base = {
        "FX_ANDROID_APP_ID": "org.exampleproduct.fxanalyst",
        "FX_ALLOWED_ORIGINS": "capacitor://localhost",
    }
    for url in (
        "http://api.example.test",
        "https://user:pass@api.example.test",
        "https://api.example.test/path",
        "https://api.example.test?token=x",
        "https://api.example.test#frag",
        "not-a-url",
    ):
        config, errors = validate_native_config({**base, "FX_NATIVE_API_BASE_URL": url})
        assert config is None and errors


def test_native_config_normalizes_hostname_and_port():
    config, errors = validate_native_config({
        "FX_NATIVE_API_BASE_URL": "https://API.EXAMPLE.TEST:8443/",
        "FX_ANDROID_APP_ID": "org.exampleproduct.fxanalyst",
        "FX_ALLOWED_ORIGINS": "capacitor://localhost",
    })
    assert errors == []
    assert config == {"apiBaseUrl": "https://api.example.test:8443"}


def test_native_config_generator_writes_only_public_config(tmp_path):
    env = {
        "FX_NATIVE_API_BASE_URL": "https://api.example.test",
        "FX_ANDROID_APP_ID": "org.exampleproduct.fxanalyst",
        "FX_ANDROID_APP_NAME": "FX Analyst",
        "FX_ALLOWED_ORIGINS": "capacitor://localhost",
        "TIINGO_API_KEY": "DO_NOT_WRITE_THIS_SECRET",
    }
    output = tmp_path / "native" / "runtime-config.js"
    result = generate(output, env)
    assert result["written"] is True
    runtime = output.read_text(encoding="utf-8")
    capacitor = (output.parent / "capacitor.config.json").read_text(encoding="utf-8")
    assert "https://api.example.test" in runtime
    assert "DO_NOT_WRITE_THIS_SECRET" not in runtime + capacitor
    assert '"appId": "org.exampleproduct.fxanalyst"' in capacitor
    assert '"webDir": "www"' in capacitor
    web_root = output.parent / "www"
    assert (web_root / "index.html").is_file()
    assert (web_root / "static" / "api-base.js").is_file()
    packaged_runtime = (web_root / "static" / "runtime-config.js").read_text(encoding="utf-8")
    assert "https://api.example.test" in packaged_runtime
    assert "DO_NOT_WRITE_THIS_SECRET" not in packaged_runtime


def test_generator_does_not_create_files_when_config_is_invalid(tmp_path):
    output = tmp_path / "runtime-config.js"
    result = generate(output, {})
    assert result["written"] is False
    assert not output.exists()
    assert not (tmp_path / "capacitor.config.json").exists()


def test_generated_runtime_config_works_with_native_api_resolver(tmp_path):
    import shutil
    import subprocess
    import pytest

    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is not installed")
    output = tmp_path / "runtime-config.js"
    result = generate(output, {
        "FX_NATIVE_API_BASE_URL": "https://api.example.test",
        "FX_ANDROID_APP_ID": "org.exampleproduct.fxanalyst",
        "FX_ALLOWED_ORIGINS": "capacitor://localhost",
    })
    assert result["written"] is True
    script = f"""
      global.window = {{}};
      require({str(output)!r});
      const api = require({str(ROOT / 'app/static/api-base.js')!r});
      const url = api.resolveApiUrl('/api/readiness', {{
        config: window.FX_RUNTIME_CONFIG,
        location: {{protocol:'capacitor:', origin:'capacitor://localhost'}}
      }});
      if (url !== 'https://api.example.test/api/readiness') process.exit(9);
    """
    subprocess.run([node, "-e", script], check=True, capture_output=True, text=True)


def test_native_config_rejects_non_exact_capacitor_origin_and_bad_extra_origin():
    base = {
        "FX_NATIVE_API_BASE_URL": "https://api.example.test",
        "FX_ANDROID_APP_ID": "org.exampleproduct.fxanalyst",
    }
    for allowlist in ("capacitor://localhost/", "capacitor://localhost,https://evil.example/path", "capacitor://localhost,http://insecure.example"):
        config, errors = validate_native_config({**base, "FX_ALLOWED_ORIGINS": allowlist})
        assert config is None and errors


def test_native_generator_rejects_missing_web_source_without_partial_output(tmp_path):
    output = tmp_path / "native" / "runtime-config.js"
    env = {
        "FX_NATIVE_API_BASE_URL": "https://api.example.test",
        "FX_ANDROID_APP_ID": "org.exampleproduct.fxanalyst",
        "FX_ALLOWED_ORIGINS": "capacitor://localhost",
    }
    result = generate(output, env, source_dir=tmp_path / "missing")
    assert result["written"] is False
    assert not output.exists()
    assert not (output.parent / "capacitor.config.json").exists()


def test_packaged_web_runtime_is_at_the_url_referenced_by_index(tmp_path):
    env = {
        "FX_NATIVE_API_BASE_URL": "https://api.example.test",
        "FX_ANDROID_APP_ID": "org.exampleproduct.fxanalyst",
        "FX_ALLOWED_ORIGINS": "capacitor://localhost",
    }
    output = tmp_path / "native" / "runtime-config.js"
    result = generate(output, env)
    assert result["written"] is True
    html = (output.parent / "www" / "index.html").read_text(encoding="utf-8")
    assert '/static/runtime-config.js' in html
    assert (output.parent / "www" / "static" / "runtime-config.js").is_file()


def test_preflight_requires_real_build_tools_and_installed_capacitor(tmp_path):
    sdk = tmp_path / "sdk"
    (sdk / "platform-tools").mkdir(parents=True)
    (sdk / "platforms" / "android-35").mkdir(parents=True)
    (sdk / "platforms" / "android-35" / "android.jar").write_bytes(b"stub")
    (sdk / "build-tools" / "35.0.0").mkdir(parents=True)
    for name in ("aapt2", "zipalign", "apksigner"):
        (sdk / "build-tools" / "35.0.0" / name).write_bytes(b"stub")
    (sdk / "platform-tools" / "adb").write_bytes(b"stub")
    report = android_build_preflight(env={"ANDROID_SDK_ROOT": str(sdk)}, which=lambda _: None, root=tmp_path)
    assert report["checks"]["android_platform_installed"] is True
    assert report["checks"]["android_platform_tools_adb"] is True
    assert report["checks"]["android_build_tools_installed"] is True
    assert "capacitor_core_installed" in report["blockers"]
    assert "capacitor_android_project_exists" in report["blockers"]


def test_preflight_can_detect_a_complete_local_debug_toolchain_but_never_authorizes_release(tmp_path):
    import json
    import os

    sdk = tmp_path / "sdk"
    for directory in (sdk / "platform-tools", sdk / "platforms" / "android-35", sdk / "build-tools" / "35.0.0"):
        directory.mkdir(parents=True, exist_ok=True)
    for name in ("adb",):
        (sdk / "platform-tools" / name).write_bytes(b"stub")
    (sdk / "platforms" / "android-35" / "android.jar").write_bytes(b"stub")
    for name in ("aapt2", "zipalign", "apksigner"):
        (sdk / "build-tools" / "35.0.0" / name).write_bytes(b"stub")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    java = bin_dir / "java"
    java.write_text("#!/bin/sh\necho 'openjdk version \"21.0.1\"' >&2\n", encoding="utf-8")
    node = bin_dir / "node"
    node.write_text("#!/bin/sh\necho v22.0.0\n", encoding="utf-8")
    npm = bin_dir / "npm"
    npm.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    gradle = bin_dir / "gradle"
    gradle.write_text("#!/bin/sh\necho Gradle\n", encoding="utf-8")
    for executable in (java, node, npm, gradle):
        executable.chmod(0o755)

    package = {"dependencies": {"@capacitor/core": "7.0.0", "@capacitor/android": "7.0.0"},
               "devDependencies": {"@capacitor/cli": "7.0.0"}}
    (tmp_path / "package.json").write_text(json.dumps(package), encoding="utf-8")
    for name in ("core", "android", "cli"):
        package_dir = tmp_path / "node_modules" / "@capacitor" / name
        package_dir.mkdir(parents=True)
        (package_dir / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "capacitor.config.json").write_text(json.dumps({"appId": "org.exampleproduct.fxanalyst"}), encoding="utf-8")
    (tmp_path / "android").mkdir()
    (tmp_path / "android" / "settings.gradle").write_text("rootProject.name='fx'", encoding="utf-8")
    web = tmp_path / "build" / "native" / "www" / "static"
    web.mkdir(parents=True)
    (web.parent / "index.html").write_text("ok", encoding="utf-8")
    (web / "runtime-config.js").write_text("ok", encoding="utf-8")

    tools = {"java": str(java), "node": str(node), "npm": str(npm), "gradle": str(gradle)}
    report = android_build_preflight(env={"ANDROID_SDK_ROOT": str(sdk)}, which=lambda name: tools.get(name), root=tmp_path)
    assert report["status"] == "READY_FOR_BUILD"
    assert report["blockers"] == []
    assert report["build_allowed"] is False
    assert report["apk_created"] is False


def test_native_generator_does_not_overwrite_unmanaged_www_directory(tmp_path):
    env = {
        "FX_NATIVE_API_BASE_URL": "https://api.example.test",
        "FX_ANDROID_APP_ID": "org.exampleproduct.fxanalyst",
        "FX_ALLOWED_ORIGINS": "capacitor://localhost",
    }
    output = tmp_path / "native" / "runtime-config.js"
    web = output.parent / "www"
    web.mkdir(parents=True)
    protected = web / "owner-file.txt"
    protected.write_text("preserve", encoding="utf-8")
    result = generate(output, env)
    assert result["written"] is False
    assert protected.read_text(encoding="utf-8") == "preserve"
    assert not output.exists()
