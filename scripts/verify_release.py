#!/usr/bin/env python3
"""Independently verify a published SQLite3.NativeAssets release end-to-end.

Checks (each backed by a different party):
  attestation   GitHub-issued SLSA provenance, logged in the public Sigstore Rekor transparency log,
                binding the .nupkg, manifest.json, archived sqlite-amalgamation-*.zip, and native
                binaries to this repository's build-and-release workflow
  manifest      every native binary inside the release .nupkg matches the attested manifest.json
  nuget.org     the package served by NuGet.org is identical to the attested release (only the
                NuGet repository signature file is added) and its signature is valid
  upstream      the archived amalgamation .zip hashes to the expected SHA3-256 / SHA-256, contains
                the exact SQLITE_SOURCE_ID check-in, and matches sqlite.org Fossil, the official
                github.com/sqlite/sqlite mirror, and build/sqlite-source-lock.json (when pinned)
  local copy    optional: a .nupkg from your own NuGet cache matches the attested release
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

REPO = "DexterWoo/SQLite3.NativeAssets"
SIGNER_WORKFLOW = f"{REPO}/.github/workflows/build-and-release.yml"
PACKAGE_ID = "SQLite3.NativeAssets"
RELEASE_URL = "https://github.com/{repo}/releases/download/v{version}/{name}"
NUGET_URL = "https://api.nuget.org/v3-flatcontainer/{id}/{version}/{id}.{version}.nupkg"
NUGET_SIGNATURE = ".signature.p7s"
USER_AGENT = "SQLite3.NativeAssets-VerifyRelease/1.1"

PASS, FAIL, WARN, SKIP = "PASS", "FAIL", "WARN", "SKIP"


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(self, status: str, check: str, detail: str) -> None:
        self.rows.append((status, check, detail))
        print(f"[{status}] {check}: {detail}", flush=True)

    @property
    def failed(self) -> bool:
        return any(status == FAIL for status, _, _ in self.rows)

    def summary(self) -> None:
        print("\n" + "=" * 78)
        for status, check, detail in self.rows:
            print(f"  {status:<4}  {check:<34} {detail}")
        print("=" * 78)
        print("RESULT:", "FAILED" if self.failed else "VERIFIED")


def download(url: str, dest: Path) -> Path:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out)
    return dest


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha3_256_bytes(data: bytes) -> str:
    return hashlib.sha3_256(data).hexdigest()


def zip_entry_hashes(nupkg: Path) -> dict[str, str]:
    with zipfile.ZipFile(nupkg) as zf:
        return {i.filename: sha256_bytes(zf.read(i)) for i in zf.infolist() if not i.is_dir()}


def gh_attestation(path: Path) -> tuple[bool, str]:
    cmd = [
        "gh", "attestation", "verify", str(path),
        "--repo", REPO,
        "--signer-workflow", SIGNER_WORKFLOW,
        "--format", "json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        return False, (proc.stderr or proc.stdout).strip().splitlines()[-1] if (proc.stderr or proc.stdout) else "failed"
    try:
        result = json.loads(proc.stdout)[0]["verificationResult"]
        run = result["statement"]["predicate"]["runDetails"]["metadata"]["invocationId"]
        tlog = next((t["uri"] for t in result.get("verifiedTimestamps", []) if t.get("type") == "Tlog"), "")
        return True, f"run {run}; transparency log {tlog or 'n/a'}"
    except (KeyError, IndexError, ValueError):
        return True, "verified"


def check_attestations(
    report: Report,
    nupkg: Path,
    manifest_path: Path,
    source_zip: Path | None,
    all_files: bool,
    tmp: Path,
) -> None:
    if not shutil.which("gh"):
        report.add(
            FAIL,
            "attestation",
            "GitHub CLI 'gh' not found (https://cli.github.com) — install 'gh' or pass --skip-attestation explicitly",
        )
        return
    ok, detail = gh_attestation(nupkg)
    report.add(PASS if ok else FAIL, "attestation: .nupkg", detail)

    ok, detail = gh_attestation(manifest_path)
    report.add(PASS if ok else FAIL, "attestation: manifest.json", detail if ok else f"untrusted manifest ({detail})")

    if source_zip is not None and source_zip.is_file():
        ok, detail = gh_attestation(source_zip)
        report.add(PASS if ok else FAIL, "attestation: source archive", detail)

    if all_files:
        extract = tmp / "attest-runtimes"
        with zipfile.ZipFile(nupkg) as zf:
            members = [m for m in zf.namelist() if m.startswith("runtimes/") and not m.endswith("/")]
            zf.extractall(extract, members)
        failures = [m for m in members if not gh_attestation(extract / m)[0]]
        report.add(
            FAIL if failures else PASS,
            "attestation: each native binary",
            f"{len(members) - len(failures)}/{len(members)} verified" + (f"; failed: {failures}" if failures else ""),
        )


def check_manifest(report: Report, nupkg: Path, manifest: dict) -> None:
    actual = sha256_bytes(nupkg.read_bytes())
    report.add(
        PASS if actual == manifest["nupkg"]["sha256"] else FAIL,
        "manifest: .nupkg SHA-256",
        actual,
    )
    entries = zip_entry_hashes(nupkg)
    bad = [f["path"] for f in manifest["files"] if entries.get(f["path"]) != f["sha256"]]
    report.add(
        FAIL if bad else PASS,
        "manifest: native binaries",
        f"{len(manifest['files']) - len(bad)}/{len(manifest['files'])} match" + (f"; mismatched: {bad}" if bad else ""),
    )


def compare_packages(report: Report, label: str, candidate: Path, release_nupkg: Path) -> None:
    ref = zip_entry_hashes(release_nupkg)
    got = zip_entry_hashes(candidate)
    has_sig = NUGET_SIGNATURE in got
    got.pop(NUGET_SIGNATURE, None)
    differing = sorted(k for k in set(ref) | set(got) if ref.get(k) != got.get(k))
    report.add(
        FAIL if differing else PASS,
        f"{label}: content",
        f"{len(ref)} entries identical to attested release"
        + (" (+ NuGet repository signature)" if has_sig else "")
        + (f"; differing: {differing}" if differing else ""),
    )
    if has_sig and shutil.which("dotnet"):
        proc = subprocess.run(
            ["dotnet", "nuget", "verify", str(candidate), "--all"], capture_output=True, text=True, check=False
        )
        report.add(
            PASS if proc.returncode == 0 else FAIL,
            f"{label}: NuGet signature",
            "repository signature valid (dotnet nuget verify)" if proc.returncode == 0 else proc.stdout.strip()[-300:],
        )


def check_upstream(report: Report, manifest: dict, source_zip: Path | None, tmp: Path) -> None:
    source = manifest.get("source") or {}
    checkin = str(source.get("checkin", "")).strip()
    expected_sha3 = str(source.get("sha3_256", "")).strip().lower()
    if not checkin or not expected_sha3:
        report.add(WARN, "upstream", "release predates full source evidence in manifest.json")
        return

    from sqlite_upstream import (  # noqa: PLC0415
        checkin_from_source_id,
        fetch_download_products,
        find_product,
        load_source_lock,
        parse_source_id,
        safe_extract_zip,
    )
    from verify_upstream_source import fossil_checkin, github_mirror_checkin  # noqa: PLC0415

    version = manifest["sqliteVersion"]
    for label, fetch in (("sqlite.org Fossil", fossil_checkin), ("github.com/sqlite/sqlite", github_mirror_checkin)):
        try:
            value = fetch(version)
        except Exception as exc:
            report.add(WARN, f"upstream: {label}", f"unreachable ({exc})")
            continue
        report.add(PASS if value == checkin else FAIL, f"upstream: {label}", value)

    # Verify SHA3-256 against committed lockfile (if pinned) and live sqlite.org download.html (if current)
    lock = load_source_lock().get(version, {})
    if lock.get("sha3_256"):
        lock_sha3 = str(lock["sha3_256"]).lower()
        report.add(
            PASS if lock_sha3 == expected_sha3 else FAIL,
            "upstream: lockfile SHA3-256",
            lock_sha3,
        )

    try:
        live_entry = find_product("sqlite-amalgamation", version, ".zip", products=fetch_download_products())
        if live_entry.sha3_256:
            report.add(
                PASS if live_entry.sha3_256.lower() == expected_sha3 else FAIL,
                "upstream: sqlite.org SHA3-256",
                live_entry.sha3_256.lower(),
            )
    except Exception:
        pass  # Historical version no longer on download.html; verified via lockfile / release archive below.

    # Cryptographically verify the archived amalgamation .zip attached to the GitHub Release
    if source_zip is not None and source_zip.is_file():
        archive_meta = manifest.get("sourceArchive") or {}
        raw = source_zip.read_bytes()
        actual_sha256 = sha256_bytes(raw)
        actual_sha3 = sha3_256_bytes(raw)
        expected_sha256 = str(archive_meta.get("sha256", "")).lower()
        sha_ok = (actual_sha3 == expected_sha3) and (not expected_sha256 or actual_sha256 == expected_sha256)
        report.add(
            PASS if sha_ok else FAIL,
            "release source archive hashes",
            f"sha3-256:{actual_sha3[:16]}... sha256:{actual_sha256[:16]}...",
        )
        extract_dir = tmp / "src-verify"
        safe_extract_zip(source_zip, extract_dir)
        sqlite3_c_files = list(extract_dir.rglob("sqlite3.c"))
        if not sqlite3_c_files:
            report.add(FAIL, "release source archive content", "sqlite3.c missing from archive")
        else:
            actual_source_id = parse_source_id(sqlite3_c_files[0])
            actual_checkin = checkin_from_source_id(actual_source_id)
            report.add(
                PASS if actual_checkin == checkin else FAIL,
                "release source archive check-in",
                actual_source_id,
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify a published SQLite3.NativeAssets release end-to-end.")
    parser.add_argument("--version", required=True, help="Package version, e.g. 3.55.0.1")
    parser.add_argument("--nupkg", type=Path, default=None, help="Your own copy of the .nupkg to compare (optional)")
    parser.add_argument("--all-files", action="store_true", help="Also verify the attestation of every native binary")
    parser.add_argument("--skip-attestation", action="store_true")
    parser.add_argument("--skip-nuget", action="store_true")
    parser.add_argument("--skip-upstream", action="store_true")
    args = parser.parse_args()

    report = Report()
    name = f"{PACKAGE_ID}.{args.version}.nupkg"
    with tempfile.TemporaryDirectory(prefix="sqlite_verify_release_") as tmp_str:
        tmp = Path(tmp_str)
        nupkg = download(RELEASE_URL.format(repo=REPO, version=args.version, name=name), tmp / name)
        manifest_path = download(
            RELEASE_URL.format(repo=REPO, version=args.version, name="manifest.json"), tmp / "manifest.json"
        )
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        print(f"[info] Release v{args.version}: commit {manifest.get('commit', '?')}, build {manifest.get('buildUrl', 'n/a')}")

        source_zip: Path | None = None
        archive_meta = manifest.get("sourceArchive") or {}
        if archive_meta.get("name"):
            src_name = archive_meta["name"]
            try:
                source_zip = download(
                    RELEASE_URL.format(repo=REPO, version=args.version, name=src_name), tmp / src_name
                )
            except urllib.error.HTTPError as exc:
                report.add(FAIL, "release source archive", f"missing {src_name} on GitHub Release ({exc})")

        if not args.skip_attestation:
            check_attestations(report, nupkg, manifest_path, source_zip, args.all_files, tmp)
        check_manifest(report, nupkg, manifest)
        if not args.skip_nuget:
            pkg_lower = PACKAGE_ID.lower()
            nuget_copy = download(NUGET_URL.format(id=pkg_lower, version=args.version.lower()), tmp / "nuget.nupkg")
            compare_packages(report, "nuget.org", nuget_copy, nupkg)
        if args.nupkg:
            compare_packages(report, "local copy", args.nupkg, nupkg)
        if not args.skip_upstream:
            check_upstream(report, manifest, source_zip, tmp)

    report.summary()
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
