#!/usr/bin/env python3
"""Cross-compile SQLite amalgamation into Android shared libraries using Android NDK Clang."""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import sys
from pathlib import Path

from build_metadata import (
    deterministic_env,
    resolve_build_url,
    resolve_short_commit,
    tool_version,
    write_buildinfo,
    write_elf_provenance_c,
)
from sqlite_upstream import (
    download_amalgamation_info,
    get_latest_version,
    load_common_flags,
)

# Minimum API level 21 (Android 5.0) covers all supported .NET for Android / MAUI targets.
ANDROID_API_LEVEL = 21

ANDROID_TARGETS: dict[str, str] = {
    "android-arm64": f"aarch64-linux-android{ANDROID_API_LEVEL}-clang",
    "android-arm": f"armv7a-linux-androideabi{ANDROID_API_LEVEL}-clang",
    "android-x64": f"x86_64-linux-android{ANDROID_API_LEVEL}-clang",
    "android-x86": f"i686-linux-android{ANDROID_API_LEVEL}-clang",
}

ANDROID_HARDENING_FLAGS: tuple[str, ...] = (
    "-fvisibility=hidden",
    '-DSQLITE_API=__attribute__((visibility("default")))',
    "-fstack-protector-strong",
    "-Wl,-Bsymbolic-functions",
    "-Wl,-z,relro,-z,now",
    "-Wl,-z,noexecstack",
)


def find_ndk_bin(ndk_root: Path | None, ndk_version: str = "") -> Path:
    candidates: list[Path] = []
    if ndk_root:
        candidates.append(ndk_root)
    if ndk_version.strip():
        for sdk_var in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
            sdk_val = os.environ.get(sdk_var)
            if sdk_val:
                ndk_parent = Path(sdk_val) / "ndk"
                if ndk_parent.is_dir():
                    matches = sorted(p for p in ndk_parent.iterdir() if p.is_dir() and p.name.startswith(ndk_version.strip()))
                    candidates.extend(reversed(matches))
    # Prefer stable default ANDROID_NDK_HOME / ANDROID_NDK_ROOT before floating ANDROID_NDK_LATEST_HOME.
    for var in ("ANDROID_NDK_HOME", "ANDROID_NDK_ROOT", "NDK_HOME", "ANDROID_NDK_LATEST_HOME"):
        val = os.environ.get(var)
        if val:
            candidates.append(Path(val))

    sys_name = platform.system().lower()
    host_tag = {
        "linux": "linux-x86_64",
        "darwin": "darwin-x86_64",
        "windows": "windows-x86_64",
    }.get(sys_name, "linux-x86_64")

    for base in candidates:
        bin_dir = base / "toolchains" / "llvm" / "prebuilt" / host_tag / "bin"
        if bin_dir.is_dir():
            return bin_dir

    raise RuntimeError(
        "Android NDK toolchain not found. Set ANDROID_NDK_HOME (or pass --ndk-home / --ndk-version)."
    )


def validate_elf(path: Path) -> None:
    if path.read_bytes()[:4] != b"\x7fELF":
        raise RuntimeError(f"{path} is not a valid ELF binary")


def ndk_revision(ndk_bin: Path) -> str:
    # <ndk>/toolchains/llvm/prebuilt/<host>/bin -> <ndk>/source.properties
    props = ndk_bin.parents[4] / "source.properties"
    if props.is_file():
        for line in props.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("Pkg.Revision"):
                return line.split("=", 1)[1].strip()
    return "<unknown>"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Android libe_sqlite3.so via Android NDK.")
    parser.add_argument("--version", default="", help="SQLite version (default: latest)")
    parser.add_argument("--package-version", default="", help="NuGet package version (defaults to --version)")
    parser.add_argument("--commit", default="", help="Git commit SHA for embedded provenance comment")
    parser.add_argument("--build-url", default="", help="CI run URL recorded in buildinfo metadata")
    parser.add_argument("--source-archive", type=Path, default=None, help="Pre-verified SQLite amalgamation .zip")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for runtimes/")
    parser.add_argument("--work-dir", type=Path, default=Path("work"), help="Working directory")
    parser.add_argument("--ndk-home", type=Path, default=None, help="Android NDK root path")
    parser.add_argument("--ndk-version", default="", help="Optional Android NDK version prefix under ANDROID_HOME/ndk")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    version = args.version or get_latest_version()
    package_version = args.package_version or version
    commit = resolve_short_commit(args.commit, repo_root)
    build_url = resolve_build_url(args.build_url)
    source = download_amalgamation_info(version, args.work_dir, archive_path=args.source_archive)
    sqlite3_c = source.sqlite3_c
    common_flags = load_common_flags(repo_root)
    ndk_bin = find_ndk_bin(args.ndk_home, args.ndk_version)
    strip_tool = ndk_bin / "llvm-strip"
    env = deterministic_env()

    for rid, compiler_name in ANDROID_TARGETS.items():
        compiler = ndk_bin / compiler_name
        if not compiler.exists():
            raise RuntimeError(f"NDK compiler not found: {compiler}")

        out_dir = args.output / "runtimes" / rid / "native"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_so = out_dir / "libe_sqlite3.so"

        provenance_c = write_elf_provenance_c(
            args.work_dir / "provenance" / rid / "provenance.c",
            sqlite_version=version,
            package_version=package_version,
            commit=commit,
            rid=rid,
            source_url=source.url,
            build_url=build_url,
            source_sha3_256=source.sha3_256,
        )

        cmd = [
            str(compiler),
            "-shared",
            "-fPIC",
            f"-ffile-prefix-map={args.work_dir.resolve()}=.",
            *ANDROID_HARDENING_FLAGS,
            *common_flags,
            "-Wl,-soname,libe_sqlite3.so",
            # Required for Android 15+ 16 KB page-size compatibility on Google Play.
            "-Wl,-z,max-page-size=16384",
            str(sqlite3_c),
            str(provenance_c),
            "-o",
            str(out_so),
            "-llog",
            "-lm",
            "-ldl",
        ]
        print(f"[build] {rid} ({compiler.name})")
        subprocess.run(cmd, check=True, env=env)
        if strip_tool.exists():
            subprocess.run([str(strip_tool), "--strip-unneeded", str(out_so)], check=True, env=env)
        validate_elf(out_so)
        print(f"[ok] {rid} -> {out_so} ({out_so.stat().st_size:,} bytes)")

    write_buildinfo(
        args.output,
        "android",
        source=source.to_dict(),
        toolchain={
            "compiler": "Android NDK clang",
            "ndk": ndk_revision(ndk_bin),
            "clang": tool_version([str(ndk_bin / ANDROID_TARGETS["android-arm64"]), "--version"]),
            "apiLevel": ANDROID_API_LEVEL,
            "flags": [*ANDROID_HARDENING_FLAGS, *common_flags],
            "targets": ANDROID_TARGETS,
        },
        build_url=build_url,
        commit=commit,
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
