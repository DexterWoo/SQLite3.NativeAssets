#!/usr/bin/env python3
"""Shared native binary version and build-provenance metadata helpers."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

PACKAGE_ID = "SQLite3.NativeAssets"
REPO_URL = "https://github.com/DexterWoo/SQLite3.NativeAssets"
SQLITE_DESCRIPTION = (
    "SQLite is a software library that implements a self-contained, "
    "serverless, zero-configuration, transactional SQL database engine."
)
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


def _rc_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '""')


def _c_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def format_provenance_comment(
    sqlite_version: str,
    package_version: str = "",
    commit: str = "",
    rid: str = "",
) -> str:
    pkg_ver = package_version.strip() or sqlite_version.strip()
    details: list[str] = [f"SQLite {sqlite_version.strip()}"]
    if rid:
        details.append(rid)
    if commit:
        details.append(f"commit {commit}")
    details.append(REPO_URL)
    return f"Built via {PACKAGE_ID} {pkg_ver} CI pipeline ({', '.join(details)})"


def render_windows_rc(
    sqlite_version: str,
    package_version: str = "",
    commit: str = "",
    rid: str = "",
) -> str:
    """Render a Windows VS_VERSION_INFO .rc resource script for e_sqlite3.dll."""
    pkg_ver = package_version.strip() or sqlite_version.strip()
    major, minor, patch, rev = parse_version_quad(pkg_ver)
    file_ver_str = f"{major}.{minor}.{patch}.{rev}"
    comment = format_provenance_comment(sqlite_version, pkg_ver, commit, rid)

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
            f'            VALUE "FileDescription", "{_rc_escape(SQLITE_DESCRIPTION)}"',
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
) -> Path:
    """Write a companion C unit emitting standard ELF .comment provenance via assembler .ident."""
    comment = format_provenance_comment(sqlite_version, package_version, commit, rid)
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
) -> Path:
    """Write a companion C unit embedding non-exported Mach-O provenance metadata."""
    comment = format_provenance_comment(sqlite_version, package_version, commit, rid)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(
        'static const char sqlite3_nativeassets_provenance[] '
        '__attribute__((used, section("__TEXT,__const"))) = '
        f'"{_c_escape(comment)}";\n',
        encoding="utf-8",
    )
    return dest
