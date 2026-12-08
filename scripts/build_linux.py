#!/usr/bin/env python3
"""Cross-compile SQLite amalgamation into Linux glibc and musl shared libraries using zig cc."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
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

LINUX_TARGETS: dict[str, tuple[str, list[str]]] = {
    "linux-x64": ("x86_64-linux-gnu.2.17", ["-lpthread", "-ldl", "-lm"]),
    "linux-x86": ("x86-linux-gnu.2.17", ["-lpthread", "-ldl", "-lm"]),
    "linux-arm64": ("aarch64-linux-gnu.2.17", ["-lpthread", "-ldl", "-lm"]),
    "linux-arm": ("arm-linux-gnueabihf.2.17", ["-lpthread", "-ldl", "-lm"]),
    "linux-armel": ("arm-linux-gnueabi.2.17", ["-lpthread", "-ldl", "-lm"]),
    "linux-riscv64": ("riscv64-linux-gnu.2.27", ["-lpthread", "-ldl", "-lm"]),
    "linux-s390x": ("s390x-linux-gnu.2.17", ["-lpthread", "-ldl", "-lm"]),
    "linux-ppc64le": ("powerpc64le-linux-gnu.2.19", ["-lpthread", "-ldl", "-lm"]),
    # .NET RID 'linux-mips64' targets little-endian MIPS64 (Loongson 3A / Debian mips64el, ELFDATA2LSB).
    "linux-mips64": ("mips64el-linux-gnuabi64.2.17", ["-lpthread", "-ldl", "-lm"]),
    "linux-musl-x64": ("x86_64-linux-musl", ["-lm"]),
    "linux-musl-arm64": ("aarch64-linux-musl", ["-lm"]),
    "linux-musl-arm": ("arm-linux-musleabihf", ["-lm"]),
    "linux-musl-riscv64": ("riscv64-linux-musl", ["-lm"]),
    "linux-musl-s390x": ("s390x-linux-musl", ["-lm"]),
}

ELF_HARDENING_FLAGS: tuple[str, ...] = (
    "-fvisibility=hidden",
    '-DSQLITE_API=__attribute__((visibility("default")))',
    "-fno-semantic-interposition",
    "-Wl,-z,relro,-z,now",
    "-Wl,-z,noexecstack",
)


def validate_elf(path: Path) -> None:
    if path.read_bytes()[:4] != b"\x7fELF":
        raise RuntimeError(f"{path} is not a valid ELF binary")


def build_one(
    rid: str,
    triple: str,
    link_libs: list[str],
    zig_exe: str,
    common_flags: list[str],
    sqlite3_c: Path,
    sqlite_version: str,
    package_version: str,
    commit: str,
    source_url: str,
    build_url: str,
    source_sha3_256: str,
    output_root: Path,
    work_dir: Path,
) -> tuple[str, Path, int]:
    out_dir = output_root / "runtimes" / rid / "native"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_so = out_dir / "libe_sqlite3.so"

    provenance_c = write_elf_provenance_c(
        work_dir / "provenance" / rid / "provenance.c",
        sqlite_version=sqlite_version,
        package_version=package_version,
        commit=commit,
        rid=rid,
        source_url=source_url,
        build_url=build_url,
        source_sha3_256=source_sha3_256,
    )

    env = deterministic_env()
    env["ZIG_LOCAL_CACHE_DIR"] = str((work_dir / "zig-cache" / rid).resolve())
    env["ZIG_GLOBAL_CACHE_DIR"] = str((work_dir / "zig-global-cache").resolve())

    cmd = [
        zig_exe,
        "cc",
        "-target",
        triple,
        "-shared",
        "-fPIC",
        "-s",
        f"-ffile-prefix-map={work_dir.resolve()}=.",
        *ELF_HARDENING_FLAGS,
        *common_flags,
        "-Wl,-soname,libe_sqlite3.so",
        str(sqlite3_c),
        str(provenance_c),
        "-o",
        str(out_so),
        *link_libs,
    ]
    print(f"[build] {rid} ({triple})", flush=True)
    subprocess.run(cmd, check=True, env=env)
    validate_elf(out_so)
    return rid, out_so, out_so.stat().st_size


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Linux glibc/musl libe_sqlite3.so via zig cc.")
    parser.add_argument("--version", default="", help="SQLite version (default: latest)")
    parser.add_argument("--package-version", default="", help="NuGet package version (defaults to --version)")
    parser.add_argument("--commit", default="", help="Git commit SHA for embedded provenance comment")
    parser.add_argument("--build-url", default="", help="CI run URL recorded in buildinfo metadata")
    parser.add_argument("--source-archive", type=Path, default=None, help="Pre-verified SQLite amalgamation .zip")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for runtimes/")
    parser.add_argument("--work-dir", type=Path, default=Path("work"), help="Working directory")
    parser.add_argument(
        "--rids",
        default="",
        help="Comma-separated list of RIDs to build (default: all supported Linux RIDs)",
    )
    parser.add_argument("--jobs", type=int, default=max(1, min(os.cpu_count() or 2, 4)), help="Parallel build jobs")
    parser.add_argument("--zig", default="zig", help="Path to zig executable")
    args = parser.parse_args()

    if not shutil.which(args.zig):
        raise RuntimeError(f"'{args.zig}' not found in PATH. Install Zig first.")

    repo_root = Path(__file__).resolve().parent.parent
    version = args.version or get_latest_version()
    package_version = args.package_version or version
    commit = resolve_short_commit(args.commit, repo_root)
    build_url = resolve_build_url(args.build_url)
    source = download_amalgamation_info(version, args.work_dir, archive_path=args.source_archive)
    sqlite3_c = source.sqlite3_c
    common_flags = load_common_flags(repo_root)

    selected = (
        [r.strip() for r in args.rids.split(",") if r.strip()]
        if args.rids
        else list(LINUX_TARGETS.keys())
    )
    for rid in selected:
        if rid not in LINUX_TARGETS:
            raise ValueError(f"Unknown Linux RID: {rid}")

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [
            pool.submit(
                build_one,
                rid,
                LINUX_TARGETS[rid][0],
                LINUX_TARGETS[rid][1],
                args.zig,
                common_flags,
                sqlite3_c,
                version,
                package_version,
                commit,
                source.url,
                build_url,
                source.sha3_256,
                args.output,
                args.work_dir,
            )
            for rid in selected
        ]
        for fut in as_completed(futures):
            rid, out_so, size = fut.result()
            print(f"[ok] {rid} -> {out_so} ({size:,} bytes)", flush=True)

    write_buildinfo(
        args.output,
        "linux",
        source=source.to_dict(),
        toolchain={
            "compiler": "zig cc",
            "zig": tool_version([args.zig, "version"]),
            "flags": [*ELF_HARDENING_FLAGS, *common_flags],
            "targets": {rid: LINUX_TARGETS[rid][0] for rid in selected},
        },
        build_url=build_url,
        commit=commit,
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
