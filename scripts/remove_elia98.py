#!/usr/bin/env python3
"""Remove only the optional ELIA 98 UI/API integration and module files."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
TARGETS = [
    "app/quant_lab/elia98/__init__.py",
    "app/quant_lab/elia98/router.py",
    "app/quant_lab/mobile/elia98.html",
    "app/quant_lab/mobile/static/elia98.css",
    "app/quant_lab/mobile/static/elia98.js",
    "tests/test_elia98_isolation.py",
]
BLOCKS = {
    "app/quant_lab/api.py": (
        "    # BEGIN OPTIONAL ELIA98 MODULE\\n"
        "    from .elia98.router import router as elia98_router\\n"
        "    app.include_router(elia98_router)\\n"
        "    # END OPTIONAL ELIA98 MODULE\\n"
    ),
    "app/quant_lab/mobile/index.html": (
        " <!-- BEGIN OPTIONAL ELIA98 NAV -->\\n"
        " <button type=\\\"button\\\" data-tab=\\\"elia98\\\" role=\\\"tab\\\" aria-selected=\\\"false\\\">ELIA 98</button>\\n"
        " <!-- END OPTIONAL ELIA98 NAV -->\\n"
        " <!-- BEGIN OPTIONAL ELIA98 PANEL -->\\n"
        "<section id=\\\"panel-elia98\\\" role=\\\"tabpanel\\\" data-panel=\\\"elia98\\\" hidden>\\n"
        " <div class=\\\"panel elia98-launch-panel\\\"><h2>ELIA 98</h2><p class=\\\"muted\\\">محیط مستقل پژوهش و تحلیل؛ جدا از سیگنال‌های ELIA QUANT.</p><iframe title=\\\"ELIA 98\\\" src=\\\"/elia98\\\" loading=\\\"lazy\\\" referrerpolicy=\\\"same-origin\\\"></iframe></div>\\n"
        "</section>\\n"
        " <!-- END OPTIONAL ELIA98 PANEL -->\\n"
    ),
}


def main() -> int:
    if "--confirm" not in sys.argv:
        print("برای حذف ماژول ELIA 98 اجرا کن: make remove-elia98")
        return 2
    for relative, block in BLOCKS.items():
        path = ROOT / relative
        source = path.read_text(encoding="utf-8")
        if block not in source:
            print(f"ERROR: integration marker not found in {relative}; no files deleted.")
            return 3
    for relative, block in BLOCKS.items():
        path = ROOT / relative
        path.write_text(path.read_text(encoding="utf-8").replace(block, ""), encoding="utf-8")
    for relative in TARGETS:
        path = ROOT / relative
        if path.is_file():
            path.unlink()
    for directory in (ROOT / "app/quant_lab/elia98",):
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()
    print("ELIA 98 UI/API module removed. ELIA QUANT engines, signal history and settings were not touched.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
