#!/usr/bin/env python3
"""Shared helper for querying sqlite.org download metadata, verifying hashes, and checking NuGet."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

DOWNLOAD_PAGE_URL = "https://sqlite.org/download.html"
CHRONOLOGY_URL = "https://sqlite.org/chronology.html"
USER_AGENT = "SQLite3.NativeAssets-Builder/1.1 (+https://github.com/DexterWoo/SQLite3.NativeAssets)"

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE_LOCK_FILE = REPO_ROOT / "build" / "sqlite-source-lock.json"
ENV_EXPECTED_SHA3 = "SQLITE_EXPECTED_SHA3_256"
ENV_EXPECTED_SOURCE_ID = "SQLITE_EXPECTED_SOURCE_ID"
ENV_EXPECTED_URL = "SQLITE_EXPECTED_URL"
ENV_SOURCE_ARCHIVE = "SQLITE_SOURCE_ARCHIVE"
_SOURCE_ID_RE = re.compile(r'^\s*#define\s+SQLITE_SOURCE_ID\s+"([^"]+)"')
_CHECKIN_RE = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class ProductEntry:
    version: str
    relative_url: str
    size: int
    sha3_256: str

    @property
    def url(self) -> str:
        return f"https://sqlite.org/{self.relative_url.lstrip('/')}"

    @property
    def filename(self) -> str:
        return self.relative_url.rsplit("/", 1)[-1]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def sha3_256_file(path: Path) -> str:
    h = hashlib.sha3_256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def http_get_bytes(url: str, retries: int = 4, timeout: int = 60) -> bytes:
    last_err: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if 400 <= exc.code < 500:
                raise
            last_err = exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = exc
        if attempt < retries:
            time.sleep(2 ** (attempt - 1))
    assert last_err is not None
    raise last_err


def http_download(url: str, dest: Path, retries: int = 4, timeout: int = 120) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    last_err: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp, tmp.open("wb") as out:
                while True:
                    chunk = resp.read(1024 * 256)
                    if not chunk:
                        break
                    out.write(chunk)
            tmp.replace(dest)
            return dest
        except urllib.error.HTTPError as exc:
            if 400 <= exc.code < 500:
                raise
            last_err = exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = exc
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
        if attempt < retries:
            time.sleep(2 ** (attempt - 1))
    assert last_err is not None
    raise last_err


def safe_extract_zip(archive: Path, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "r") as zf:
        for member in zf.infolist():
            target = (dest_resolved / member.filename).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise RuntimeError(f"Blocked unsafe zip entry path: {member.filename}")
        zf.extractall(dest_resolved)


def fetch_download_products() -> Dict[str, ProductEntry]:
    html = http_get_bytes(DOWNLOAD_PAGE_URL).decode("utf-8", errors="replace")
    products: Dict[str, ProductEntry] = {}
    for line in html.splitlines():
        line = line.strip()
        if not line.startswith("PRODUCT,"):
            continue
        parts = line.split(",")
        if len(parts) < 5 or parts[1] == "VERSION":
            continue
        version, rel_url, size_str, sha3 = parts[1], parts[2], parts[3], parts[4]
        if not re.match(r"^\d+\.\d+\.\d+", version):
            continue
        try:
            size = int(size_str)
        except ValueError:
            continue
        entry = ProductEntry(
            version=version,
            relative_url=rel_url,
            size=size,
            sha3_256=sha3.lower(),
        )
        products[entry.filename] = entry
    if not products:
        raise RuntimeError("Failed to parse PRODUCT entries from sqlite.org/download.html")
    return products


def version_to_code(version: str) -> str:
    parts = [int(p) for p in version.strip().split(".")]
    while len(parts) < 4:
        parts.append(0)
    if len(parts) != 4:
        raise ValueError(f"Unsupported SQLite version format: {version}")
    major, minor, patch, sub = parts
    return f"{major}{minor:02d}{patch:02d}{sub:02d}"


def resolve_release_year(version: str) -> int:
    html = http_get_bytes(CHRONOLOGY_URL).decode("utf-8", errors="replace")
    pattern = re.compile(
        r"(\d{4})-\d{2}-\d{2}[^<\n]*</a>\s*</td>\s*<td[^>]*>\s*<a[^>]*>\s*"
        + re.escape(version)
        + r"\s*</a>",
        re.IGNORECASE,
    )
    match = pattern.search(html)
    if match:
        return int(match.group(1))
    return datetime.now(timezone.utc).year


def get_latest_version(products: Optional[Dict[str, ProductEntry]] = None) -> str:
    items = products if products is not None else fetch_download_products()
    versions = sorted(
        {p.version for p in items.values()},
        key=lambda v: tuple(int(x) for x in v.split(".")),
    )
    if not versions:
        raise RuntimeError("No SQLite versions found on sqlite.org/download.html")
    return versions[-1]


def find_product(
    prefix: str,
    version: str,
    ext: str = ".zip",
    products: Optional[Dict[str, ProductEntry]] = None,
) -> ProductEntry:
    code = version_to_code(version)
    filename = f"{prefix}-{code}{ext}"
    items = products if products is not None else fetch_download_products()
    if filename in items and items[filename].version == version:
        return items[filename]

    # Check committed lock file before probing sqlite.org by year
    lock = load_source_lock().get(version, {})
    if lock.get("url") and lock["url"].endswith(f"/{filename}"):
        rel_url = lock["url"].removeprefix("https://sqlite.org/").lstrip("/")
        return ProductEntry(
            version=version,
            relative_url=rel_url,
            size=int(lock.get("size", 0)),
            sha3_256=str(lock.get("sha3_256", "")).lower(),
        )

    # Fallback for historical releases no longer listed on download.html.
    year = resolve_release_year(version)
    candidate_years = [year, year - 1, year + 1]
    for y in candidate_years:
        rel_url = f"{y}/{filename}"
        url = f"https://sqlite.org/{rel_url}"
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                length = int(resp.headers.get("Content-Length", "0"))
                return ProductEntry(version=version, relative_url=rel_url, size=length, sha3_256="")
        except urllib.error.HTTPError:
            continue

    raise RuntimeError(f"Could not locate {filename} on sqlite.org for version {version}")


def verify_sha3_256(path: Path, expected_hex: str) -> None:
    if not expected_hex:
        raise RuntimeError(f"Refusing to accept {path.name} without an expected SHA3-256 digest.")
    actual = sha3_256_file(path)
    if actual != expected_hex.lower():
        raise RuntimeError(
            f"SHA3-256 mismatch for {path.name}: expected {expected_hex}, got {actual}"
        )
    print(f"[ok] SHA3-256 verified for {path.name}: {actual}")


def download_and_verify(entry: ProductEntry, cache_dir: Path) -> Path:
    dest = cache_dir / entry.filename
    if dest.exists():
        if entry.sha3_256:
            try:
                verify_sha3_256(dest, entry.sha3_256)
                return dest
            except RuntimeError:
                dest.unlink()

    print(f"[download] {entry.url}")
    http_download(entry.url, dest)
    if entry.size and dest.stat().st_size != entry.size:
        raise RuntimeError(
            f"Size mismatch for {entry.filename}: expected {entry.size}, got {dest.stat().st_size}"
        )
    verify_sha3_256(dest, entry.sha3_256)
    return dest


def load_common_flags(repo_root: Path) -> list[str]:
    flags_file = repo_root / "build" / "common-flags.txt"
    flags: list[str] = []
    for raw in flags_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        flags.append(line)
    return flags


@dataclass(frozen=True)
class AmalgamationSource:
    """A downloaded, hash-verified amalgamation together with its upstream identity."""

    version: str
    sqlite3_c: Path
    archive_path: Path
    filename: str
    url: str
    size: int
    sha256: str
    sha3_256: str
    source_id: str
    pinned: bool

    @property
    def checkin(self) -> str:
        return checkin_from_source_id(self.source_id)

    def to_dict(self) -> dict:
        return {
            "version": self.version,
            "filename": self.filename,
            "url": self.url,
            "size": self.size,
            "sha256": self.sha256,
            "sha3_256": self.sha3_256,
            "sourceId": self.source_id,
            "checkin": self.checkin,
            "pinned": self.pinned,
        }


def load_source_lock(path: Path = SOURCE_LOCK_FILE) -> Dict[str, dict]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("versions", {})


def parse_source_id(sqlite3_c: Path) -> str:
    with sqlite3_c.open("r", encoding="utf-8", errors="replace") as f:
        for line in f:
            match = _SOURCE_ID_RE.search(line)
            if match:
                return match.group(1).strip()
    raise RuntimeError(f"SQLITE_SOURCE_ID not found in {sqlite3_c}")


def checkin_from_source_id(source_id: str) -> str:
    """Extract the 64-hex Fossil check-in hash; reject locally modified (non-canonical) source IDs."""
    tokens = source_id.split()
    if len(tokens) != 3 or not _CHECKIN_RE.fullmatch(tokens[2]):
        raise RuntimeError(f"SQLITE_SOURCE_ID is not a canonical upstream check-in: '{source_id}'")
    return tokens[2]


def _require_equal(label: str, actual: str, expected: str, origin: str) -> None:
    if expected and actual.lower() != expected.lower():
        raise RuntimeError(f"{label} mismatch vs {origin}: expected '{expected}', got '{actual}'")


def download_amalgamation_info(
    version: str,
    work_dir: Path,
    archive_path: Optional[Path] = None,
) -> AmalgamationSource:
    """Resolve and verify the amalgamation (from a pre-verified local archive or sqlite.org)."""
    lock = load_source_lock().get(version, {})
    env_sha3 = os.environ.get(ENV_EXPECTED_SHA3, "").strip().lower()
    env_source_id = os.environ.get(ENV_EXPECTED_SOURCE_ID, "").strip()
    env_url = os.environ.get(ENV_EXPECTED_URL, "").strip()
    env_archive = os.environ.get(ENV_SOURCE_ARCHIVE, "").strip()

    supplied_archive = archive_path or (Path(env_archive) if env_archive else None)
    expected_filename = f"sqlite-amalgamation-{version_to_code(version)}.zip"

    if supplied_archive is not None:
        if not supplied_archive.is_file():
            raise RuntimeError(f"Supplied SQLite source archive does not exist: {supplied_archive}")
        trusted_sha3 = env_sha3 or str(lock.get("sha3_256", "")).lower()
        source_url = env_url or str(lock.get("url", "")).strip()
        if not trusted_sha3 or not source_url:
            entry = find_product("sqlite-amalgamation", version, ".zip")
            trusted_sha3 = trusted_sha3 or entry.sha3_256
            source_url = source_url or entry.url
        if not trusted_sha3:
            raise RuntimeError(f"No trusted SHA3-256 available for SQLite {version} amalgamation")

        _require_equal("Amalgamation SHA3-256", trusted_sha3, lock.get("sha3_256", ""), "build/sqlite-source-lock.json")
        _require_equal("Amalgamation SHA3-256", trusted_sha3, env_sha3, ENV_EXPECTED_SHA3)
        verify_sha3_256(supplied_archive, trusted_sha3)

        downloads_dir = work_dir / "downloads"
        downloads_dir.mkdir(parents=True, exist_ok=True)
        archive = downloads_dir / expected_filename
        if supplied_archive.resolve() != archive.resolve():
            shutil.copy2(supplied_archive, archive)
        final_sha3 = trusted_sha3.lower()
    else:
        products = fetch_download_products()
        entry = find_product("sqlite-amalgamation", version, ".zip", products=products)
        # Historical releases are no longer listed on download.html; then the pinned/verified hash is authoritative.
        trusted_sha3 = entry.sha3_256 or str(lock.get("sha3_256", "")).lower() or env_sha3
        if not trusted_sha3:
            raise RuntimeError(
                f"No trusted SHA3-256 available for SQLite {version} amalgamation "
                f"(pass {ENV_EXPECTED_SHA3} or pin in build/sqlite-source-lock.json)"
            )
        _require_equal("Amalgamation SHA3-256", trusted_sha3, lock.get("sha3_256", ""), "build/sqlite-source-lock.json")
        _require_equal("Amalgamation SHA3-256", trusted_sha3, env_sha3, ENV_EXPECTED_SHA3)
        entry = ProductEntry(entry.version, entry.relative_url, entry.size, trusted_sha3.lower())
        archive = download_and_verify(entry, work_dir / "downloads")
        source_url = env_url or entry.url
        final_sha3 = entry.sha3_256

    extract_dir = work_dir / "src" / f"sqlite-amalgamation-{version_to_code(version)}"
    sqlite3_c = extract_dir / "sqlite3.c"
    if not sqlite3_c.exists():
        safe_extract_zip(archive, extract_dir.parent)
    if not sqlite3_c.exists():
        raise RuntimeError(f"sqlite3.c not found after extracting {archive}")

    source_id = parse_source_id(sqlite3_c)
    checkin_from_source_id(source_id)
    _require_equal("SQLITE_SOURCE_ID", source_id, lock.get("sourceId", ""), "build/sqlite-source-lock.json")
    _require_equal("SQLITE_SOURCE_ID", source_id, env_source_id, ENV_EXPECTED_SOURCE_ID)
    print(f"[ok] SQLITE_SOURCE_ID: {source_id} (pinned={'yes' if lock else 'no'})", flush=True)

    return AmalgamationSource(
        version=version,
        sqlite3_c=sqlite3_c,
        archive_path=archive,
        filename=expected_filename,
        url=source_url,
        size=archive.stat().st_size,
        sha256=sha256_file(archive),
        sha3_256=final_sha3,
        source_id=source_id,
        pinned=bool(lock),
    )


def download_amalgamation(version: str, work_dir: Path) -> Path:
    return download_amalgamation_info(version, work_dir).sqlite3_c


def check_nuget_exists(package_id: str, version: str) -> bool:
    url = f"https://api.nuget.org/v3-flatcontainer/{package_id.lower()}/index.json"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return False
        raise
    versions = {str(v).lower() for v in data.get("versions", [])}
    return version.strip().lower() in versions


def main() -> int:
    parser = argparse.ArgumentParser(description="Query sqlite.org upstream release info.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_latest = sub.add_parser("latest", help="Print latest SQLite version metadata as JSON or plain text")
    p_latest.add_argument("--json", action="store_true", dest="as_json")
    p_latest.add_argument("--github-output", type=Path, default=None)

    p_check = sub.add_parser("check-nuget", help="Check whether a version already exists on NuGet.org")
    p_check.add_argument("--package-id", required=True)
    p_check.add_argument("--version", required=True)
    p_check.add_argument("--github-output", type=Path, default=None)

    args = parser.parse_args()
    if args.cmd == "latest":
        products = fetch_download_products()
        ver = get_latest_version(products)
        entry = find_product("sqlite-amalgamation", ver, ".zip", products=products)
        if args.as_json:
            print(
                json.dumps(
                    {
                        "version": ver,
                        "url": entry.url,
                        "size": entry.size,
                        "sha3_256": entry.sha3_256,
                    },
                    indent=2,
                )
            )
        else:
            print(ver)
        if args.github_output:
            with args.github_output.open("a", encoding="utf-8") as f:
                f.write(f"version={ver}\n")
                f.write(f"amalgamation_url={entry.url}\n")
                f.write(f"amalgamation_sha3_256={entry.sha3_256}\n")
        return 0

    if args.cmd == "check-nuget":
        exists = check_nuget_exists(args.package_id, args.version)
        val = "true" if exists else "false"
        print(f"exists={val}")
        if args.github_output:
            with args.github_output.open("a", encoding="utf-8") as f:
                f.write(f"exists={val}\n")
        # Also write to GITHUB_OUTPUT env var if invoked inside GitHub Actions without --github-output
        gh_out = os.environ.get("GITHUB_OUTPUT", "").strip()
        if gh_out and not args.github_output:
            with Path(gh_out).open("a", encoding="utf-8") as f:
                f.write(f"exists={val}\n")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
