#!/usr/bin/env python3
"""Shared native binary version, build-provenance, and toolchain build-info helpers."""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

PACKAGE_ID = "SQLite3.NativeAssets"
REPO_URL = "https://github.com/DexterWoo/SQLite3.NativeAssets"
SQLITE_COPYRIGHT = "Public Domain (https://sqlite.org/copyright.html)"


def parse_version_quad(version: str) -> tuple[int, int, int, int]:
    """Parse a 3- or 4-part numeric version string into a 4-tuple of uint16-safe integers."""
    parts = [int(p) for p in version.strip().split(".") if p.strip()]
    if len(parts) < 3 or len(parts) > 4:
        raise ValueError(f"Expected 3- or 4-part version string, got '{version}'")
    while len(parts) < 4:
        parts.append(0)
    return parts[0], parts[1], parts[2], parts[3]


def resolve_short_commit(cli_commit: str, repo_root: Path) -> str:
    candidate = cli_commit.strip() or os.environ.get("GITHUB_SHA", "").strip()
    if not candidate:
        try:
            candidate = subprocess.check_output(
                ["git", "rev-parse", "HEAD"],
                cwd=repo_root,
                stderr=subprocess.DEVNULL,
                text=True,
            ).strip()
        except (OSError, subprocess.CalledProcessError):
            candidate = ""
    if re.fullmatch(r"[0-9a-fA-F]{7,40}", candidate):
        return candidate[:7].lower()
    return ""


def resolve_build_url(cli_build_url: str = "") -> str:
    """Resolve the GitHub Actions run URL (or repository URL for local builds) for manifest metadata."""
    candidate = cli_build_url.strip()
    if candidate:
        return candidate
    server = os.environ.get("GITHUB_SERVER_URL", "").strip().rstrip("/")
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip().strip("/")
    run_id = os.environ.get("GITHUB_RUN_ID", "").strip()
    if server and repo and run_id:
        return f"{server}/{repo}/actions/runs/{run_id}"
    return REPO_URL


def _rc_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '""')


def _c_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def format_build_description(
    sqlite_version: str = "",
    source_url: str = "",
    build_url: str = "",
) -> str:
    """Format the traceable build description carrying the exact source URL and the CI run URL.

    The run URL is part of the binary's fingerprint (the Actions link is shown in the file properties).
    Rebuilds stay bit-for-bit reproducible because the same URL is recorded in the attested manifest.json
    and is passed back to the build scripts automatically by ``scripts/reproduce.py release``.
    """
    ver = sqlite_version.strip()
    lead = f"SQLite {ver} native library" if ver else "SQLite native library"
    src = source_url.strip() or "https://sqlite.org/download.html"
    return f"{lead} built from {src} via {resolve_build_url(build_url)}"


def _format_provenance_details(
    sqlite_version: str,
    package_version: str = "",
    commit: str = "",
    rid: str = "",
    source_sha3_256: str = "",
) -> list[str]:
    pkg_ver = package_version.strip() or sqlite_version.strip()
    details: list[str] = [f"{PACKAGE_ID} {pkg_ver}"]
    if rid:
        details.append(rid)
    if commit:
        details.append(f"commit {commit}")
    if source_sha3_256.strip():
        details.append(f"sha3-256:{source_sha3_256.strip().lower()}")
    return details


def format_provenance_comment(
    sqlite_version: str,
    package_version: str = "",
    commit: str = "",
    rid: str = "",
    source_url: str = "",
    build_url: str = "",
    source_sha3_256: str = "",
) -> str:
    desc = format_build_description(sqlite_version, source_url, build_url)
    details = _format_provenance_details(
        sqlite_version=sqlite_version,
        package_version=package_version,
        commit=commit,
        rid=rid,
        source_sha3_256=source_sha3_256,
    )
    return f"{desc} ({', '.join(details)})"


def render_windows_rc(
    sqlite_version: str,
    package_version: str = "",
    commit: str = "",
    rid: str = "",
    source_url: str = "",
    build_url: str = "",
    source_sha3_256: str = "",
) -> str:
    """Render a Windows VS_VERSION_INFO .rc resource script for e_sqlite3.dll."""
    pkg_ver = package_version.strip() or sqlite_version.strip()
    major, minor, patch, rev = parse_version_quad(pkg_ver)
    file_ver_str = f"{major}.{minor}.{patch}.{rev}"
    description = format_build_description(sqlite_version, source_url, build_url)
    details = _format_provenance_details(
        sqlite_version=sqlite_version,
        package_version=pkg_ver,
        commit=commit,
        rid=rid,
        source_sha3_256=source_sha3_256,
    )
    # Keep each RC string literal concise (<255 chars for rc.exe) while preserving full source fingerprint.
    comment = " | ".join(details)

    return "\r\n".join(
        [
            "#include <winresrc.h>",
            "",
            "LANGUAGE LANG_ENGLISH, SUBLANG_ENGLISH_US",
            "",
            "VS_VERSION_INFO VERSIONINFO",
            f" FILEVERSION {major},{minor},{patch},{rev}",
            f" PRODUCTVERSION {major},{minor},{patch},{rev}",
            " FILEFLAGSMASK 0x3fL",
            " FILEFLAGS 0x0L",
            " FILEOS VOS_NT_WINDOWS32",
            " FILETYPE VFT_DLL",
            " FILESUBTYPE 0x0L",
            "BEGIN",
            '    BLOCK "StringFileInfo"',
            "    BEGIN",
            '        BLOCK "040904b0"',
            "        BEGIN",
            f'            VALUE "CompanyName", "{_rc_escape(PACKAGE_ID)}"',
            f'            VALUE "FileDescription", "{_rc_escape(description)}"',
            f'            VALUE "FileVersion", "{_rc_escape(file_ver_str)}"',
            '            VALUE "InternalName", "e_sqlite3.dll"',
            f'            VALUE "LegalCopyright", "{_rc_escape(SQLITE_COPYRIGHT)}"',
            '            VALUE "OriginalFilename", "e_sqlite3.dll"',
            '            VALUE "ProductName", "SQLite"',
            f'            VALUE "ProductVersion", "{_rc_escape(pkg_ver)}"',
            f'            VALUE "Comments", "{_rc_escape(comment)}"',
            "        END",
            "    END",
            '    BLOCK "VarFileInfo"',
            "    BEGIN",
            '        VALUE "Translation", 0x409, 1200',
            "    END",
            "END",
            "",
        ]
    )


def write_elf_provenance_c(
    dest: Path,
    sqlite_version: str,
    package_version: str = "",
    commit: str = "",
    rid: str = "",
    source_url: str = "",
    build_url: str = "",
    source_sha3_256: str = "",
) -> Path:
    """Write a companion C unit emitting standard ELF .comment provenance via assembler .ident."""
    comment = format_provenance_comment(
        sqlite_version=sqlite_version,
        package_version=package_version,
        commit=commit,
        rid=rid,
        source_url=source_url,
        build_url=build_url,
        source_sha3_256=source_sha3_256,
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Use assembler .ident directly so ELF .comment is emitted even when toolchains (e.g. zig cc) pass -fno-ident.
    dest.write_text(f'__asm__(".ident \\"{_c_escape(comment)}\\"");\n', encoding="utf-8")
    return dest


def write_apple_provenance_c(
    dest: Path,
    sqlite_version: str,
    package_version: str = "",
    commit: str = "",
    rid: str = "",
    source_url: str = "",
    build_url: str = "",
    source_sha3_256: str = "",
) -> Path:
    """Write a companion C unit embedding non-exported Mach-O provenance metadata."""
    comment = format_provenance_comment(
        sqlite_version=sqlite_version,
        package_version=package_version,
        commit=commit,
        rid=rid,
        source_url=source_url,
        build_url=build_url,
        source_sha3_256=source_sha3_256,
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(
        'static const char sqlite3_nativeassets_provenance[] '
        '__attribute__((used, section("__TEXT,__const"))) = '
        f'"{_c_escape(comment)}";\n',
        encoding="utf-8",
    )
    return dest


def write_wasm_provenance_c(
    dest: Path,
    sqlite_version: str,
    package_version: str = "",
    commit: str = "",
    rid: str = "",
    source_url: str = "",
    build_url: str = "",
    source_sha3_256: str = "",
) -> Path:
    """Write a companion C unit embedding deterministic provenance metadata in WebAssembly static archives."""
    comment = format_provenance_comment(
        sqlite_version=sqlite_version,
        package_version=package_version,
        commit=commit,
        rid=rid,
        source_url=source_url,
        build_url=build_url,
        source_sha3_256=source_sha3_256,
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(
        'static const char sqlite3_nativeassets_provenance[] '
        '__attribute__((used)) = '
        f'"{_c_escape(comment)}";\n',
        encoding="utf-8",
    )
    return dest


# ---------------------------------------------------------------------------
# Reproducibility & toolchain build-info
# ---------------------------------------------------------------------------

_RUNNER_ENV_KEYS = ("ImageOS", "ImageVersion", "RUNNER_OS", "RUNNER_ARCH", "RUNNER_ENVIRONMENT")


def deterministic_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """Return an environment that makes archivers and toolchains emit timestamp-free output."""
    env = dict(os.environ if base is None else base)
    env["ZERO_AR_DATE"] = "1"  # Apple ar/libtool: zero member mtimes
    env["SOURCE_DATE_EPOCH"] = env.get("SOURCE_DATE_EPOCH", "0")
    return env


def tool_version(cmd: list[str], env: dict[str, str] | None = None) -> str:
    """Return the first non-empty line a tool prints for its version banner (stdout or stderr)."""
    try:
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    except OSError as exc:
        return f"<unavailable: {exc}>"
    lines = [ln.strip() for ln in ((proc.stdout or "") + "\n" + (proc.stderr or "")).splitlines() if ln.strip()]
    # Prefer an explicit version banner (e.g. MSVC prints usage on stdout and its banner on stderr).
    for line in lines:
        if "version" in line.lower():
            return line
    return lines[0] if lines else "<unknown>"


def collect_runner_info() -> dict[str, str]:
    info = {k: os.environ[k] for k in _RUNNER_ENV_KEYS if os.environ.get(k)}
    info["platform"] = platform.platform()
    info["python"] = sys.version.split()[0]
    return info


def write_buildinfo(
    output_root: Path,
    name: str,
    source: dict,
    toolchain: dict,
    build_url: str = "",
    commit: str = "",
) -> Path:
    """Write artifacts/buildinfo/<name>.json describing the exact inputs needed to reproduce a build."""
    dest = output_root / "buildinfo" / f"{name}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "name": name,
        "buildUrl": resolve_build_url(build_url),
        "commit": commit,
        "source": source,
        "runner": collect_runner_info(),
        "toolchain": toolchain,
    }
    dest.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"[info] Build info -> {dest}", flush=True)
    return dest
