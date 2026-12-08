#!/usr/bin/env python3
"""Compile SQLite amalgamation into browser-wasm static archives (.a) using .NET's Emscripten workload pack."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from build_metadata import (
    deterministic_env,
    resolve_build_url,
    resolve_short_commit,
    tool_version,
    write_buildinfo,
    write_wasm_provenance_c,
)
from sqlite_upstream import (
    download_amalgamation_info,
    get_latest_version,
    load_common_flags,
)


def _dotnet_roots() -> list[Path]:
    roots: list[Path] = []
    for var in ("DOTNET_ROOT", "DOTNET_ROOT_X64", "DOTNET_ROOT_ARM64"):
        val = os.environ.get(var)
        if val:
            roots.append(Path(val))
    dotnet_exe = shutil.which("dotnet")
    if dotnet_exe:
        roots.append(Path(dotnet_exe).resolve().parent)
    roots.extend([Path("/usr/share/dotnet"), Path("/usr/local/share/dotnet"), Path.home() / ".dotnet"])
    seen: set[Path] = set()
    unique: list[Path] = []
    for r in roots:
        if r.is_dir() and r not in seen:
            seen.add(r)
            unique.append(r)
    return unique


def _find_bundled_node(packs_root: Path, major: str) -> str:
    for node_pack in sorted(packs_root.glob("Microsoft.NET.Runtime.Emscripten.*.Node.*"), reverse=True):
        for ver_dir in sorted((p for p in node_pack.iterdir() if p.is_dir()), reverse=True):
            if not ver_dir.name.startswith(f"{major}."):
                continue
            for cand in ver_dir.rglob("node"):
                if cand.is_file() and os.access(cand, os.X_OK):
                    return cand.as_posix()
            for cand in ver_dir.rglob("node.exe"):
                if cand.is_file():
                    return cand.as_posix()
    sys_node = shutil.which("node")
    if sys_node:
        return Path(sys_node).as_posix()
    raise RuntimeError("Node.js executable not found in Emscripten workload pack or PATH")


def resolve_emscripten_tools(tfm: str, work_dir: Path) -> tuple[Path, Path, dict[str, str], str]:
    m = re.match(r"^net(\d+)\.\d+$", tfm.strip())
    if not m:
        raise ValueError(f"Expected TFM like net8.0 / net9.0 / net10.0, got '{tfm}'")
    major = m.group(1)

    sdk_dir: Path | None = None
    packs_root_used: Path | None = None
    pack_version = ""

    for root in _dotnet_roots():
        packs = root / "packs"
        if not packs.is_dir():
            continue
        for pack in sorted(packs.glob("Microsoft.NET.Runtime.Emscripten.*.Sdk.*"), reverse=True):
            for ver_dir in sorted((p for p in pack.iterdir() if p.is_dir()), reverse=True):
                if ver_dir.name.startswith(f"{major}.") and (ver_dir / "tools" / "emscripten").is_dir():
                    sdk_dir = ver_dir / "tools"
                    packs_root_used = packs
                    pack_version = f"{pack.name}/{ver_dir.name}"
                    break
            if sdk_dir:
                break
        if sdk_dir:
            break

    if not sdk_dir or not packs_root_used or not pack_version:
        raise RuntimeError(
            f"Could not find Microsoft.NET.Runtime.Emscripten.*.Sdk pack matching .NET {major}.x for {tfm}. "
            f"Pin global.json to .NET {major}.x and run 'dotnet workload install wasm-tools' first."
        )

    em_dir = sdk_dir / "emscripten"
    emcc = em_dir / "emcc"
    emar = em_dir / "emar"
    if not emcc.exists():
        raise RuntimeError(f"emcc not found at {emcc}")

    llvm_bin = sdk_dir / "bin"
    binaryen_root = sdk_dir
    if (sdk_dir / "binaryen").is_dir():
        binaryen_root = sdk_dir / "binaryen"

    node_exe = _find_bundled_node(packs_root_used, major)

    em_cache = (work_dir / f"em-cache-{tfm}").resolve()
    em_cache.mkdir(parents=True, exist_ok=True)
    em_config = (work_dir / f"emscripten-{tfm}.cfg").resolve()
    em_config.write_text(
        "\n".join(
            [
                f"EMSCRIPTEN_ROOT = '{em_dir.as_posix()}'",
                f"LLVM_ROOT = '{llvm_bin.as_posix()}'",
                f"BINARYEN_ROOT = '{binaryen_root.as_posix()}'",
                f"NODE_JS = '{node_exe}'",
                f"CACHE = '{em_cache.as_posix()}'",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    env = deterministic_env()
    env["EM_CONFIG"] = str(em_config)
    env["EM_CACHE"] = str(em_cache)
    print(f"[info] Using Emscripten pack {pack_version} at {em_dir}")
    return emcc, emar, env, pack_version


def main() -> int:
    parser = argparse.ArgumentParser(description="Build browser-wasm e_sqlite3.a via .NET Emscripten pack.")
    parser.add_argument("--version", default="", help="SQLite version (default: latest)")
    parser.add_argument("--package-version", default="", help="NuGet package version (defaults to --version)")
    parser.add_argument("--tfm", required=True, help="Target framework, e.g. net8.0, net9.0, net10.0, net11.0")
    parser.add_argument("--commit", default="", help="Git commit SHA recorded in provenance and build info")
    parser.add_argument("--build-url", default="", help="CI run URL recorded in build info")
    parser.add_argument("--source-archive", type=Path, default=None, help="Pre-verified SQLite amalgamation .zip")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for runtimes/")
    parser.add_argument("--work-dir", type=Path, default=Path("work"), help="Working directory")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    version = args.version or get_latest_version()
    package_version = args.package_version or version
    commit = resolve_short_commit(args.commit, repo_root)
    build_url = resolve_build_url(args.build_url)
    source = download_amalgamation_info(version, args.work_dir, archive_path=args.source_archive)
    sqlite3_c = source.sqlite3_c

    common_flags = [
        f for f in load_common_flags(repo_root) if not f.startswith("-DSQLITE_THREADSAFE=")
    ]
    prefix_map = f"-ffile-prefix-map={args.work_dir.resolve()}=."
    wasm_flags = [
        *common_flags,
        "-DSQLITE_THREADSAFE=0",
        "-DSQLITE_OMIT_LOAD_EXTENSION=1",
        prefix_map,
    ]

    emcc, emar, env, pack_version = resolve_emscripten_tools(args.tfm, args.work_dir)

    obj_dir = args.work_dir / "obj" / f"browser-wasm-{args.tfm}"
    obj_dir.mkdir(parents=True, exist_ok=True)
    obj_file = obj_dir / "sqlite3.o"
    prov_obj = obj_dir / "provenance.o"

    provenance_c = write_wasm_provenance_c(
        args.work_dir / "provenance" / f"browser-wasm-{args.tfm}" / "provenance.c",
        sqlite_version=version,
        package_version=package_version,
        commit=commit,
        rid=f"browser-wasm/{args.tfm}",
        source_url=source.url,
        build_url=build_url,
        source_sha3_256=source.sha3_256,
    )

    out_dir = args.output / "runtimes" / "browser-wasm" / "nativeassets" / args.tfm
    out_dir.mkdir(parents=True, exist_ok=True)
    out_a = out_dir / "e_sqlite3.a"
    if out_a.exists():
        out_a.unlink()

    print(f"[build] browser-wasm ({args.tfm})")
    subprocess.run(
        [str(emcc), "-c", *wasm_flags, str(sqlite3_c), "-o", str(obj_file)],
        check=True,
        env=env,
    )
    subprocess.run(
        [str(emcc), "-c", "-O2", prefix_map, str(provenance_c), "-o", str(prov_obj)],
        check=True,
        env=env,
    )
    # Pass 'rcsD' explicitly to enforce deterministic zeroed mtime/uid/gid headers in llvm-ar.
    subprocess.run(
        [str(emar), "rcsD", str(out_a), str(obj_file), str(prov_obj)],
        check=True,
        env=env,
    )

    if out_a.read_bytes()[:8] != b"!<arch>\n":
        raise RuntimeError(f"{out_a} is not a valid static archive (.a)")
    print(f"[ok] browser-wasm/{args.tfm} -> {out_a} ({out_a.stat().st_size:,} bytes)")

    write_buildinfo(
        args.output,
        f"wasm-{args.tfm}",
        source=source.to_dict(),
        toolchain={
            "compiler": "Emscripten (.NET wasm-tools)",
            "emscriptenPack": pack_version,
            "emcc": tool_version([str(emcc), "--version"], env),
            "dotnet": tool_version(["dotnet", "--version"]),
            "flags": wasm_flags[:-1],
        },
        build_url=build_url,
        commit=commit,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
