from pathlib import Path
import subprocess
import sys


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "remove_elia98.py"


def _make_fixture(root: Path, *, valid_markers: bool = True) -> Path:
    (root / "scripts").mkdir(parents=True)
    target_script = root / "scripts" / "remove_elia98.py"
    target_script.write_text(SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")

    api = root / "app/quant_lab/api.py"
    api.parent.mkdir(parents=True)
    api.write_text(
        ("# BEGIN OPTIONAL ELIA98 MODULE\nfrom .elia98.router import router as elia98_router\n"
         "app.include_router(elia98_router)\n# END OPTIONAL ELIA98 MODULE\n" if valid_markers else
         "# marker intentionally missing\n") + "CORE_SENTINEL = True\n",
        encoding="utf-8",
    )
    mobile = root / "app/quant_lab/mobile/index.html"
    mobile.parent.mkdir(parents=True, exist_ok=True)
    mobile.write_text(
        " <!-- BEGIN OPTIONAL ELIA98 NAV -->\n <button type=\"button\" data-tab=\"elia98\" role=\"tab\" aria-selected=\"false\">ایلیا ۹۸</button>\n <!-- END OPTIONAL ELIA98 NAV -->\n"
        " <!-- BEGIN OPTIONAL ELIA98 HOME TILE -->\n   <button type=\"button\" class=\"home-page-tile\" data-home-tab=\"elia98\"><span class=\"home-tile-icon\">🔬</span><span><b>ایلیا ۹۸</b><small>پژوهش مستقل و دفتر ممیزی علمی</small></span><i>←</i></button>\n <!-- END OPTIONAL ELIA98 HOME TILE -->\n"
        " <!-- BEGIN OPTIONAL ELIA98 PANEL -->\n<section id=\"panel-elia98\" role=\"tabpanel\" data-panel=\"elia98\" hidden>\n <div class=\"panel elia98-launch-panel\"><h2>ELIA 98</h2><p class=\"muted\">محیط مستقل پژوهش و تحلیل؛ جدا از سیگنال‌های ELIA QUANT.</p><iframe title=\"ELIA 98\" src=\"/elia98\" loading=\"lazy\" referrerpolicy=\"same-origin\" style=\"width:100%;height:1100px;border:0;border-radius:12px;background:#081321\"></iframe></div>\n</section>\n <!-- END OPTIONAL ELIA98 PANEL -->\n"
        if valid_markers else "<main>core only</main>",
        encoding="utf-8",
    )
    makefile = root / "Makefile"
    makefile.write_text(
        "# BEGIN OPTIONAL ELIA98 MAKE TARGET\n.PHONY: remove-elia98\n\n"
        "# Explicitly remove the optional ELIA 98 module without touching ELIA QUANT data.\n"
        "remove-elia98:\n\tpython scripts/remove_elia98.py --confirm\n"
        "# END OPTIONAL ELIA98 MAKE TARGET",
        encoding="utf-8",
    )
    for relative in (
        "app/quant_lab/elia98/module.py",
        "app/quant_lab/mobile/elia98.html",
        "app/quant_lab/mobile/static/elia98.css",
        "app/quant_lab/mobile/static/elia98.js",
        ".github/workflows/elia98-module-ci.yml",
        "tests/test_elia98_fixture.py",
    ):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("OPTIONAL_SENTINEL = True\n", encoding="utf-8")
    (root / "app/quant_lab/core.py").write_text("CORE_SENTINEL = True\n", encoding="utf-8")
    (root / "tests/test_core.py").write_text("def test_core(): pass\n", encoding="utf-8")
    return target_script


def test_removal_requires_explicit_confirmation_and_changes_nothing(tmp_path):
    script = _make_fixture(tmp_path)
    result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
    assert result.returncode == 2
    assert (tmp_path / "app/quant_lab/elia98/module.py").exists()
    assert "CORE_SENTINEL" in (tmp_path / "app/quant_lab/api.py").read_text()


def test_removal_fails_closed_when_any_integration_marker_is_missing(tmp_path):
    script = _make_fixture(tmp_path, valid_markers=False)
    result = subprocess.run([sys.executable, str(script), "--confirm"], capture_output=True, text=True)
    assert result.returncode == 3
    assert (tmp_path / "app/quant_lab/elia98/module.py").exists()
    assert (tmp_path / "app/quant_lab/mobile/elia98.html").exists()


def test_removal_deletes_only_optional_module_and_preserves_core(tmp_path):
    script = _make_fixture(tmp_path)
    result = subprocess.run([sys.executable, str(script), "--confirm"], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (tmp_path / "app/quant_lab/elia98").exists()
    assert not (tmp_path / "app/quant_lab/mobile/elia98.html").exists()
    assert not (tmp_path / "app/quant_lab/mobile/static/elia98.css").exists()
    assert not (tmp_path / "app/quant_lab/mobile/static/elia98.js").exists()
    assert not (tmp_path / ".github/workflows/elia98-module-ci.yml").exists()
    assert not (tmp_path / "tests/test_elia98_fixture.py").exists()
    assert (tmp_path / "app/quant_lab/core.py").exists()
    assert (tmp_path / "tests/test_core.py").exists()
    assert "CORE_SENTINEL" in (tmp_path / "app/quant_lab/api.py").read_text()
    assert "elia98" not in (tmp_path / "app/quant_lab/api.py").read_text().lower()
