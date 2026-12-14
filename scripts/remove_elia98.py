#!/usr/bin/env python3
"""Remove the optional ELIA 98 module while preserving the ELIA QUANT core."""
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
BLOCKS = {
    "app/quant_lab/api.py": [
        "# BEGIN OPTIONAL ELIA98 MODULE\n"
        "from .elia98.router import router as elia98_router\n"
        "app.include_router(elia98_router)\n"
        "# END OPTIONAL ELIA98 MODULE\n"
    ],
    "app/quant_lab/mobile/index.html": [
        " <!-- BEGIN OPTIONAL ELIA98 NAV -->\n"
        " <button type=\"button\" data-tab=\"elia98\" role=\"tab\" aria-selected=\"false\">ایلیا ۹۸</button>\n"
        " <!-- END OPTIONAL ELIA98 NAV -->\n",
        "   <!-- BEGIN OPTIONAL ELIA98 HOME TILE -->\n"
        "   <button type=\"button\" class=\"home-page-tile\" data-home-tab=\"elia98\"><span class=\"home-tile-icon\">🔬</span><span><b>ایلیا ۹۸</b><small>پژوهش مستقل و دفتر ممیزی علمی</small></span><i>←</i></button>\n"
        " <!-- END OPTIONAL ELIA98 HOME TILE -->\n",
        " <!-- BEGIN OPTIONAL ELIA98 PANEL -->\n"
        "<section id=\"panel-elia98\" role=\"tabpanel\" data-panel=\"elia98\" hidden>\n"
        " <div class=\"panel elia98-launch-panel\"><h2>ELIA 98</h2><p class=\"muted\">محیط مستقل پژوهش و تحلیل؛ جدا از سیگنال‌های ELIA QUANT.</p><iframe title=\"ELIA 98\" src=\"/elia98\" loading=\"lazy\" referrerpolicy=\"same-origin\" style=\"width:100%;height:1100px;border:0;border-radius:12px;background:#081321\"></iframe></div>\n"
        "</section>\n"
        " <!-- END OPTIONAL ELIA98 PANEL -->\n",
    ],
    "Makefile": [
        "# BEGIN OPTIONAL ELIA98 MAKE TARGET\n"
        ".PHONY: remove-elia98\n\n"
        "# Explicitly remove the optional ELIA 98 module without touching ELIA QUANT data.\n"
        "remove-elia98:\n"
        "\tpython scripts/remove_elia98.py --confirm\n"
        "# END OPTIONAL ELIA98 MAKE TARGET"
    ],
}

def main() -> int:
    if "--confirm" not in sys.argv:
        print("حذف انجام نشد. برای حذف ماژول اجرا کن: make remove-elia98")
        return 2

    # Validate every integration boundary before changing any file.
    for relative, required_blocks in BLOCKS.items():
        path = ROOT / relative
        if not path.is_file():
            print(f"ERROR: required integration file missing: {relative}")
            return 3
        source = path.read_text(encoding="utf-8")
        if any(block not in source for block in required_blocks):
            print(f"ERROR: optional-module marker missing in {relative}; no files deleted.")
            return 3

    for relative, required_blocks in BLOCKS.items():
        path = ROOT / relative
        source = path.read_text(encoding="utf-8")
        for block in required_blocks:
            source = source.replace(block, "")
        if relative == "app/quant_lab/mobile/index.html":
            source = source.replace("<span>۱۶ بخش تخصصی</span>", "<span>۱۵ بخش تخصصی</span>")
        path.write_text(source, encoding="utf-8")

    # Remove the complete optional package and its UI assets/tests only.
    optional_paths = [
        ROOT / "app/quant_lab/elia98",
        ROOT / "app/quant_lab/mobile/elia98.html",
        ROOT / "app/quant_lab/mobile/static/elia98.css",
        ROOT / "app/quant_lab/mobile/static/elia98.js",
        ROOT / ".github/workflows/elia98-module-ci.yml",
    ]
    for path in optional_paths:
        if path.is_dir():
            shutil.rmtree(path)
        elif path.is_file():
            path.unlink()

    tests_dir = ROOT / "tests"
    if tests_dir.is_dir():
        for path in tests_dir.glob("test_elia98_*.py"):
            path.unlink()

    print("ELIA 98 removed. ELIA QUANT engines, market cache, signals, history, settings and production routes were not modified.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
