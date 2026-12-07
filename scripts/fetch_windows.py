#!/usr/bin/env python3
"""Download and verify official sqlite.org prebuilt Windows x64/x86 DLLs into runtimes/win-*/native/e_sqlite3.dll."""

from __future__ import annotations

import argparse
import shutil
import sys
import zipfile
from pathlib import Path

from sqlite_upstream import (
    download_and_verify,
    fetch_download_products,
    find_product,
    get_latest_version,
)

WINDOWS_TARGETS = {
    "win-x86": "sqlite-dll-win-x86",
    "win-x64": "sqlite-dll-win-x64",
}


def validate_pe_header(dll_path: Path) -> None:
    data = dll_path.read_bytes()
    if len(data) < 64 or data[:2] != b"MZ":
        raise RuntimeError(f"{dll_path} is not a valid Windows PE DLL")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fetch official sqlite.org prebuilt Windows x64/x86 DLLs (win-arm64 is built via build_windows_arm64.py)."
    )
    parser.add_argument("--version", default="", help="SQLite version (default: latest from sqlite.org)")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for runtimes/")
    parser.add_argument("--work-dir", type=Path, default=Path("work"), help="Cache/working directory")
    args = parser.parse_args()

    products = fetch_download_products()
    version = args.version or get_latest_version(products)
    print(f"[info] Fetching official Windows x64/x86 prebuilt DLLs for SQLite {version}")

    for rid, prefix in WINDOWS_TARGETS.items():
        entry = find_product(prefix, version, ".zip", products=products)
        archive = download_and_verify(entry, args.work_dir / "downloads")
        dest_dir = args.output / "runtimes" / rid / "native"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_dll = dest_dir / "e_sqlite3.dll"

        with zipfile.ZipFile(archive, "r") as zf:
            dll_member = next(
                (m for m in zf.namelist() if m.lower().endswith("sqlite3.dll")),
                None,
            )
            if not dll_member:
                raise RuntimeError(f"sqlite3.dll not found inside {archive}")
            with zf.open(dll_member, "r") as src, dest_dll.open("wb") as dst:
                shutil.copyfileobj(src, dst)

        validate_pe_header(dest_dll)
        print(f"[ok] {rid} -> {dest_dll} ({dest_dll.stat().st_size:,} bytes)")

    return 0


if __name__ == "__main__":
    sys.exit(main())
