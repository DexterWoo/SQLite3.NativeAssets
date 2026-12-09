#!/usr/bin/env python3
"""Validate native artifacts and pack the multi-platform NuGet package via dotnet pack."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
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

REQUIRED_NATIVE_FILES: tuple[str, ...] = (
    # Windows (3)
    "win-x64/native/e_sqlite3.dll",
    "win-x86/native/e_sqlite3.dll",
    "win-arm64/native/e_sqlite3.dll",
    # Linux glibc (9)
    "linux-x64/native/libe_sqlite3.so",
    "linux-x86/native/libe_sqlite3.so",
    "linux-arm64/native/libe_sqlite3.so",
    "linux-arm/native/libe_sqlite3.so",
    "linux-armel/native/libe_sqlite3.so",
    "linux-riscv64/native/libe_sqlite3.so",
    "linux-s390x/native/libe_sqlite3.so",
    "linux-ppc64le/native/libe_sqlite3.so",
    "linux-mips64/native/libe_sqlite3.so",
    # Linux musl (5)
    "linux-musl-x64/native/libe_sqlite3.so",
    "linux-musl-arm64/native/libe_sqlite3.so",
    "linux-musl-arm/native/libe_sqlite3.so",
    "linux-musl-riscv64/native/libe_sqlite3.so",
    "linux-musl-s390x/native/libe_sqlite3.so",
    # Android (4)
    "android-arm64/native/libe_sqlite3.so",
    "android-arm/native/libe_sqlite3.so",
    "android-x64/native/libe_sqlite3.so",
    "android-x86/native/libe_sqlite3.so",
    # macOS & MacCatalyst (4)
    "osx-x64/native/libe_sqlite3.dylib",
    "osx-arm64/native/libe_sqlite3.dylib",
    "maccatalyst-x64/native/libe_sqlite3.dylib",
    "maccatalyst-arm64/native/libe_sqlite3.dylib",
    # iOS (3)
    "ios-arm64/native/e_sqlite3.a",
    "iossimulator-arm64/native/e_sqlite3.a",
    "iossimulator-x64/native/e_sqlite3.a",
    # Browser WASM (4)
    "browser-wasm/nativeassets/net8.0/e_sqlite3.a",
    "browser-wasm/nativeassets/net9.0/e_sqlite3.a",
    "browser-wasm/nativeassets/net10.0/e_sqlite3.a",
    "browser-wasm/nativeassets/net11.0/e_sqlite3.a",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def sha3_256_file(path: Path) -> str:
    h = hashlib.sha3_256()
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


def resolve_commit_sha(cli_commit: str, repo_root: Path) -> str:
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
    if re.fullmatch(r"[0-9a-fA-F]{40}", candidate):
        return candidate.lower()
    return ""


def build_nuget_readme(src_readme: Path, pkg_version: str, sqlite_version: str) -> str:
    content = src_readme.read_text(encoding="utf-8")
    # Strip GitHub badge strip between <!-- badges:start --> and <!-- badges:end -->
    content = re.sub(
        r"\r?\n*<!--\s*badges:start\s*-->.*?<!--\s*badges:end\s*-->\r?\n*",
        "\n\n",
        content,
        flags=re.DOTALL,
    )
    content = re.sub(r"\n{3,}", "\n\n", content)
    pkg_lower = pkg_version.lower()
    content = content.replace(
        'Include="SQLite3.NativeAssets" Version="3.*"',
        f'Include="SQLite3.NativeAssets" Version="{pkg_version}"',
    )
    content = content.replace(
        "sqlite3.nativeassets/<version>/sqlite3.nativeassets.<version>.nupkg",
        f"sqlite3.nativeassets/{pkg_lower}/sqlite3.nativeassets.{pkg_lower}.nupkg",
    )
    content = content.replace(
        "SQLite3.NativeAssets.<version>.nupkg",
        f"SQLite3.NativeAssets.{pkg_version}.nupkg",
    )
    content = content.replace("--version <sqlite-version>", f"--version {sqlite_version}")
    content = content.replace("--version <version>", f"--version {pkg_version}")

    if "<version>" in content or "<sqlite-version>" in content:
        raise RuntimeError("Unreplaced <version> or <sqlite-version> placeholder remained in NuGet README.md")

    relative_links = re.findall(r"\[[^\]]+\]\((?!https?://|#)([^)]+)\)", content)
    if relative_links:
        raise RuntimeError(
            f"NuGet README.md contains relative links unsupported by NuGet.org: {relative_links}"
        )
    return content


def main() -> int:
    parser = argparse.ArgumentParser(description="Assemble and pack the NuGet package.")
    parser.add_argument("--package-id", default="SQLite3.NativeAssets")
    parser.add_argument("--sqlite-version", required=True, help="Upstream SQLite version, e.g. 3.55.0")
    parser.add_argument("--package-version", default="", help="NuGet version (defaults to --sqlite-version)")
    parser.add_argument("--commit", default="", help="Git commit SHA for repository provenance")
    parser.add_argument("--build-url", default="", help="CI run URL recorded in manifest.json")
    parser.add_argument(
        "--source-evidence",
        type=Path,
        default=None,
        help="JSON evidence record from verify_upstream_source.py (embedded in manifest.json)",
    )
    parser.add_argument(
        "--source-archive",
        type=Path,
        default=None,
        help="Verified upstream sqlite-amalgamation-*.zip to stage alongside release outputs",
    )
    parser.add_argument(
        "--reproducible",
        action="store_true",
        help="Record that every binary was reproduced bit-for-bit on an independent runner",
    )
    parser.add_argument("--artifacts", type=Path, required=True, help="Directory containing runtimes/")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for .nupkg")
    parser.add_argument("--staging", type=Path, default=Path("staging"), help="Staging directory")
    parser.add_argument("--require-all", action="store_true", help="Fail if any expected platform binary is missing")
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

    actual_rel_paths = {p.relative_to(runtimes_src).as_posix() for p in native_files}
    if args.require_all:
        missing = sorted(set(REQUIRED_NATIVE_FILES) - actual_rel_paths)
        if missing:
            raise RuntimeError(
                f"Missing {len(missing)} required native binaries: {', '.join(missing)}"
            )

    rids = sorted({p.relative_to(runtimes_src).parts[0] for p in native_files})

    # Prepare clean staging directory
    if args.staging.exists():
        shutil.rmtree(args.staging)
    args.staging.mkdir(parents=True, exist_ok=True)

    # Copy runtimes
    shutil.copytree(runtimes_src, args.staging / "runtimes")

    # Copy license & generate NuGet-tailored README (NuGet requires a file extension for license)
    shutil.copy2(repo_root / "LICENSE", args.staging / "LICENSE.txt")
    nuget_readme = build_nuget_readme(repo_root / "README.md", pkg_version, args.sqlite_version)
    (args.staging / "README.md").write_text(nuget_readme, encoding="utf-8")

    # Empty placeholder markers for net471 and netstandard2.0
    for tfm in ("net471", "netstandard2.0"):
        marker = args.staging / "lib" / tfm / "_._"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_bytes(b"")

    # Copy shared MSBuild targets & NuGet package icon
    pkg_templates = repo_root / "build" / "package"
    icon_src = pkg_templates / "icon.png"
    if not icon_src.is_file():
        raise RuntimeError(f"Package icon not found: {icon_src}")
    shutil.copy2(icon_src, args.staging / "icon.png")
    shutil.copytree(pkg_templates / "buildCommon", args.staging / "buildCommon")

    # Copy MSBuild targets symmetrically into BOTH build/ and buildTransitive/ for net471 and netstandard2.0
    for kind in ("build", "buildTransitive"):
        for tfm in ("net471", "netstandard2.0"):
            src_dir = pkg_templates / kind / tfm
            if not src_dir.is_dir():
                continue
            dst_dir = args.staging / kind / tfm
            dst_dir.mkdir(parents=True, exist_ok=True)
            for ext in (".props", ".targets"):
                src_file = src_dir / f"SQLite3.NativeAssets{ext}"
                if src_file.exists():
                    shutil.copy2(src_file, dst_dir / f"{pkg_id}{ext}")

    # Copy browser-wasm targets symmetrically into BOTH build/<tfm>/ and buildTransitive/<tfm>/
    # so direct PackageReference consumers are never shadowed by build/netstandard2.0/.
    wasm_root = args.staging / "runtimes" / "browser-wasm" / "nativeassets"
    if wasm_root.is_dir():
        for tfm_dir in sorted(p for p in wasm_root.iterdir() if p.is_dir()):
            tfm = tfm_dir.name
            for kind in ("build", "buildTransitive"):
                src_target = pkg_templates / kind / tfm / "SQLite3.NativeAssets.targets"
                if not src_target.exists():
                    src_target = pkg_templates / "buildTransitive" / tfm / "SQLite3.NativeAssets.targets"
                if src_target.exists():
                    dst_dir = args.staging / kind / tfm
                    dst_dir.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_target, dst_dir / f"{pkg_id}.targets")

    # Build explicit <file> entries to avoid wildcard path doubling across platforms/NuGet versions
    file_entries: list[str] = [
        '    <file src="LICENSE.txt" target="LICENSE.txt" />',
        '    <file src="README.md" target="README.md" />',
        '    <file src="icon.png" target="icon.png" />',
    ]
    for folder in ("lib", "build", "buildTransitive", "buildCommon", "runtimes"):
        root = args.staging / folder
        if not root.is_dir():
            continue
        for p in sorted(root.rglob("*")):
            if p.is_file():
                rel = p.relative_to(args.staging).as_posix()
                file_entries.append(f'    <file src="{rel}" target="{rel}" />')

    # Render repository element with optional commit SHA provenance
    commit_sha = resolve_commit_sha(args.commit, repo_root)
    if commit_sha:
        repo_xml = (
            '<repository type="git" url="https://github.com/DexterWoo/SQLite3.NativeAssets.git" '
            f'branch="main" commit="{commit_sha}" />'
        )
    else:
        repo_xml = (
            '<repository type="git" url="https://github.com/DexterWoo/SQLite3.NativeAssets.git" '
            'branch="main" />'
        )

    # Render final .nuspec from template
    nuspec_template = (pkg_templates / "SQLite3.NativeAssets.nuspec").read_text(encoding="utf-8")
    nuspec_rendered = (
        nuspec_template.replace("$id$", pkg_id)
        .replace("$version$", pkg_version)
        .replace("$sqliteVersion$", args.sqlite_version)
        .replace("$repository$", repo_xml)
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
    native_entries = [
        {
            "path": p.relative_to(args.staging).as_posix(),
            "size": p.stat().st_size,
            "sha256": sha256_file(p),
        }
        for p in sorted((args.staging / "runtimes").rglob("*"))
        if p.is_file()
    ]
    buildinfo_dir = args.artifacts / "buildinfo"
    toolchains = {
        p.stem: json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(buildinfo_dir.glob("*.json"))
    } if buildinfo_dir.is_dir() else {}
    source_evidence = (
        json.loads(args.source_evidence.read_text(encoding="utf-8"))
        if args.source_evidence and args.source_evidence.is_file()
        else {}
    )
    build_url = args.build_url.strip() or next(
        (tc.get("buildUrl", "") for tc in toolchains.values() if tc.get("buildUrl")), ""
    )

    source_archive_entry: dict | None = None
    if args.source_archive:
        if not args.source_archive.is_file():
            raise RuntimeError(f"Source archive not found: {args.source_archive}")
        staged_src_zip = args.output / args.source_archive.name
        if args.source_archive.resolve() != staged_src_zip.resolve():
            shutil.copy2(args.source_archive, staged_src_zip)
        src_sha3 = sha3_256_file(staged_src_zip)
        expected_sha3 = str(source_evidence.get("sha3_256", "")).strip().lower()
        if expected_sha3 and src_sha3 != expected_sha3:
            raise RuntimeError(
                f"Source archive SHA3-256 mismatch vs source evidence: expected {expected_sha3}, got {src_sha3}"
            )
        source_archive_entry = {
            "name": staged_src_zip.name,
            "size": staged_src_zip.stat().st_size,
            "sha256": sha256_file(staged_src_zip),
            "sha3_256": src_sha3,
        }

    manifest: dict = {
        "packageId": pkg_id,
        "packageVersion": pkg_version,
        "sqliteVersion": args.sqlite_version,
        "commit": commit_sha,
        "buildUrl": build_url,
        "reproducible": bool(args.reproducible),
        "source": source_evidence,
        "rids": rids,
        "files": native_entries,
        "nupkg": {
            "name": nupkg.name,
            "size": nupkg.stat().st_size,
            "sha256": sha256_file(nupkg),
        },
        "toolchains": toolchains,
    }
    if source_archive_entry is not None:
        manifest["sourceArchive"] = source_archive_entry

    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    sums = [f"{manifest['nupkg']['sha256']}  {nupkg.name}"]
    if source_archive_entry is not None:
        sums.append(f"{source_archive_entry['sha256']}  {source_archive_entry['name']}")
    sums += [f"{e['sha256']}  {e['path']}" for e in native_entries]
    (args.output / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")

    print(
        f"[ok] Packed {nupkg} ({nupkg.stat().st_size:,} bytes) with "
        f"{len(actual_rel_paths)} native binaries across {len(rids)} RIDs."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
