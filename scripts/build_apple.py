#!/usr/bin/env python3
"""Compile SQLite amalgamation into macOS, MacCatalyst, iOS, and iOS Simulator native binaries."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from build_metadata import (
    deterministic_env,
    parse_version_quad,
    resolve_build_url,
    resolve_short_commit,
    tool_version,
    write_apple_provenance_c,
    write_buildinfo,
)
from sqlite_upstream import (
    download_amalgamation_info,
    get_latest_version,
    load_common_flags,
)

MACHO_MAGICS = {
    b"\xcf\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xce",
    b"\xca\xfe\xba\xbe",
}

APPLE_VISIBILITY_FLAGS: tuple[str, ...] = (
    "-fvisibility=hidden",
    '-DSQLITE_API=__attribute__((visibility("default")))',
)


def xcrun_sdk_path(sdk: str) -> str:
    return subprocess.check_output(["xcrun", "--sdk", sdk, "--show-sdk-path"], text=True).strip()


def validate_macho(path: Path) -> None:
    if path.read_bytes()[:4] not in MACHO_MAGICS:
        raise RuntimeError(f"{path} is not a valid Mach-O binary")


def validate_archive(path: Path) -> None:
    if path.read_bytes()[:8] != b"!<arch>\n":
        raise RuntimeError(f"{path} is not a valid static archive (.a)")


def format_macho_versions(sqlite_version: str) -> tuple[str, str]:
    """Format Mach-O -current_version (X.Y.Z, each <=65535/255) and -compatibility_version."""
    major, minor, patch, _ = parse_version_quad(sqlite_version)
    return f"{major}.{min(minor, 255)}.{min(patch, 255)}", f"{major}.0.0"


def build_dylib(
    rid: str,
    sdk: str,
    extra_flags: list[str],
    common_flags: list[str],
    sqlite3_c: Path,
    sqlite_version: str,
    package_version: str,
    commit: str,
    source_url: str,
    build_url: str,
    source_sha3_256: str,
    work_dir: Path,
    output_root: Path,
) -> tuple[str, Path, int]:
    out_dir = output_root / "runtimes" / rid / "native"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_dylib = out_dir / "libe_sqlite3.dylib"
    current_ver, compat_ver = format_macho_versions(sqlite_version)

    provenance_c = write_apple_provenance_c(
        work_dir / "provenance" / rid / "provenance.c",
        sqlite_version=sqlite_version,
        package_version=package_version,
        commit=commit,
        rid=rid,
        source_url=source_url,
        build_url=build_url,
        source_sha3_256=source_sha3_256,
    )

    cmd = [
        "xcrun",
        "--sdk",
        sdk,
        "clang",
        "-dynamiclib",
        "-fPIC",
        f"-ffile-prefix-map={work_dir.resolve()}=.",
        *APPLE_VISIBILITY_FLAGS,
        *extra_flags,
        *common_flags,
        "-install_name",
        "@rpath/libe_sqlite3.dylib",
        "-current_version",
        current_ver,
        "-compatibility_version",
        compat_ver,
        str(sqlite3_c),
        str(provenance_c),
        "-o",
        str(out_dylib),
    ]
    env = deterministic_env()
    print(f"[build] {rid} (dylib {current_ver})", flush=True)
    subprocess.run(cmd, check=True, env=env)
    subprocess.run(["xcrun", "strip", "-x", str(out_dylib)], check=True, env=env)
    validate_macho(out_dylib)
    return rid, out_dylib, out_dylib.stat().st_size


def build_static_a(
    rid: str,
    sdk: str,
    extra_flags: list[str],
    common_flags: list[str],
    sqlite3_c: Path,
    sqlite_version: str,
    package_version: str,
    commit: str,
    source_url: str,
    build_url: str,
    source_sha3_256: str,
    work_dir: Path,
    output_root: Path,
) -> tuple[str, Path, int]:
    obj_dir = work_dir / "obj" / rid
    obj_dir.mkdir(parents=True, exist_ok=True)
    obj_file = obj_dir / "sqlite3.o"
    prov_obj = obj_dir / "provenance.o"

    out_dir = output_root / "runtimes" / rid / "native"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_a = out_dir / "e_sqlite3.a"
    if out_a.exists():
        out_a.unlink()

    provenance_c = write_apple_provenance_c(
        work_dir / "provenance" / rid / "provenance.c",
        sqlite_version=sqlite_version,
        package_version=package_version,
        commit=commit,
        rid=rid,
        source_url=source_url,
        build_url=build_url,
        source_sha3_256=source_sha3_256,
    )

    prefix_map = f"-ffile-prefix-map={work_dir.resolve()}=."
    cmd = [
        "xcrun",
        "--sdk",
        sdk,
        "clang",
        "-c",
        prefix_map,
        *APPLE_VISIBILITY_FLAGS,
        *extra_flags,
        *common_flags,
        "-DSQLITE_OMIT_LOAD_EXTENSION=1",
        str(sqlite3_c),
        "-o",
        str(obj_file),
    ]
    prov_cmd = [
        "xcrun",
        "--sdk",
        sdk,
        "clang",
        "-c",
        prefix_map,
        *extra_flags,
        "-O2",
        str(provenance_c),
        "-o",
        str(prov_obj),
    ]
    env = deterministic_env()
    print(f"[build] {rid} (static archive)", flush=True)
    subprocess.run(cmd, check=True, env=env)
    subprocess.run(prov_cmd, check=True, env=env)
    # ZERO_AR_DATE=1 (deterministic_env) zeroes member timestamps so archives are byte-reproducible.
    subprocess.run(["xcrun", "ar", "rcs", str(out_a), str(obj_file), str(prov_obj)], check=True, env=env)
    validate_archive(out_a)
    return rid, out_a, out_a.stat().st_size


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Apple native SQLite binaries via Xcode.")
    parser.add_argument("--version", default="", help="SQLite version (default: latest)")
    parser.add_argument("--package-version", default="", help="NuGet package version (defaults to --version)")
    parser.add_argument("--commit", default="", help="Git commit SHA for embedded provenance comment")
    parser.add_argument("--build-url", default="", help="CI run URL recorded in buildinfo metadata")
    parser.add_argument("--source-archive", type=Path, default=None, help="Pre-verified SQLite amalgamation .zip")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for runtimes/")
    parser.add_argument("--work-dir", type=Path, default=Path("work"), help="Working directory")
    parser.add_argument("--jobs", type=int, default=max(1, min(os.cpu_count() or 2, 4)), help="Parallel build jobs")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    version = args.version or get_latest_version()
    package_version = args.package_version or version
    commit = resolve_short_commit(args.commit, repo_root)
    build_url = resolve_build_url(args.build_url)
    source = download_amalgamation_info(version, args.work_dir, archive_path=args.source_archive)
    sqlite3_c = source.sqlite3_c
    common_flags = load_common_flags(repo_root)

    macosx_sdk = xcrun_sdk_path("macosx")
    catalyst_common = [
        "-isysroot",
        macosx_sdk,
        "-iframework",
        f"{macosx_sdk}/System/iOSSupport/System/Library/Frameworks",
    ]

    meta_args = (version, package_version, commit, source.url, build_url, source.sha3_256, args.work_dir, args.output)
    tasks = [
        # macOS
        (build_dylib, ("osx-arm64", "macosx", ["-arch", "arm64", "-mmacosx-version-min=11.0"], common_flags, sqlite3_c, *meta_args)),
        (build_dylib, ("osx-x64", "macosx", ["-arch", "x86_64", "-mmacosx-version-min=11.0"], common_flags, sqlite3_c, *meta_args)),
        # MacCatalyst
        (build_dylib, ("maccatalyst-arm64", "macosx", ["-target", "arm64-apple-ios14.2-macabi", *catalyst_common], common_flags, sqlite3_c, *meta_args)),
        (build_dylib, ("maccatalyst-x64", "macosx", ["-target", "x86_64-apple-ios14.2-macabi", *catalyst_common], common_flags, sqlite3_c, *meta_args)),
        # iOS & iOS Simulator (static archives for NativeAOT / Mono AOT linking)
        (build_static_a, ("ios-arm64", "iphoneos", ["-arch", "arm64", "-miphoneos-version-min=12.0"], common_flags, sqlite3_c, *meta_args)),
        (build_static_a, ("iossimulator-arm64", "iphonesimulator", ["-arch", "arm64", "-mios-simulator-version-min=12.0"], common_flags, sqlite3_c, *meta_args)),
        (build_static_a, ("iossimulator-x64", "iphonesimulator", ["-arch", "x86_64", "-mios-simulator-version-min=12.0"], common_flags, sqlite3_c, *meta_args)),
    ]

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures = [pool.submit(fn, *fn_args) for fn, fn_args in tasks]
        for fut in as_completed(futures):
            rid, out_path, size = fut.result()
            print(f"[ok] {rid} -> {out_path} ({size:,} bytes)", flush=True)

    write_buildinfo(
        args.output,
        "apple",
        source=source.to_dict(),
        toolchain={
            "compiler": "Xcode clang",
            "xcode": " ".join(
                subprocess.run(["xcodebuild", "-version"], capture_output=True, text=True, check=False).stdout.split()
            ),
            "clang": tool_version(["xcrun", "clang", "--version"]),
            "sdks": {
                sdk: tool_version(["xcrun", "--sdk", sdk, "--show-sdk-version"])
                for sdk in ("macosx", "iphoneos", "iphonesimulator")
            },
            "flags": [*APPLE_VISIBILITY_FLAGS, *common_flags],
        },
        build_url=build_url,
        commit=commit,
    )

    return 0


if __name__ == "__main__":
    sys.exit(main())
