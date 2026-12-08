#!/usr/bin/env python3
"""Build SQLite amalgamation into browser-wasm e_sqlite3.a using the .NET wasm-tools Emscripten pack."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from build_metadata import deterministic_env, resolve_build_url, resolve_short_commit, tool_version, write_buildinfo
from sqlite_upstream import (
    download_amalgamation_info,
    get_latest_version,
    load_common_flags,
)


def find_dotnet_packs_roots() -> list[Path]:
    roots: list[Path] = []
    dotnet_root = os.environ.get("DOTNET_ROOT")
    if dotnet_root:
        roots.append(Path(dotnet_root) / "packs")
    dotnet_exe = shutil.which("dotnet")
    if dotnet_exe:
        roots.append(Path(dotnet_exe).resolve().parent / "packs")
    roots.extend(
        [
            Path.home() / ".dotnet" / "packs",
            Path("/usr/share/dotnet/packs"),
            Path("/usr/local/share/dotnet/packs"),
        ]
    )
    seen: set[Path] = set()
    unique: list[Path] = []
    for r in roots:
        if r.is_dir():
            resolved = r.resolve()
            if resolved not in seen:
                seen.add(resolved)
                unique.append(resolved)
    return unique


def _find_bundled_node(packs_root: Path, major: str) -> str:
    node_packs = sorted(packs_root.glob("Microsoft.NET.Runtime.Emscripten.*.Node.*"), reverse=True)
    # Prefer Node bundled for the matching .NET major version, then any bundled Node, then PATH.
    for prefer_matching in (True, False):
        for node_pack in node_packs:
            for vdir in sorted([p for p in node_pack.iterdir() if p.is_dir()], key=lambda p: p.name, reverse=True):
                if prefer_matching and not vdir.name.startswith(f"{major}."):
                    continue
                for candidate in vdir.rglob("node"):
                    if candidate.is_file() and os.access(candidate, os.X_OK):
                        return str(candidate)
    return shutil.which("node") or ""


def resolve_emscripten_tools(tfm: str, work_dir: Path) -> tuple[Path, Path, dict[str, str], str]:
    major = tfm.replace("net", "").split(".")[0]
    sdk_dir: Path | None = None
    pack_version: str | None = None
    packs_root_used: Path | None = None

    for packs_root in find_dotnet_packs_roots():
        for pack in sorted(packs_root.glob("Microsoft.NET.Runtime.Emscripten.*.Sdk.*"), reverse=True):
            ver_dirs = sorted(
                [p for p in pack.iterdir() if p.is_dir() and p.name.startswith(f"{major}.")],
                key=lambda p: p.name,
                reverse=True,
            )
            for vdir in ver_dirs:
                candidate = vdir / "tools"
                if (candidate / "emscripten" / "emcc").exists() or (candidate / "emscripten" / "emcc.py").exists():
                    sdk_dir = candidate
                    pack_version = vdir.name
                    packs_root_used = packs_root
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
    parser.add_argument("--tfm", required=True, help="Target framework, e.g. net8.0, net9.0, net10.0")
    parser.add_argument("--commit", default="", help="Git commit SHA recorded in build info")
    parser.add_argument("--build-url", default="", help="CI run URL recorded in build info")
    parser.add_argument("--output", type=Path, required=True, help="Output directory for runtimes/")
    parser.add_argument("--work-dir", type=Path, default=Path("work"), help="Working directory")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    version = args.version or get_latest_version()
    source = download_amalgamation_info(version, args.work_dir)
    sqlite3_c = source.sqlite3_c

    common_flags = [
        f for f in load_common_flags(repo_root) if not f.startswith("-DSQLITE_THREADSAFE=")
    ]
    wasm_flags = [
        *common_flags,
        "-DSQLITE_THREADSAFE=0",
        "-DSQLITE_OMIT_LOAD_EXTENSION=1",
        f"-ffile-prefix-map={args.work_dir.resolve()}=.",
    ]

    emcc, emar, env, pack_version = resolve_emscripten_tools(args.tfm, args.work_dir)

    obj_dir = args.work_dir / "obj" / f"browser-wasm-{args.tfm}"
    obj_dir.mkdir(parents=True, exist_ok=True)
    obj_file = obj_dir / "sqlite3.o"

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
        [str(emar), "rcs", str(out_a), str(obj_file)],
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
        build_url=args.build_url,
        commit=resolve_short_commit(args.commit, repo_root),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
