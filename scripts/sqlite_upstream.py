#!/usr/bin/env python3
"""Helpers to query sqlite.org release metadata, download archives, and verify SHA3-256."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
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
USER_AGENT = "SQLite3.NativeAssets-Builder/1.0 (+https://github.com/DexterWoo/SQLite3.NativeAssets)"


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


def http_get_bytes(url: str, timeout: int = 60, retries: int = 3) -> bytes:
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


def http_download(url: str, dest: Path, timeout: int = 120, retries: int = 3) -> Path:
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
        print(f"[warn] No official SHA3-256 hash available for {path.name}; skipping hash check.")
        return
    h = hashlib.sha3_256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    actual = h.hexdigest().lower()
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
        elif entry.size == 0 or dest.stat().st_size == entry.size:
            return dest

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


def download_amalgamation_info(version: str, work_dir: Path) -> tuple[Path, ProductEntry]:
    products = fetch_download_products()
    entry = find_product("sqlite-amalgamation", version, ".zip", products=products)
    archive = download_and_verify(entry, work_dir / "downloads")
    extract_dir = work_dir / "src" / f"sqlite-amalgamation-{version_to_code(version)}"
    sqlite3_c = extract_dir / "sqlite3.c"
    if not sqlite3_c.exists():
        safe_extract_zip(archive, extract_dir.parent)
    if not sqlite3_c.exists():
        matches = list((work_dir / "src").rglob("sqlite3.c"))
        if not matches:
            raise RuntimeError(f"sqlite3.c not found after extracting {archive}")
        return matches[0], entry
    return sqlite3_c, entry


def download_amalgamation(version: str, work_dir: Path) -> Path:
    sqlite3_c, _entry = download_amalgamation_info(version, work_dir)
    return sqlite3_c


def main() -> int:
    parser = argparse.ArgumentParser(description="Query sqlite.org upstream release info.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_latest = sub.add_parser("latest", help="Print latest SQLite version metadata as JSON or plain text")
    p_latest.add_argument("--json", action="store_true", dest="as_json")
    p_latest.add_argument("--github-output", type=Path, default=None)

    p_check = sub.add_parser("check-nuget", help="Check whether a version already exists on NuGet.org")
    p_check.add_argument("--package-id", required=True)
    p_check.add_argument("--version", required=True)

    args = parser.parse_args()

    if args.cmd == "latest":
        products = fetch_download_products()
        version = get_latest_version(products)
        code = version_to_code(version)
        payload = {
            "version": version,
            "code": code,
            "products": {
                k: {
                    "url": v.url,
                    "size": v.size,
                    "sha3_256": v.sha3_256,
                }
                for k, v in sorted(products.items())
            },
        }
        if args.github_output:
            with args.github_output.open("a", encoding="utf-8") as f:
                f.write(f"version={version}\n")
                f.write(f"code={code}\n")
        if args.as_json:
            print(json.dumps(payload, indent=2))
        else:
            print(version)
        return 0

    if args.cmd == "check-nuget":
        pkg_lower = args.package_id.lower()
        url = f"https://api.nuget.org/v3-flatcontainer/{pkg_lower}/index.json"
        try:
            data = json.loads(http_get_bytes(url).decode("utf-8"))
            versions = data.get("versions", [])
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                versions = []
            else:
                raise
        exists = args.version in versions
        print(json.dumps({"package_id": args.package_id, "version": args.version, "exists": exists}))
        gh_out = os.environ.get("GITHUB_OUTPUT")
        if gh_out:
            with open(gh_out, "a", encoding="utf-8") as f:
                f.write(f"exists={'true' if exists else 'false'}\n")
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
