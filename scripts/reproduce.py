#!/usr/bin/env python3
"""Reproducible-build checks for SQLite3.NativeAssets native binaries.

compare  Compare two independently built runtimes/ trees byte-for-byte (used by CI, which
         rebuilds every platform on a second, fresh runner).
release  Rebuild one platform of a published release on this machine and compare the result
         with the SHA-256 values recorded in that release's attested manifest.json.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

REPO = "DexterWoo/SQLite3.NativeAssets"
RELEASE_ASSET_URL = "https://github.com/{repo}/releases/download/v{version}/{name}"
USER_AGENT = "SQLite3.NativeAssets-Reproduce/1.0"
SCRIPTS = Path(__file__).resolve().parent

# platform -> (build script, rid prefixes it produces)
PLATFORMS: dict[str, tuple[str, tuple[str, ...]]] = {
    "windows": ("build_windows.py", ("win-",)),
    "linux": ("build_linux.py", ("linux-",)),
    "android": ("build_android.py", ("android-",)),
    "apple": ("build_apple.py", ("osx-", "maccatalyst-", "ios-", "iossimulator-")),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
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


def local_head(repo_root: Path) -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo_root, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def cmd_release(args: argparse.Namespace) -> int:
    manifest = (
        json.loads(args.manifest.read_text(encoding="utf-8"))
        if args.manifest
        else download_json(RELEASE_ASSET_URL.format(repo=REPO, version=args.version, name="manifest.json"))
    )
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

    recorded = manifest.get("toolchains", {}).get(args.platform)
    if recorded:
        print(f"[info] Release toolchain for {args.platform}: {json.dumps(recorded.get('toolchain', {}), indent=2)}")
        print(f"[info] Release runner: {json.dumps(recorded.get('runner', {}))}")
    print(f"[info] Local host: {platform.platform()}")

    reference = {
        f["path"].removeprefix("runtimes/"): f["sha256"]
        for f in manifest["files"]
        if f["path"].removeprefix("runtimes/").startswith(prefixes)
    }

    with tempfile.TemporaryDirectory(prefix="sqlite_reproduce_") as tmp:
        out = Path(tmp) / "out"
        cmd = [
            sys.executable,
            str(SCRIPTS / script),
            "--version", manifest["sqliteVersion"],
            "--package-version", manifest["packageVersion"],
            "--commit", manifest.get("commit", ""),
            "--build-url", manifest.get("buildUrl", ""),
            "--work-dir", str(Path(tmp) / "work"),
            "--output", str(out),
        ]
        print(f"[run] {' '.join(cmd)}", flush=True)
        subprocess.run(cmd, check=True)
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
    p_rel.add_argument("--version", default="", help="Release version, e.g. 3.55.1 (downloads manifest.json)")
    p_rel.add_argument("--manifest", type=Path, default=None, help="Use a local manifest.json instead")
    p_rel.add_argument("--platform", choices=sorted(PLATFORMS), required=True)
    p_rel.add_argument("--allow-commit-mismatch", action="store_true", help="Rebuild even if HEAD != release commit")
    p_rel.set_defaults(func=cmd_release)

    args = parser.parse_args()
    if args.cmd == "release" and not (args.version or args.manifest):
        parser.error("release requires --version or --manifest")
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
