#!/usr/bin/env python3
"""Remove the optional YK65 research module while preserving the ELIA QUANT core."""
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
MARKERS = {
    "app/quant_lab/api.py": [
        ("# BEGIN OPTIONAL ELIA98 MODULE", "# END OPTIONAL ELIA98 MODULE"),
    ],
    "app/quant_lab/mobile/index.html": [
        ("<!-- BEGIN OPTIONAL ELIA98 NAV -->", "<!-- END OPTIONAL ELIA98 NAV -->"),
        ("<!-- BEGIN OPTIONAL ELIA98 HOME TILE -->", "<!-- END OPTIONAL ELIA98 HOME TILE -->"),
        ("<!-- BEGIN OPTIONAL ELIA98 PANEL -->", "<!-- END OPTIONAL ELIA98 PANEL -->"),
    ],
    "Makefile": [
        ("# BEGIN OPTIONAL ELIA98 MAKE TARGET", "# END OPTIONAL ELIA98 MAKE TARGET"),
    ],
}

def main() -> int:
    if "--confirm" not in sys.argv:
        print("حذف انجام نشد. برای حذف ماژول اجرا کن: make remove-elia98")
        return 2

    # Validate every integration boundary before changing any file.
    for relative, pairs in MARKERS.items():
        path = ROOT / relative
        if not path.is_file():
            print(f"ERROR: required integration file missing: {relative}")
            return 3
        source = path.read_text(encoding="utf-8")
        for begin, end in pairs:
            if source.count(begin) != 1 or source.count(end) != 1 or source.index(begin) > source.index(end):
                print(f"ERROR: optional-module marker missing or ambiguous in {relative}; no files deleted.")
                return 3

    for relative, pairs in MARKERS.items():
        path = ROOT / relative
        source = path.read_text(encoding="utf-8")
        for begin, end in pairs:
            start = source.index(begin)
            finish = source.index(end, start) + len(end)
            if finish < len(source) and source[finish:finish+1] == "\n":
                finish += 1
            source = source[:start] + source[finish:]
        if relative == "app/quant_lab/mobile/index.html":
            source = source.replace("<span>۱۶ بخش تخصصی</span>", "<span>۱۵ بخش تخصصی</span>")
        path.write_text(source, encoding="utf-8")

    optional_paths = [
        ROOT / "app/quant_lab/elia98",
        ROOT / "app/quant_lab/mobile/elia98.html",
        ROOT / "app/quant_lab/mobile/yk65.html",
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

    print("YK65 removed. ELIA QUANT engines, market cache, signals, history, settings and production routes were not modified.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
