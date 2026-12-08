#!/usr/bin/env python3
"""Compile SQLite amalgamation into Windows x64, x86, and ARM64 e_sqlite3.dll via MSVC /MT + VERSIONINFO."""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from build_metadata import (
    render_windows_rc,
    resolve_build_url,
    resolve_short_commit,
    tool_version,
    write_buildinfo,
)
from sqlite_upstream import (
    AmalgamationSource,
    download_amalgamation_info,
    get_latest_version,
    load_common_flags,
)

# rid -> (linker_machine, cl_banner_token, vcvars_on_amd64_host, vcvars_on_arm64_host, vs_component)
WINDOWS_TARGETS: dict[str, tuple[str, str, str, str, str]] = {
    "win-x64": ("X64", "x64", "amd64", "arm64_amd64", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"),
    "win-x86": ("X86", "x86", "amd64_x86", "arm64_x86", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"),
    "win-arm64": ("ARM64", "arm64", "amd64_arm64", "arm64", "Microsoft.VisualStudio.Component.VC.Tools.ARM64"),
}


def get_env_ci(env: dict[str, str], name: str) -> str | None:
    target = name.upper()
    for k, v in env.items():
        if k.upper() == target:
            return v
    return None


def find_exe_in_env(env: dict[str, str], exe_name: str) -> str | None:
    path_val = get_env_ci(env, "PATH")
    return shutil.which(exe_name, path=path_val)


def cl_banner(cl_path: str, env: dict[str, str]) -> str:
    try:
        proc = subprocess.run([cl_path], env=env, capture_output=True, text=True, check=False)
    except OSError:
        return ""
    return ((proc.stdout or "") + "\n" + (proc.stderr or "")).lower()


def is_cl_for_target(env: dict[str, str], banner_token: str) -> str | None:
    cl_path = find_exe_in_env(env, "cl.exe")
    if not cl_path:
        return None
    banner = cl_banner(cl_path, env)
    if banner_token == "x64":
        return cl_path if ("for x64" in banner or "for amd64" in banner) else None
    if banner_token == "x86":
        return cl_path if "for x86" in banner else None
    if banner_token == "arm64":
        return cl_path if "for arm64" in banner else None
    return None


def find_vs_installation(required_component: str) -> Path:
    prog_files_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    vswhere = Path(prog_files_x86) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    if not vswhere.is_file():
        raise RuntimeError(f"vswhere.exe not found at {vswhere}")

    queries = [
        [str(vswhere), "-latest", "-products", "*", "-requires", required_component, "-property", "installationPath"],
        [str(vswhere), "-latest", "-products", "*", "-property", "installationPath"],
    ]
    for query in queries:
        proc = subprocess.run(query, capture_output=True, text=True, check=False)
        for line in proc.stdout.splitlines():
            candidate = line.strip()
            if candidate:
                return Path(candidate)

    raise RuntimeError(f"No Visual Studio installation found via vswhere.exe (component={required_component})")


def resolve_msvc_env(rid: str) -> tuple[dict[str, str], str, str]:
    """Return (env, cl_exe, rc_exe) configured for the requested Windows RID."""
    _machine, banner_token, vcvars_amd64, vcvars_arm64, vs_component = WINDOWS_TARGETS[rid]
    current_env = os.environ.copy()
    existing_cl = is_cl_for_target(current_env, banner_token)
    existing_rc = find_exe_in_env(current_env, "rc.exe")
    if existing_cl and existing_rc:
        return current_env, existing_cl, existing_rc

    vs_root = find_vs_installation(vs_component)
    vcvarsall = vs_root / "VC" / "Auxiliary" / "Build" / "vcvarsall.bat"
    if not vcvarsall.is_file():
        raise RuntimeError(f"vcvarsall.bat not found at {vcvarsall}")

    host_is_arm64 = platform.machine().lower() in ("arm64", "aarch64")
    vcvars_arch = vcvars_arm64 if host_is_arm64 else vcvars_amd64
    print(f"[env] Initializing MSVC for {rid} via {vcvarsall} ({vcvars_arch})", flush=True)

    with tempfile.TemporaryDirectory(prefix=f"vcvars_{rid}_") as tmp:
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

    cl_path = is_cl_for_target(env, banner_token)
    if not cl_path:
        raise RuntimeError(f"MSVC cl.exe initialized from vcvarsall.bat ({vcvars_arch}) does not target {rid}")
    rc_path = find_exe_in_env(env, "rc.exe")
    if not rc_path:
        raise RuntimeError(f"Windows SDK rc.exe not found in MSVC environment for {rid}")

    return env, cl_path, rc_path


def convert_flags_to_msvc(common_flags: list[str]) -> list[str]:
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


def build_one(
    rid: str,
    sqlite_version: str,
    package_version: str,
    commit: str,
    source: AmalgamationSource,
    build_url: str,
    msvc_flags: list[str],
    work_dir: Path,
    output_root: Path,
) -> dict[str, str]:
    """Build one RID and return the toolchain identity used (for reproducibility build-info)."""
    machine = WINDOWS_TARGETS[rid][0]
    msvc_env, cl_exe, rc_exe = resolve_msvc_env(rid)

    build_dir = (work_dir / f"build-{rid}").resolve()
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)

    rc_file = build_dir / "e_sqlite3.rc"
    res_file = build_dir / "e_sqlite3.res"
    rc_file.write_text(
        render_windows_rc(
            sqlite_version=sqlite_version,
            package_version=package_version,
            commit=commit,
            rid=rid,
            source_url=source.url,
            build_url=build_url,
            source_sha3_256=source.sha3_256,
        ),
        encoding="utf-8",
    )

    rc_cmd = [rc_exe, "/nologo", "/fo", str(res_file), str(rc_file)]
    print(f"[rc]    {rid} -> {res_file.name}", flush=True)
    subprocess.run(rc_cmd, check=True, env=msvc_env, cwd=build_dir)

    extra_link_flags: list[str] = ["/GUARD:CF"]
    if rid in ("win-x64", "win-arm64"):
        extra_link_flags.append("/HIGHENTROPYVA")
    if rid in ("win-x64", "win-x86"):
        extra_link_flags.append("/CETCOMPAT")

    built_dll = build_dir / "e_sqlite3.dll"
    cl_cmd = [
        cl_exe,
        "/nologo",
        "/LD",
        "/MT",
        "/GL",
        "/Gy",
        "/guard:cf",  # Control Flow Guard instrumentation for indirect function-pointer calls
        "/Brepro",  # deterministic object output (no timestamps)
        *msvc_flags,
        "/DSQLITE_API=__declspec(dllexport)",
        str(source.sqlite3_c.resolve()),
        f"/Fo{build_dir / 'sqlite3.obj'}",
        f"/Fe{built_dll}",
        "/link",
        "/Brepro",  # deterministic PE: content hash replaces TimeDateStamp in headers and debug directory
        "/LTCG",
        f"/MACHINE:{machine}",
        "/OPT:REF",
        "/OPT:ICF",
        "/DYNAMICBASE",
        "/NXCOMPAT",
        *extra_link_flags,
        str(res_file),
        f"/IMPLIB:{build_dir / 'e_sqlite3.lib'}",
    ]
    print(f"[build] {rid} -> {built_dll}", flush=True)
    subprocess.run(cl_cmd, check=True, env=msvc_env, cwd=build_dir)
    validate_pe_header(built_dll)

    dest_dir = output_root / "runtimes" / rid / "native"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_dll = dest_dir / "e_sqlite3.dll"
    shutil.copy2(built_dll, dest_dll)
    print(f"[ok]    {rid} -> {dest_dll} ({dest_dll.stat().st_size:,} bytes)", flush=True)
    return {
        "cl": tool_version([cl_exe], msvc_env),
        "VCToolsVersion": get_env_ci(msvc_env, "VCToolsVersion") or "",
        "WindowsSDKVersion": (get_env_ci(msvc_env, "WindowsSDKVersion") or "").strip("\\"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compile Windows x64/x86/ARM64 e_sqlite3.dll from official SQLite amalgamation via MSVC /MT + VERSIONINFO."
    )
    parser.add_argument("--version", default="", help="SQLite version (default: latest from sqlite.org)")
    parser.add_argument("--package-version", default="", help="NuGet package version (defaults to --version)")
    parser.add_argument("--commit", default="", help="Git commit SHA for embedded provenance comment")
    parser.add_argument("--build-url", default="", help="CI run URL recorded in buildinfo metadata")
    parser.add_argument("--source-archive", type=Path, default=None, help="Pre-verified SQLite amalgamation .zip")
    parser.add_argument(
        "--rids",
        default="win-x64,win-x86,win-arm64",
        help="Comma-separated Windows RIDs to build (default: win-x64,win-x86,win-arm64)",
    )
    parser.add_argument("--output", type=Path, required=True, help="Output directory for runtimes/")
    parser.add_argument("--work-dir", type=Path, default=Path("work"), help="Working directory")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    sqlite_version = args.version or get_latest_version()
    package_version = args.package_version or sqlite_version
    commit = resolve_short_commit(args.commit, repo_root)
    build_url = resolve_build_url(args.build_url)

    selected = [r.strip() for r in args.rids.split(",") if r.strip()]
    for rid in selected:
        if rid not in WINDOWS_TARGETS:
            raise ValueError(f"Unknown Windows RID: {rid}")

    print(
        f"[info] Building Windows {selected} e_sqlite3.dll for SQLite {sqlite_version} "
        f"(pkg={package_version}, commit={commit or 'local'}) via MSVC /MT + /GL /LTCG + /GUARD:CF + VERSIONINFO",
        flush=True,
    )

    sqlite_source = download_amalgamation_info(sqlite_version, args.work_dir, archive_path=args.source_archive)
    common_flags = load_common_flags(repo_root)
    msvc_flags = convert_flags_to_msvc(common_flags)

    toolchain: dict[str, dict[str, str]] = {}
    for rid in selected:
        toolchain[rid] = build_one(
            rid=rid,
            sqlite_version=sqlite_version,
            package_version=package_version,
            commit=commit,
            source=sqlite_source,
            build_url=build_url,
            msvc_flags=msvc_flags,
            work_dir=args.work_dir,
            output_root=args.output,
        )

    write_buildinfo(
        args.output,
        "windows",
        source=sqlite_source.to_dict(),
        toolchain={"compiler": "MSVC /MT /GL /LTCG /guard:cf /Brepro", "flags": msvc_flags, "targets": toolchain},
        build_url=build_url,
        commit=commit,
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
