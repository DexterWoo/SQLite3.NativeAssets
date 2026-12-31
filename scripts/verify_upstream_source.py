#!/usr/bin/env python3
"""Cross-verify an upstream SQLite amalgamation against independent sources before it is compiled.

Sources that must agree:
  1. sqlite.org download page   -> archive URL, size, SHA3-256 (or pinned lockfile for historical releases)
  2. The archive itself         -> SQLITE_VERSION / SQLITE_SOURCE_ID (Fossil check-in hash)
  3. sqlite.org Fossil repo     -> check-in tagged ``version-X.Y.Z`` (public RSS feed)
  4. github.com/sqlite/sqlite   -> ``manifest.uuid`` at tag ``version-X.Y.Z`` (official Git mirror)
  5. build/sqlite-source-lock.json (committed, reviewed pin), when the version is pinned
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from sqlite_upstream import (
    SOURCE_LOCK_FILE,
    AmalgamationSource,
    checkin_from_source_id,
    download_amalgamation_info,
    get_latest_version,
    http_get_bytes,
    load_source_lock,
)

FOSSIL_RSS_URL = "https://sqlite.org/src/timeline.rss?tag={tag}&n=1"
FOSSIL_INFO_URL = "https://sqlite.org/src/info/{tag}"
GITHUB_MIRROR_URL = "https://raw.githubusercontent.com/sqlite/sqlite/{tag}/manifest.uuid"
_HEX64 = re.compile(r"\b([0-9a-f]{64})\b")
_FOSSIL_HASH_CI_RE = re.compile(r'<span[^>]*\bid=["\']hash-ci["\'][^>]*>(.*?)</span>', re.IGNORECASE | re.DOTALL)


def _parse_fossil_info_html(html: str, tag: str) -> str:
    if tag not in html:
        raise RuntimeError(f"Fossil info page did not reference tag '{tag}'")
    match = _FOSSIL_HASH_CI_RE.search(html)
    if match:
        cleaned = re.sub(r"<[^>]+>", "", match.group(1)).strip()
        hex_match = _HEX64.fullmatch(cleaned)
        if hex_match:
            return hex_match.group(1)
    raise RuntimeError(f"Fossil info page for '{tag}' did not expose a 64-hex check-in hash")


def fossil_checkin(version: str, retries: int = 3) -> str:
    tag = f"version-{version}"
    rss_url = FOSSIL_RSS_URL.format(tag=urllib.parse.quote(tag))
    last_parse_err: Exception | None = None
    for attempt in range(1, retries + 1):
        xml_text = http_get_bytes(rss_url).decode("utf-8", "replace")
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as exc:
            # Fossil occasionally responds with an HTML maintenance/rate-limit page instead of RSS XML.
            last_parse_err = exc
            if attempt < retries:
                time.sleep(2**attempt)
            continue
        for item in root.iter("item"):
            title = item.findtext("title", default="")
            if tag not in title:
                continue
            match = _HEX64.search(item.findtext("guid", default="") or item.findtext("link", default=""))
            if match:
                return match.group(1)
        raise RuntimeError(f"Fossil timeline has no check-in tagged '{tag}'")

    info_url = FOSSIL_INFO_URL.format(tag=urllib.parse.quote(tag))
    try:
        info_html = http_get_bytes(info_url).decode("utf-8", "replace")
        return _parse_fossil_info_html(info_html, tag)
    except Exception as fallback_exc:
        raise RuntimeError(
            f"Fossil RSS returned invalid XML ({last_parse_err}) and HTML fallback failed ({fallback_exc})"
        ) from last_parse_err


def github_mirror_checkin(version: str) -> str:
    text = http_get_bytes(GITHUB_MIRROR_URL.format(tag=f"version-{version}")).decode("utf-8", "replace").strip()
    match = _HEX64.fullmatch(text)
    if not match:
        raise RuntimeError(f"Unexpected manifest.uuid content from GitHub mirror: '{text[:80]}'")
    return match.group(1)


def cross_verify(
    version: str,
    work_dir: Path,
    archive_path: Path | None = None,
) -> tuple[dict, AmalgamationSource]:
    """Run every independent check and return (evidence_dict, AmalgamationSource)."""
    source = download_amalgamation_info(version, work_dir, archive_path=archive_path)
    checkin = checkin_from_source_id(source.source_id)
    fossil = fossil_checkin(version)
    mirror = github_mirror_checkin(version)

    checks = {
        "sqlite.org amalgamation (SHA3-256)": source.sha3_256,
        "sqlite.org amalgamation (SHA-256)": source.sha256,
        "amalgamation SQLITE_SOURCE_ID check-in": checkin,
        "sqlite.org Fossil tag check-in": fossil,
        "github.com/sqlite/sqlite manifest.uuid": mirror,
    }
    mismatches = [name for name, value in (("Fossil", fossil), ("GitHub mirror", mirror)) if value != checkin]
    if mismatches:
        raise RuntimeError(
            f"Upstream check-in disagreement for SQLite {version}: amalgamation={checkin}, "
            f"fossil={fossil}, github-mirror={mirror}"
        )

    record = {
        **source.to_dict(),
        "verifiedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "evidence": {
            "downloadPage": "https://sqlite.org/download.html",
            "fossil": FOSSIL_RSS_URL.format(tag=f"version-{version}"),
            "githubMirror": GITHUB_MIRROR_URL.format(tag=f"version-{version}"),
            "lockFile": "build/sqlite-source-lock.json" if source.pinned else "",
        },
        "checks": checks,
    }
    return record, source


def update_lock(record: dict, path: Path = SOURCE_LOCK_FILE) -> None:
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"versions": {}}
    entry = {
        "url": record["url"],
        "size": record["size"],
        "sha256": record["sha256"],
        "sha3_256": record["sha3_256"],
        "sourceId": record["sourceId"],
    }
    data.setdefault("versions", {})[record["version"]] = entry
    data["versions"] = dict(
        sorted(data["versions"].items(), key=lambda kv: tuple(int(x) for x in kv[0].split(".")), reverse=True)
    )
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Cross-verify an upstream SQLite amalgamation against independent sources.")
    parser.add_argument("--version", default="", help="SQLite version (default: latest from sqlite.org)")
    parser.add_argument("--work-dir", type=Path, default=None, help="Download directory (default: temporary)")
    parser.add_argument("--source-archive", type=Path, default=None, help="Existing amalgamation .zip to verify")
    parser.add_argument("--archive-out", type=Path, default=None, help="Directory to export the verified amalgamation .zip")
    parser.add_argument("--json-out", type=Path, default=None, help="Write the evidence record to this JSON file")
    parser.add_argument("--github-output", type=Path, default=None, help="Append source_* outputs for GitHub Actions")
    parser.add_argument("--update-lock", action="store_true", help="Pin the verified result in build/sqlite-source-lock.json")
    parser.add_argument("--require-pinned", action="store_true", help="Fail if the version is not in the lock file")
    args = parser.parse_args()

    version = args.version or get_latest_version()
    if args.require_pinned and version not in load_source_lock():
        raise RuntimeError(f"SQLite {version} is not pinned in {SOURCE_LOCK_FILE}")

    with tempfile.TemporaryDirectory(prefix="sqlite_xverify_") as tmp:
        record, source = cross_verify(version, args.work_dir or Path(tmp), archive_path=args.source_archive)
        if args.archive_out:
            args.archive_out.mkdir(parents=True, exist_ok=True)
            exported_zip = args.archive_out / source.filename
            shutil.copy2(source.archive_path, exported_zip)
            print(f"[ok] Exported verified source archive -> {exported_zip} ({exported_zip.stat().st_size:,} bytes)")

    for name, value in record["checks"].items():
        print(f"[ok] {name:<42} {value}")
    print(f"[ok] Lock file pin: {'matched' if record['pinned'] else 'not pinned (live multi-source verification only)'}")

    if args.update_lock:
        update_lock(record)
        print(f"[ok] Pinned SQLite {version} in {SOURCE_LOCK_FILE}")
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    if args.github_output:
        with args.github_output.open("a", encoding="utf-8") as f:
            f.write(f"source_url={record['url']}\n")
            f.write(f"source_sha256={record['sha256']}\n")
            f.write(f"source_sha3_256={record['sha3_256']}\n")
            f.write(f"source_id={record['sourceId']}\n")
            f.write(f"source_checkin={record['checkin']}\n")
            f.write(f"source_pinned={'true' if record['pinned'] else 'false'}\n")
            f.write(f"source_archive_name={record['filename']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
