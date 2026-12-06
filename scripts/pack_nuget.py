#!/usr/bin/env python3
"""Validate native artifacts and pack the multi-platform NuGet package via dotnet pack."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

MACHO_MAGICS = {
    b"\xcf\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xce",
    b"\xca\xfe\xba\xbe",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_native_binary(path: Path) -> None:
    size = path.stat().st_size
    if size < 1024:
        raise RuntimeError(f"Native binary looks unexpectedly small ({size} bytes): {path}")
    head = path.read_bytes()[:8]
    suffix = path.suffix.lower()
    if suffix == ".dll" and not head.startswith(b"MZ"):
        raise RuntimeError(f"Invalid PE DLL header: {path}")
    elif suffix == ".so" and not head.startswith(b"\x7fELF"):
        raise RuntimeError(f"Invalid ELF shared object header: {path}")
    elif suffix == ".dylib" and head[:4] not in MACHO_MAGICS:
        raise RuntimeError(f"Invalid Mach-O dylib header: {path}")
    elif suffix == ".a" and not head.startswith(b"!<arch>\n"):
        raise RuntimeError(f"Invalid static archive (.a) header: {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Assemble and pack the NuGet package.")
    parser.add_argument("--package-id", default="SQLite3.NativeAssets")
    parser.add_argument("--sqlite-version", required=True, help="Upstream SQLite version, e.g. 3.54.1")
    parser.add_argument("--package-version", default="", help="NuGet version (defaults to --sqlite-version)")
    parser.add_argument("--artifacts", type=Path, required=True, help="Directory containing runtimes/")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for .nupkg")
    parser.add_argument("--staging", type=Path, default=Path("staging"), help="Staging directory")
    parser.add_argument("--require-all", action="store_true", help="Fail if any core platform is missing")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    pkg_version = args.package_version or args.sqlite_version
    pkg_id = args.package_id
    runtimes_src = args.artifacts / "runtimes"

    if not runtimes_src.is_dir():
        raise RuntimeError(f"runtimes directory not found under {args.artifacts}")

    native_files = sorted(p for p in runtimes_src.rglob("*") if p.is_file())
    if not native_files:
        raise RuntimeError(f"No native binaries found under {runtimes_src}")

    for nf in native_files:
        validate_native_binary(nf)

    rids = sorted({p.relative_to(runtimes_src).parts[0] for p in native_files})
    if args.require_all:
        required = {"win-x64", "win-x86", "win-arm64", "linux-x64", "linux-arm64", "osx-x64", "osx-arm64"}
        missing = sorted(required - set(rids))
        if missing:
            raise RuntimeError(f"Missing required RIDs: {', '.join(missing)}")

    # Prepare clean staging directory
    if args.staging.exists():
        shutil.rmtree(args.staging)
    args.staging.mkdir(parents=True, exist_ok=True)

    # Copy runtimes
    shutil.copytree(runtimes_src, args.staging / "runtimes")

    # Copy license & README (NuGet requires a file extension or explicit filename match for license)
    shutil.copy2(repo_root / "LICENSE", args.staging / "LICENSE.txt")
    shutil.copy2(repo_root / "README.md", args.staging / "README.md")

    # Empty placeholder markers for net471 and netstandard2.0
    for tfm in ("net471", "netstandard2.0"):
        marker = args.staging / "lib" / tfm / "_._"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_bytes(b"")

    # Copy MSBuild props/targets and rename to match PackageId
    pkg_templates = repo_root / "build" / "package"
    for kind in ("build", "buildTransitive"):
        src_net471 = pkg_templates / kind / "net471"
        dst_net471 = args.staging / kind / "net471"
        dst_net471.mkdir(parents=True, exist_ok=True)
        for ext in (".props", ".targets"):
            src_file = src_net471 / f"SQLite3.NativeAssets{ext}"
            shutil.copy2(src_file, dst_net471 / f"{pkg_id}{ext}")

    # Copy browser-wasm targets only for TFMs that have built native assets
    wasm_root = args.staging / "runtimes" / "browser-wasm" / "nativeassets"
    if wasm_root.is_dir():
        for tfm_dir in sorted(p for p in wasm_root.iterdir() if p.is_dir()):
            tfm = tfm_dir.name
            src_target = pkg_templates / "buildTransitive" / tfm / "SQLite3.NativeAssets.targets"
            if src_target.exists():
                dst_dir = args.staging / "buildTransitive" / tfm
                dst_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_target, dst_dir / f"{pkg_id}.targets")

    # Build explicit <file> entries to avoid wildcard path doubling across platforms/NuGet versions
    file_entries: list[str] = [
        '    <file src="LICENSE.txt" target="LICENSE.txt" />',
        '    <file src="README.md" target="README.md" />',
    ]
    for folder in ("lib", "build", "buildTransitive", "runtimes"):
        root = args.staging / folder
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*")):
            if p.is_file():
                rel = p.relative_to(args.staging).as_posix()
                file_entries.append(f'    <file src="{rel}" target="{rel}" />')

    # Render final .nuspec from template
    nuspec_template = (pkg_templates / "SQLite3.NativeAssets.nuspec").read_text(encoding="utf-8")
    nuspec_rendered = (
        nuspec_template.replace("$id$", pkg_id)
        .replace("$version$", pkg_version)
        .replace("$sqliteVersion$", args.sqlite_version)
        .replace("$files$", "\n".join(file_entries))
    )
    nuspec_path = args.staging / f"{pkg_id}.nuspec"
    nuspec_path.write_text(nuspec_rendered, encoding="utf-8")

    # Verify XML well-formedness before invoking dotnet pack
    ET.fromstring(nuspec_rendered)

    # Isolate staging from machine-wide NuGet feeds so packing is offline and fast
    (args.staging / "NuGet.Config").write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <packageSources>
    <clear />
  </packageSources>
</configuration>
""",
        encoding="utf-8",
    )

    # Create a minimal SDK-style wrapper project in staging so dotnet pack produces a valid OPC nupkg
    pack_csproj = args.staging / "Pack.csproj"
    pack_csproj.write_text(
        f"""<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>netstandard2.0</TargetFramework>
    <IncludeBuildOutput>false</IncludeBuildOutput>
    <NoBuild>true</NoBuild>
    <EnableDefaultItems>false</EnableDefaultItems>
    <DisableImplicitFrameworkReferences>true</DisableImplicitFrameworkReferences>
    <NuGetAudit>false</NuGetAudit>
    <SuppressDependenciesWhenPacking>true</SuppressDependenciesWhenPacking>
    <NuspecFile>{nuspec_path.name}</NuspecFile>
    <NuspecBasePath>{args.staging.resolve()}</NuspecBasePath>
  </PropertyGroup>
</Project>
""",
        encoding="utf-8",
    )

    args.output.mkdir(parents=True, exist_ok=True)
    cmd = [
        "dotnet",
        "pack",
        str(pack_csproj),
        "--output",
        str(args.output.resolve()),
        "--verbosity",
        "minimal",
    ]
    print(f"[pack] Running: {' '.join(cmd)}")
    subprocess.run(cmd, check=True)

    nupkg = args.output / f"{pkg_id}.{pkg_version}.nupkg"
    if not nupkg.exists():
        raise RuntimeError(f"Expected package not found: {nupkg}")

    # Emit checksums and manifest
    manifest = {
        "packageId": pkg_id,
        "packageVersion": pkg_version,
        "sqliteVersion": args.sqlite_version,
        "rids": rids,
        "files": [
            {
                "path": p.relative_to(args.staging).as_posix(),
                "size": p.stat().st_size,
                "sha256": sha256_file(p),
            }
            for p in sorted((args.staging / "runtimes").rglob("*"))
            if p.is_file()
        ],
        "nupkg": {
            "name": nupkg.name,
            "size": nupkg.stat().st_size,
            "sha256": sha256_file(nupkg),
        },
    }
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (args.output / "SHA256SUMS.txt").write_text(
        f"{manifest['nupkg']['sha256']}  {nupkg.name}\n",
        encoding="utf-8",
    )

    print(f"[ok] Packed {nupkg} ({nupkg.stat().st_size:,} bytes) with {len(rids)} RIDs: {', '.join(rids)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
