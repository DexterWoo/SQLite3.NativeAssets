#!/usr/bin/env python3
"""Reproducible-build checks for SQLite3.NativeAssets native binaries.

compare  Compare two independently built runtimes/ trees byte-for-byte (used by CI, which
         rebuilds every platform on a second, fresh runner).
release  Rebuild one platform of a published release on this machine (using the attested
         sqlite-amalgamation-*.zip archived in the GitHub Release when present) and compare
         the result with the SHA-256 values recorded in that release's attested manifest.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

REPO = "DexterWoo/SQLite3.NativeAssets"
RELEASE_ASSET_URL = "https://github.com/{repo}/releases/download/v{version}/{name}"
USER_AGENT = "SQLite3.NativeAssets-Reproduce/1.1"
SCRIPTS = Path(__file__).resolve().parent

# platform -> (build script, rid prefixes it produces)
PLATFORMS: dict[str, tuple[str, tuple[str, ...]]] = {
    "windows": ("build_windows.py", ("win-",)),
    "linux": ("build_linux.py", ("linux-",)),
    "android": ("build_android.py", ("android-",)),
    "apple": ("build_apple.py", ("osx-", "maccatalyst-", "ios-", "iossimulator-")),
    "wasm": ("build_wasm.py", ("browser-wasm/",)),
}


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


def hash_tree(runtimes_dir: Path) -> dict[str, str]:
    return {
        p.relative_to(runtimes_dir).as_posix(): sha256_file(p)
        for p in sorted(runtimes_dir.rglob("*"))
        if p.is_file()
    }


def report(reference: dict[str, str], candidate: dict[str, str], ref_label: str, cand_label: str) -> int:
    paths = sorted(set(reference) | set(candidate))
    failures = 0
    for rel in paths:
        a, b = reference.get(rel), candidate.get(rel)
        if a and b and a == b:
            print(f"[match]    {rel}  {a}")
        else:
            failures += 1
            print(f"[MISMATCH] {rel}\n           {ref_label}: {a or '<missing>'}\n           {cand_label}: {b or '<missing>'}")
    print(f"\n{len(paths) - failures}/{len(paths)} binaries reproduced bit-for-bit.")
    return 1 if failures or not paths else 0


def cmd_compare(args: argparse.Namespace) -> int:
    reference = hash_tree(args.reference / "runtimes")
    candidate = hash_tree(args.candidate / "runtimes")
    return report(reference, candidate, "build  ", "rebuild")


def download_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_file(url: str, dest: Path) -> Path:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out)
    return dest


def local_head(repo_root: Path) -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo_root, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def _prepare_release_source_archive(
    manifest: dict,
    version: str,
    explicit_archive: Path | None,
    tmp_dir: Path,
) -> Path | None:
    source_meta = manifest.get("source") or {}
    archive_meta = manifest.get("sourceArchive") or {}
    expected_sha3 = str(source_meta.get("sha3_256", "")).strip().lower()
    expected_sha256 = str(archive_meta.get("sha256", "") or source_meta.get("sha256", "")).strip().lower()

    archive_file: Path | None = None
    if explicit_archive is not None:
        if not explicit_archive.is_file():
            raise RuntimeError(f"Provided --source-archive not found: {explicit_archive}")
        archive_file = explicit_archive
    elif archive_meta.get("name") and version:
        asset_name = archive_meta["name"]
        url = RELEASE_ASSET_URL.format(repo=REPO, version=version, name=asset_name)
        dest = tmp_dir / asset_name
        try:
            print(f"[download] Release source archive: {url}", flush=True)
            archive_file = download_file(url, dest)
        except urllib.error.HTTPError as exc:
            print(f"[warn] Could not fetch release source archive ({exc}); falling back to sqlite.org", flush=True)

    if archive_file is not None:
        if expected_sha256 and sha256_file(archive_file) != expected_sha256:
            raise RuntimeError(f"Source archive SHA-256 mismatch for {archive_file}")
        if expected_sha3 and sha3_256_file(archive_file) != expected_sha3:
            raise RuntimeError(f"Source archive SHA3-256 mismatch for {archive_file}")
    return archive_file


def cmd_release(args: argparse.Namespace) -> int:
    manifest = (
        json.loads(args.manifest.read_text(encoding="utf-8"))
        if args.manifest
        else download_json(RELEASE_ASSET_URL.format(repo=REPO, version=args.version, name="manifest.json"))
    )
    release_ver = args.version or manifest.get("packageVersion", "")
    script, prefixes = PLATFORMS[args.platform]
    repo_root = SCRIPTS.parent

    head = local_head(repo_root)
    if manifest.get("commit") and head and head != manifest["commit"]:
        print(
            f"[warn] Local checkout is {head[:12]}, release was built from {manifest['commit'][:12]}.\n"
            f"       Run: git checkout {manifest['commit']}",
            file=sys.stderr,
        )
        if not args.allow_commit_mismatch:
            return 2

    toolchains = manifest.get("toolchains", {})
    if args.platform == "wasm":
        for k, v in sorted(toolchains.items()):
            if k.startswith("wasm-"):
                print(f"[info] Release toolchain for {k}: {json.dumps(v.get('toolchain', {}), indent=2)}")
    elif recorded := toolchains.get(args.platform):
        print(f"[info] Release toolchain for {args.platform}: {json.dumps(recorded.get('toolchain', {}), indent=2)}")
        print(f"[info] Release runner: {json.dumps(recorded.get('runner', {}))}")
    print(f"[info] Local host: {platform.platform()}")

    reference = {
        f["path"].removeprefix("runtimes/"): f["sha256"]
        for f in manifest["files"]
        if f["path"].removeprefix("runtimes/").startswith(prefixes)
    }

    # Propagate verified source expectations into child environment so historical releases
    # no longer listed on sqlite.org/download.html always have an authoritative SHA3-256 & URL.
    source_meta = manifest.get("source") or {}
    child_env = os.environ.copy()
    if source_meta.get("sha3_256"):
        child_env["SQLITE_EXPECTED_SHA3_256"] = str(source_meta["sha3_256"])
    if source_meta.get("sourceId"):
        child_env["SQLITE_EXPECTED_SOURCE_ID"] = str(source_meta["sourceId"])
    if source_meta.get("url"):
        child_env["SQLITE_EXPECTED_URL"] = str(source_meta["url"])

    with tempfile.TemporaryDirectory(prefix="sqlite_reproduce_") as tmp_str:
        tmp = Path(tmp_str)
        out = tmp / "out"
        archive_file = _prepare_release_source_archive(manifest, release_ver, args.source_archive, tmp)
        if archive_file is not None:
            child_env["SQLITE_SOURCE_ARCHIVE"] = str(archive_file)

        if args.platform == "wasm":
            all_wasm_tfms = sorted(
                {
                    rel.split("/")[2]
                    for rel in reference
                    if rel.startswith("browser-wasm/nativeassets/") and len(rel.split("/")) >= 4
                }
            )
            target_tfms = [args.tfm] if args.tfm else all_wasm_tfms
            if args.tfm:
                reference = {
                    k: v for k, v in reference.items() if k.startswith(f"browser-wasm/nativeassets/{args.tfm}/")
                }
            for tfm in target_tfms:
                cmd = [
                    sys.executable,
                    str(SCRIPTS / script),
                    "--version", manifest["sqliteVersion"],
                    "--package-version", manifest["packageVersion"],
                    "--tfm", tfm,
                    "--commit", manifest.get("commit", ""),
                    "--build-url", manifest.get("buildUrl", ""),
                    "--work-dir", str(tmp / f"work-{tfm}"),
                    "--output", str(out),
                ]
                if archive_file is not None:
                    cmd.extend(["--source-archive", str(archive_file)])
                print(f"[run] {' '.join(cmd)}", flush=True)
                subprocess.run(cmd, check=True, env=child_env)
        else:
            cmd = [
                sys.executable,
                str(SCRIPTS / script),
                "--version", manifest["sqliteVersion"],
                "--package-version", manifest["packageVersion"],
                "--commit", manifest.get("commit", ""),
                "--build-url", manifest.get("buildUrl", ""),
                "--work-dir", str(tmp / "work"),
                "--output", str(out),
            ]
            if archive_file is not None:
                cmd.extend(["--source-archive", str(archive_file)])
            print(f"[run] {' '.join(cmd)}", flush=True)
            subprocess.run(cmd, check=True, env=child_env)

        candidate = hash_tree(out / "runtimes")

    return report(reference, candidate, "release", "local  ")


def main() -> int:
    parser = argparse.ArgumentParser(description="Reproducible-build checks for SQLite3.NativeAssets.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cmp = sub.add_parser("compare", help="Compare two artifact trees (each containing runtimes/)")
    p_cmp.add_argument("reference", type=Path)
    p_cmp.add_argument("candidate", type=Path)
    p_cmp.set_defaults(func=cmd_compare)

    p_rel = sub.add_parser("release", help="Rebuild a published release platform locally and compare")
    p_rel.add_argument("--version", default="", help="Release version, e.g. 3.55.0.1 (downloads manifest.json)")
    p_rel.add_argument("--manifest", type=Path, default=None, help="Use a local manifest.json instead")
    p_rel.add_argument("--source-archive", type=Path, default=None, help="Use a local sqlite-amalgamation-*.zip")
    p_rel.add_argument("--platform", choices=sorted(PLATFORMS), required=True)
    p_rel.add_argument("--tfm", default="", help="Optional single TFM filter for --platform wasm (e.g. net8.0)")
    p_rel.add_argument("--allow-commit-mismatch", action="store_true", help="Rebuild even if HEAD != release commit")
    p_rel.set_defaults(func=cmd_release)

    args = parser.parse_args()
    if args.cmd == "release" and not (args.version or args.manifest):
        parser.error("release requires --version or --manifest")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
