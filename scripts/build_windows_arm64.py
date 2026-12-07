#!/usr/bin/env python3
"""Compile SQLite amalgamation into win-arm64 e_sqlite3.dll via MSVC ARM64 with /MT static CRT."""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from sqlite_upstream import (
    download_amalgamation,
    download_and_verify,
    find_product,
    get_latest_version,
    load_common_flags,
)

UPSTREAM_PARITY_SYMBOLS = (
    "sqlite3session_create",
    "sqlite3_preupdate_hook",
    "sqlite3rbu_open",
)


def get_env_ci(env: dict[str, str], name: str) -> str | None:
    target = name.upper()
    for k, v in env.items():
        if k.upper() == target:
            return v
    return None


def find_cl_in_env(env: dict[str, str]) -> str | None:
    path_val = get_env_ci(env, "PATH")
    return shutil.which("cl.exe", path=path_val)


def is_arm64_cl_available(env: dict[str, str]) -> str | None:
    """Return full path to cl.exe in env if it targets ARM64, otherwise None."""
    cl_path = find_cl_in_env(env)
    if not cl_path:
        return None
    try:
        proc = subprocess.run(
            [cl_path],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    banner = (proc.stdout or "") + "\n" + (proc.stderr or "")
    return cl_path if "arm64" in banner.lower() else None


def find_vs_installation() -> Path:
    """Locate Visual Studio installation path via vswhere.exe."""
    prog_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    vswhere = Path(prog_files_x86) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if not vswhere.is_file():
        raise RuntimeError(f"vswhere.exe not found at {vswhere}")

    queries = [
        [
            str(vswhere),
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.ARM64",
            "-property",
            "installationPath",
        ],
        [
            str(vswhere),
            "-latest",
            "-products",
            "*",
            "-property",
            "installationPath",
        ],
    ]
    for query in queries:
        proc = subprocess.run(query, capture_output=True, text=True, check=False)
        for line in proc.stdout.splitlines():
            candidate = line.strip()
            if candidate:
                return Path(candidate)

    raise RuntimeError("No Visual Studio installation with MSVC tools found via vswhere.exe")


def resolve_msvc_arm64_env() -> tuple[dict[str, str], str]:
    """Return (env, cl_exe_path) configured for MSVC ARM64 compilation."""
    current_env = os.environ.copy()
    existing_cl = is_arm64_cl_available(current_env)
    if existing_cl:
        return current_env, existing_cl

    vs_root = find_vs_installation()
    vcvarsall = vs_root / "VC" / "Auxiliary" / "Build" / "vcvarsall.bat"
    if not vcvarsall.is_file():
        raise RuntimeError(f"vcvarsall.bat not found at {vcvarsall}")

    vcvars_arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "amd64_arm64"
    print(f"[env] Initializing MSVC via {vcvarsall} ({vcvars_arch})", flush=True)

    with tempfile.TemporaryDirectory(prefix="vcvars_") as tmp:
        probe_bat = Path(tmp) / "probe.bat"
        probe_bat.write_text(
            f'@echo off\r\ncall "{vcvarsall}" {vcvars_arch} >nul\r\nif errorlevel 1 exit /b %errorlevel%\r\nset\r\n',
            encoding="utf-8",
        )
        proc = subprocess.run(
            ["cmd.exe", "/d", "/c", str(probe_bat)],
            capture_output=True,
            text=True,
            check=True,
        )

    env: dict[str, str] = {}
    for line in proc.stdout.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key:
            env[key] = value

    cl_path = is_arm64_cl_available(env)
    if not cl_path:
        raise RuntimeError("MSVC cl.exe initialized from vcvarsall.bat does not report ARM64 support")

    return env, cl_path


def convert_flags_to_msvc(common_flags: list[str]) -> list[str]:
    """Translate GCC/Clang flags from build/common-flags.txt into MSVC cl.exe options."""
    msvc_flags: list[str] = []
    for flag in common_flags:
        if flag == "-O2":
            msvc_flags.append("/O2")
        elif flag.startswith("-D") and len(flag) > 2:
            msvc_flags.append("/D" + flag[2:])
        else:
            raise ValueError(f"Unsupported flag in build/common-flags.txt for MSVC: {flag}")
    return msvc_flags


def validate_pe_header(dll_path: Path) -> None:
    data = dll_path.read_bytes()
    if len(data) < 64 or data[:2] != b"MZ":
        raise RuntimeError(f"{dll_path} is not a valid Windows PE DLL")


def check_upstream_arm64_parity(version: str, work_dir: Path) -> None:
    """Monitor whether sqlite.org's official win-arm64 zip has gained SESSION/PREUPDATE_HOOK/RBU parity."""
    try:
        entry = find_product("sqlite-dll-win-arm64", version, ".zip")
        archive = download_and_verify(entry, work_dir / "downloads")
        with zipfile.ZipFile(archive, "r") as zf:
            def_member = next((m for m in zf.namelist() if m.lower().endswith("sqlite3.def")), None)
            if not def_member:
                raise RuntimeError(f"sqlite3.def not found in {archive}")
            def_text = zf.read(def_member).decode("utf-8", errors="replace")
        exports = {line.strip() for line in def_text.splitlines() if line.strip() and not line.strip().startswith(";")}
        missing = [sym for sym in UPSTREAM_PARITY_SYMBOLS if sym not in exports]
        if missing:
            print(
                f"[info] Upstream sqlite.org win-arm64 prebuilt DLL still omits {missing} — "
                "building win-arm64 from official amalgamation with MSVC /MT.",
                flush=True,
            )
        else:
            print(
                "::notice::Upstream sqlite.org win-arm64 prebuilt DLL now exports "
                "SESSION/PREUPDATE_HOOK/RBU! Consider switching win-arm64 back to the official prebuilt binary.",
                flush=True,
            )
    except Exception as exc:
        print(f"[warn] Could not probe upstream sqlite-dll-win-arm64 parity: {exc}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compile win-arm64 e_sqlite3.dll from official SQLite amalgamation via MSVC /MT."
    )
    parser.add_argument("--version", default="", help="SQLite version (default: latest from sqlite.org)")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for runtimes/")
    parser.add_argument("--work-dir", type=Path, default=Path("work"), help="Working directory")
    parser.add_argument(
        "--skip-upstream-check",
        action="store_true",
        help="Skip probing sqlite.org's prebuilt win-arm64 sqlite3.def for parity monitoring",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    version = args.version or get_latest_version()
    print(f"[info] Building win-arm64 e_sqlite3.dll for SQLite {version} via MSVC /MT", flush=True)

    if not args.skip_upstream_check:
        check_upstream_arm64_parity(version, args.work_dir)

    sqlite3_c = download_amalgamation(version, args.work_dir)
    common_flags = load_common_flags(repo_root)
    msvc_flags = convert_flags_to_msvc(common_flags)
    msvc_env, cl_exe = resolve_msvc_arm64_env()

    build_dir = (args.work_dir / "build-win-arm64").resolve()
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)

    built_dll = build_dir / "e_sqlite3.dll"
    cmd = [
        cl_exe,
        "/nologo",
        "/LD",
        "/MT",
        *msvc_flags,
        "/DSQLITE_API=__declspec(dllexport)",
        str(sqlite3_c.resolve()),
        f"/Fo{build_dir / 'sqlite3.obj'}",
        f"/Fe{built_dll}",
        "/link",
        "/MACHINE:ARM64",
        "/OPT:REF",
        "/OPT:ICF",
        f"/IMPLIB:{build_dir / 'e_sqlite3.lib'}",
    ]
    print(f"[build] win-arm64 -> {built_dll}", flush=True)
    subprocess.run(cmd, check=True, env=msvc_env, cwd=build_dir)
    validate_pe_header(built_dll)

    dest_dir = args.output / "runtimes" / "win-arm64" / "native"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_dll = dest_dir / "e_sqlite3.dll"
    shutil.copy2(built_dll, dest_dll)
    print(f"[ok] win-arm64 -> {dest_dll} ({dest_dll.stat().st_size:,} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
