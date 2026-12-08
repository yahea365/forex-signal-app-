#!/usr/bin/env python3
"""Fix Railway volume ownership at runtime, then drop privileges before serving."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_UID = 10001
APP_GID = 10001
DATA_DIR = Path("/data")


def _chown_tree(path: Path) -> None:
    # Do not follow symlinks: only change files physically inside the mounted
    # application data directory.
    os.chown(path, APP_UID, APP_GID, follow_symlinks=False)
    if path.is_dir() and not path.is_symlink():
        with os.scandir(path) as entries:
            for entry in entries:
                child = Path(entry.path)
                if entry.is_symlink():
                    os.chown(child, APP_UID, APP_GID, follow_symlinks=False)
                elif entry.is_dir(follow_symlinks=False):
                    _chown_tree(child)
                elif entry.is_file(follow_symlinks=False):
                    os.chown(child, APP_UID, APP_GID, follow_symlinks=False)


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if os.geteuid() == 0:
        try:
            _chown_tree(DATA_DIR)
            os.setgroups([])
            os.setgid(APP_GID)
            os.setuid(APP_UID)
        except OSError as exc:
            raise SystemExit(
                f"Cannot prepare writable Railway volume at {DATA_DIR}: {exc}"
            ) from exc
    elif os.geteuid() != APP_UID:
        raise SystemExit(
            f"Refusing to run API as unexpected UID {os.geteuid()}; expected root or {APP_UID}"
        )

    if not os.access(DATA_DIR, os.W_OK | os.X_OK):
        raise SystemExit(f"Application data directory is not writable: {DATA_DIR}")

    port = os.environ.get("PORT", "8765")
    argv = [
        "uvicorn", "app.api_server:app",
        "--host", "0.0.0.0",
        "--port", port,
        "--proxy-headers",
        "--forwarded-allow-ips", "*",
    ]
    os.execvp(argv[0], argv)


if __name__ == "__main__":
    main()
