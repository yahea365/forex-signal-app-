#!/usr/bin/env python3
"""Create or verify an offline SQLite backup for the FX analysis app."""
import argparse, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from operational_storage import backup_database, verify_backup

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("backup"); b.add_argument("destination", type=Path)
    v = sub.add_parser("verify"); v.add_argument("backup", type=Path)
    args = parser.parse_args()
    result = backup_database(args.destination) if args.command == "backup" else verify_backup(args.backup)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 2
if __name__ == "__main__":
    raise SystemExit(main())
