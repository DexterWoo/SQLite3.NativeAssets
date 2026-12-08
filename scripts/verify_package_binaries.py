#!/usr/bin/env python3
"""Deep binary integrity, ABI, alignment, hardening, and export audit for packaged SQLite3.NativeAssets .nupkg files."""

from __future__ import annotations

import argparse
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from pack_nuget import REQUIRED_NATIVE_FILES

REQUIRED_EXPORTS = (
    "sqlite3_libversion",
    "sqlite3_open_v2",
    "sqlite3_column_origin_name",
    "sqlite3session_create",
    "sqlite3_preupdate_hook",
    "sqlite3rbu_open",
)

ALLOWED_WINDOWS_IMPORTS = {"kernel32.dll"}

PE_MACHINES = {
    "win-x64": 0x8664,
    "win-x86": 0x014C,
    "win-arm64": 0xAA64,
}

# Expected (ei_class, ei_data, e_machine) — every target enforces explicit endianness (1=LSB, 2=MSB).
ELF_TARGETS: dict[str, tuple[int, int, int]] = {
    "linux-x64": (2, 1, 62),
    "linux-x86": (1, 1, 3),
    "linux-arm64": (2, 1, 183),
    "linux-arm": (1, 1, 40),
    "linux-armel": (1, 1, 40),
    "linux-riscv64": (2, 1, 243),
    "linux-s390x": (2, 2, 22),
    "linux-ppc64le": (2, 1, 21),
    "linux-mips64": (2, 1, 8),  # Little-endian MIPS64 (Loongson 3A / Debian mips64el, ELFDATA2LSB)
    "linux-musl-x64": (2, 1, 62),
    "linux-musl-arm64": (2, 1, 183),
    "linux-musl-arm": (1, 1, 40),
    "linux-musl-riscv64": (2, 1, 243),
    "linux-musl-s390x": (2, 2, 22),
    "android-arm64": (2, 1, 183),
    "android-arm": (1, 1, 40),
    "android-x64": (2, 1, 62),
    "android-x86": (1, 1, 3),
}

GLIBC_FLOORS: dict[str, tuple[int, int, int]] = {
    "linux-x64": (2, 17, 0),
    "linux-x86": (2, 17, 0),
    "linux-arm64": (2, 17, 0),
    "linux-arm": (2, 17, 0),
    "linux-armel": (2, 17, 0),
    "linux-s390x": (2, 17, 0),
    "linux-mips64": (2, 17, 0),
    "linux-ppc64le": (2, 19, 0),
    "linux-riscv64": (2, 27, 0),
}

MUSL_RIDS = (
    "linux-musl-x64",
    "linux-musl-arm64",
    "linux-musl-arm",
    "linux-musl-riscv64",
    "linux-musl-s390x",
)

ANDROID_RIDS = ("android-arm64", "android-arm", "android-x64", "android-x86")

APPLE_DYLIB_PLATFORMS = {
    "osx-arm64": ("arm64", "MACOS"),
    "osx-x64": ("x86_64", "MACOS"),
    "maccatalyst-arm64": ("arm64", "MACCATALYST"),
    "maccatalyst-x64": ("x86_64", "MACCATALYST"),
}

APPLE_STATIC_PLATFORMS = {
    "ios-arm64": ("arm64", "IOS"),
    "iossimulator-arm64": ("arm64", "IOSSIMULATOR"),
    "iossimulator-x64": ("x86_64", "IOSSIMULATOR"),
}

APPLE_PLATFORM_TOKENS: dict[str, tuple[str, ...]] = {
    "MACOS": ("MACOS", "1"),
    "MACCATALYST": ("MACCATALYST", "6"),
    "IOS": ("IOS", "2"),
    "IOSSIMULATOR": ("IOSSIMULATOR", "7"),
}


def run_text(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, check=True, text=True, capture_output=True)
    return proc.stdout


def _parse_pe_layout(
    dll_path: Path, expected_machine: int | None = None
) -> tuple[bytes, int, list[tuple[int, int, int]]]:
    data = dll_path.read_bytes()
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise RuntimeError(f"{dll_path}: missing MZ header")
    pe_off = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe_off : pe_off + 4] != b"PE\x00\x00":
        raise RuntimeError(f"{dll_path}: missing PE signature")
    machine, num_sections, _, _, _, opt_size, _ = struct.unpack_from("<HHIIIHH", data, pe_off + 4)
    if expected_machine is not None and machine != expected_machine:
        raise RuntimeError(
            f"{dll_path}: expected PE machine 0x{expected_machine:04X}, got 0x{machine:04X}"
        )
    opt_off = pe_off + 24
    sec_off = opt_off + opt_size
    sections: list[tuple[int, int, int]] = []
    for i in range(num_sections):
        off = sec_off + i * 40
        vsize, rva, raw_size, raw_ptr = struct.unpack_from("<IIII", data, off + 8)
        sections.append((rva, max(vsize, raw_size), raw_ptr))
    return data, opt_off, sections


def _rva_to_offset(dll_path: Path, sections: list[tuple[int, int, int]], rva: int) -> int:
    for sec_rva, sec_len, sec_raw in sections:
        if sec_rva <= rva < sec_rva + sec_len:
            return sec_raw + (rva - sec_rva)
    raise RuntimeError(f"{dll_path}: RVA 0x{rva:X} not mapped to any PE section")


def _read_pe_cstring(data: bytes, offset: int) -> str:
    end = data.index(b"\x00", offset)
    return data[offset:end].decode("ascii", errors="replace")


def parse_pe_exports(dll_path: Path, expected_machine: int) -> set[str]:
    data, opt_off, sections = _parse_pe_layout(dll_path, expected_machine)
    magic = struct.unpack_from("<H", data, opt_off)[0]
    dd_off = opt_off + (112 if magic == 0x20B else 96)
    export_rva, export_size = struct.unpack_from("<II", data, dd_off)
    if export_rva == 0 or export_size == 0:
        return set()

    exp_off = _rva_to_offset(dll_path, sections, export_rva)
    num_names = struct.unpack_from("<I", data, exp_off + 24)[0]
    names_rva = struct.unpack_from("<I", data, exp_off + 32)[0]
    names_off = _rva_to_offset(dll_path, sections, names_rva)

    exports: set[str] = set()
    for i in range(num_names):
        name_rva = struct.unpack_from("<I", data, names_off + i * 4)[0]
        name_off = _rva_to_offset(dll_path, sections, name_rva)
        exports.add(_read_pe_cstring(data, name_off))
    return exports


def parse_pe_imports(dll_path: Path) -> list[str]:
    """Return all imported DLL names from the PE Import Directory Table."""
    data, opt_off, sections = _parse_pe_layout(dll_path)
    magic = struct.unpack_from("<H", data, opt_off)[0]
    dd_off = opt_off + (112 if magic == 0x20B else 96)
    import_rva, import_size = struct.unpack_from("<II", data, dd_off + 8)
    if import_rva == 0 or import_size == 0:
        return []

    imp_off = _rva_to_offset(dll_path, sections, import_rva)
    imports: list[str] = []
    pos = imp_off
    while pos + 20 <= len(data):
        orig_thunk, _, _, name_rva, first_thunk = struct.unpack_from("<IIIII", data, pos)
        if orig_thunk == 0 and name_rva == 0 and first_thunk == 0:
            break
        if name_rva != 0:
            name_off = _rva_to_offset(dll_path, sections, name_rva)
            imports.append(_read_pe_cstring(data, name_off))
        pos += 20
    return imports


def extract_pe_version_resource(dll_path: Path) -> bytes:
    """Locate and return raw RT_VERSION (ID 16) resource bytes from the PE Resource Directory."""
    data, opt_off, sections = _parse_pe_layout(dll_path)
    magic = struct.unpack_from("<H", data, opt_off)[0]
    dd_off = opt_off + (112 if magic == 0x20B else 96)
    rsrc_rva, rsrc_size = struct.unpack_from("<II", data, dd_off + 16)
    if rsrc_rva == 0 or rsrc_size == 0:
        raise RuntimeError(f"{dll_path}: missing PE Resource Directory (.rsrc) / VS_VERSION_INFO")

    rsrc_base = _rva_to_offset(dll_path, sections, rsrc_rva)

    def read_entries(dir_off: int) -> list[tuple[int, int]]:
        num_named, num_id = struct.unpack_from("<HH", data, dir_off + 12)
        entries: list[tuple[int, int]] = []
        pos = dir_off + 16
        for _ in range(num_named + num_id):
            name_or_id, offset_to_data = struct.unpack_from("<II", data, pos)
            entries.append((name_or_id, offset_to_data))
            pos += 8
        return entries

    # Level 1: Resource Type -> RT_VERSION (16)
    type_entry = next((off for rid, off in read_entries(rsrc_base) if rid == 16), None)
    if type_entry is None or not (type_entry & 0x80000000):
        raise RuntimeError(f"{dll_path}: PE Resource Table does not contain RT_VERSION (16)")

    # Level 2: Resource Name/ID (pick first)
    name_entries = read_entries(rsrc_base + (type_entry & 0x7FFFFFFF))
    if not name_entries or not (name_entries[0][1] & 0x80000000):
        raise RuntimeError(f"{dll_path}: malformed RT_VERSION name directory")

    # Level 3: Language (pick first) -> IMAGE_RESOURCE_DATA_ENTRY
    lang_entries = read_entries(rsrc_base + (name_entries[0][1] & 0x7FFFFFFF))
    if not lang_entries or (lang_entries[0][1] & 0x80000000):
        raise RuntimeError(f"{dll_path}: malformed RT_VERSION language directory")

    data_entry_off = rsrc_base + lang_entries[0][1]
    data_rva, data_size = struct.unpack_from("<II", data, data_entry_off)
    if data_rva == 0 or data_size < 64:
        raise RuntimeError(f"{dll_path}: empty RT_VERSION data entry")

    payload_off = _rva_to_offset(dll_path, sections, data_rva)
    return data[payload_off : payload_off + data_size]


def verify_pe_version_info(dll_path: Path) -> tuple[str, str]:
    raw = extract_pe_version_resource(dll_path)
    text = raw.decode("utf-16le", errors="ignore")
    for required_token in (
        "VS_VERSION_INFO",
        "SQLite",
        "SQLite3.NativeAssets",
        "native library built from https://sqlite.org/",
    ):
        if required_token not in text:
            raise RuntimeError(f"{dll_path}: RT_VERSION resource missing expected token '{required_token}'")
    ver_match = re.search(r"FileVersion\x00+([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)", text)
    if not ver_match:
        raise RuntimeError(f"{dll_path}: RT_VERSION resource missing FileVersion string")
    desc_match = re.search(r"FileDescription\x00+([^\x00]+)", text)
    if not desc_match:
        raise RuntimeError(f"{dll_path}: RT_VERSION resource missing FileDescription string")
    file_desc = desc_match.group(1)
    if not re.match(
        r"^SQLite [0-9]+\.[0-9]+\.[0-9]+(?:\.[0-9]+)? native library built from https://sqlite\.org/\S+ via https://\S+$",
        file_desc,
    ):
        raise RuntimeError(f"{dll_path}: unexpected FileDescription '{file_desc}'")
    return ver_match.group(1), file_desc


# IMAGE_DLLCHARACTERISTICS_* bits checked in the PE optional header.
DLLCHAR_HIGH_ENTROPY_VA = 0x0020
DLLCHAR_DYNAMIC_BASE = 0x0040
DLLCHAR_NX_COMPAT = 0x0100
DLLCHAR_GUARD_CF = 0x4000


def verify_pe_hardening(dll_path: Path, rid: str) -> str:
    """Assert ASLR, DEP, Control Flow Guard (and 64-bit high-entropy ASLR) are enabled in the PE header."""
    data, opt_off, _sections = _parse_pe_layout(dll_path)
    # DllCharacteristics sits at offset 70 of the optional header for both PE32 and PE32+.
    chars = struct.unpack_from("<H", data, opt_off + 70)[0]
    required = {
        "DYNAMIC_BASE": DLLCHAR_DYNAMIC_BASE,
        "NX_COMPAT": DLLCHAR_NX_COMPAT,
        "GUARD_CF": DLLCHAR_GUARD_CF,
    }
    if rid in ("win-x64", "win-arm64"):
        required["HIGH_ENTROPY_VA"] = DLLCHAR_HIGH_ENTROPY_VA
    missing = [name for name, bit in required.items() if not chars & bit]
    if missing:
        raise RuntimeError(f"{dll_path}: PE DllCharacteristics 0x{chars:04X} is missing {missing}")
    return "+".join(required)


def _assert_full_relro(so: Path, phdrs: str, dyn: str) -> None:
    if "GNU_RELRO" not in phdrs:
        raise RuntimeError(f"{so}: missing PT_GNU_RELRO segment")
    if not re.search(r"BIND_NOW|\bNOW\b", dyn):
        raise RuntimeError(f"{so}: RELRO is partial (no BIND_NOW / DF_1_NOW); expected Full RELRO")


def verify_elf_header(so_path: Path, expected: tuple[int, int, int]) -> None:
    head = so_path.read_bytes()[:20]
    if len(head) < 20 or head[:4] != b"\x7fELF":
        raise RuntimeError(f"{so_path}: invalid ELF magic")
    ei_class = head[4]
    ei_data = head[5]
    endian = "<" if ei_data == 1 else ">"
    e_machine = struct.unpack_from(f"{endian}H", head, 18)[0]

    exp_class, exp_data, exp_machine = expected
    if ei_class != exp_class:
        raise RuntimeError(f"{so_path}: expected ELF class {exp_class}, got {ei_class}")
    if ei_data != exp_data:
        raise RuntimeError(f"{so_path}: expected ELF endianness {exp_data}, got {ei_data}")
    if e_machine != exp_machine:
        raise RuntimeError(f"{so_path}: expected e_machine {exp_machine}, got {e_machine}")


def verify_msbuild_targets_symmetry(zf: zipfile.ZipFile, check_all: bool) -> None:
    names = set(zf.namelist())
    build_tfms = {
        m.split("/")[1]
        for m in names
        if m.startswith("build/") and m.endswith(".targets") and len(m.split("/")) == 3
    }
    transitive_tfms = {
        m.split("/")[1]
        for m in names
        if m.startswith("buildTransitive/") and m.endswith(".targets") and len(m.split("/")) == 3
    }
    if build_tfms != transitive_tfms:
        raise RuntimeError(
            f"Asymmetric MSBuild target folders in .nupkg: build={sorted(build_tfms)} vs "
            f"buildTransitive={sorted(transitive_tfms)}"
        )
    if check_all:
        expected_tfms = {"net471", "netstandard2.0", "net8.0", "net9.0", "net10.0", "net11.0"}
        if build_tfms != expected_tfms:
            raise RuntimeError(f"Expected MSBuild target TFMs {sorted(expected_tfms)}, got {sorted(build_tfms)}")
    print(f"[ok] Symmetric build/ and buildTransitive/ MSBuild targets across TFMs: {sorted(build_tfms)}")


def _assert_non_executable_gnu_stack(so: Path, phdrs: str) -> None:
    for line in phdrs.splitlines():
        stripped = line.strip()
        if stripped.startswith("GNU_STACK") and "RWE" in stripped:
            raise RuntimeError(f"{so}: executable PT_GNU_STACK (RWE) is forbidden:\n{stripped}")


def verify_portable(runtimes_dir: Path, check_all: bool) -> None:
    if check_all:
        present = {p.relative_to(runtimes_dir).as_posix() for p in runtimes_dir.rglob("*") if p.is_file()}
        missing = sorted(set(REQUIRED_NATIVE_FILES) - present)
        if missing:
            raise RuntimeError(f"Package is missing {len(missing)} required files: {', '.join(missing)}")
        print(f"[ok] Verified all {len(REQUIRED_NATIVE_FILES)} expected files in runtimes/")

    for rid, machine in PE_MACHINES.items():
        dll = runtimes_dir / rid / "native" / "e_sqlite3.dll"
        if not dll.exists():
            if check_all:
                raise RuntimeError(f"Missing {dll}")
            continue
        exports = parse_pe_exports(dll, machine)
        missing_syms = [s for s in REQUIRED_EXPORTS if s not in exports]
        if missing_syms:
            raise RuntimeError(f"{dll}: missing exports {missing_syms}")

        imports = parse_pe_imports(dll)
        if not imports:
            raise RuntimeError(f"{dll}: empty PE import table")
        disallowed = sorted({imp for imp in imports if imp.lower() not in ALLOWED_WINDOWS_IMPORTS})
        if disallowed:
            raise RuntimeError(
                f"{dll}: unexpected PE DLL imports {disallowed} "
                "(must be /MT static CRT with only KERNEL32.dll)"
            )
        hardening = verify_pe_hardening(dll, rid)
        file_ver, file_desc = verify_pe_version_info(dll)
        print(
            f"[ok] PE {rid}: machine=0x{machine:04X}, {len(exports)} exports, "
            f"imports={imports}, hardening={hardening}, FileVersion={file_ver}, FileDescription={file_desc}"
        )

    for rid, elf_spec in ELF_TARGETS.items():
        so = runtimes_dir / rid / "native" / "libe_sqlite3.so"
        if not so.exists():
            if check_all:
                raise RuntimeError(f"Missing {so}")
            continue
        verify_elf_header(so, elf_spec)
        print(f"[ok] ELF header {rid}: class={elf_spec[0]}, endian={elf_spec[1]}, machine={elf_spec[2]}")

    for tfm in ("net8.0", "net9.0", "net10.0", "net11.0"):
        archive = runtimes_dir / "browser-wasm" / "nativeassets" / tfm / "e_sqlite3.a"
        if not archive.exists():
            if check_all:
                raise RuntimeError(f"Missing {archive}")
            continue
        raw = archive.read_bytes()
        if not raw.startswith(b"!<arch>\n"):
            raise RuntimeError(f"{archive}: invalid archive header")
        if b"\x00asm\x01\x00\x00\x00" not in raw:
            raise RuntimeError(f"{archive}: does not contain WebAssembly object magic")
        if b"SQLite3.NativeAssets" not in raw or b"native library built from https://sqlite.org/" not in raw:
            raise RuntimeError(f"{archive}: missing embedded provenance fingerprint in WASM archive")
        print(f"[ok] WASM archive browser-wasm/{tfm}: valid ar + wasm object + provenance fingerprint")


def verify_linux(runtimes_dir: Path) -> None:
    if not shutil.which("readelf") or not shutil.which("nm"):
        raise RuntimeError("'readelf' and 'nm' are required for --mode linux")

    for rid in list(GLIBC_FLOORS.keys()) + list(MUSL_RIDS):
        so = runtimes_dir / rid / "native" / "libe_sqlite3.so"
        dyn = run_text(["readelf", "-d", str(so)])
        if not re.search(r"\(SONAME\).*\[libe_sqlite3\.so\]", dyn):
            raise RuntimeError(f"{so}: missing expected SONAME libe_sqlite3.so")

        nm_out = run_text(["nm", "-D", "--defined-only", str(so)])
        missing_syms = [s for s in REQUIRED_EXPORTS if not re.search(rf"\b{re.escape(s)}\b", nm_out)]
        if missing_syms:
            raise RuntimeError(f"{so}: missing defined dynamic exports {missing_syms}")

        phdrs = run_text(["readelf", "-lW", str(so)])
        _assert_non_executable_gnu_stack(so, phdrs)
        _assert_full_relro(so, phdrs, dyn)

        comment = run_text(["readelf", "-p", ".comment", str(so)])
        if "SQLite3.NativeAssets" not in comment or "native library built from https://sqlite.org/" not in comment:
            raise RuntimeError(f"{so}: missing expected provenance fingerprint in ELF .comment section")

        ver_info = run_text(["readelf", "--version-info", str(so)])
        glibc_vers = [
            (int(m[0]), int(m[1]), int(m[2] or 0))
            for m in re.findall(r"GLIBC_(\d+)\.(\d+)(?:\.(\d+))?", ver_info)
        ]
        if rid in GLIBC_FLOORS:
            if not glibc_vers:
                raise RuntimeError(f"{so}: expected GLIBC version symbols, found none")
            max_ver = max(glibc_vers)
            floor = GLIBC_FLOORS[rid]
            if max_ver > floor:
                raise RuntimeError(f"{so}: max GLIBC symbol {max_ver} exceeds floor {floor}")
            print(f"[ok] Linux glibc {rid}: SONAME ok, NX stack ok, max GLIBC={max_ver} <= {floor}")
        else:
            if glibc_vers:
                raise RuntimeError(f"{so}: musl binary unexpectedly references GLIBC {glibc_vers}")
            print(f"[ok] Linux musl {rid}: SONAME ok, NX stack ok, zero GLIBC references")

    for rid in ANDROID_RIDS:
        so = runtimes_dir / rid / "native" / "libe_sqlite3.so"
        dyn = run_text(["readelf", "-d", str(so)])
        if not re.search(r"\(SONAME\).*\[libe_sqlite3\.so\]", dyn):
            raise RuntimeError(f"{so}: missing expected SONAME libe_sqlite3.so")

        nm_out = run_text(["nm", "-D", "--defined-only", str(so)])
        missing_syms = [s for s in REQUIRED_EXPORTS if not re.search(rf"\b{re.escape(s)}\b", nm_out)]
        if missing_syms:
            raise RuntimeError(f"{so}: missing defined dynamic exports {missing_syms}")

        phdrs = run_text(["readelf", "-lW", str(so)])
        _assert_non_executable_gnu_stack(so, phdrs)
        _assert_full_relro(so, phdrs, dyn)

        comment = run_text(["readelf", "-p", ".comment", str(so)])
        if "SQLite3.NativeAssets" not in comment or "native library built from https://sqlite.org/" not in comment:
            raise RuntimeError(f"{so}: missing expected provenance fingerprint in ELF .comment section")
        load_lines = [line.strip() for line in phdrs.splitlines() if line.strip().startswith("LOAD")]
        if not load_lines:
            raise RuntimeError(f"{so}: no PT_LOAD segments found")
        for line in load_lines:
            align_tok = line.split()[-1]
            align_val = int(align_tok, 16) if align_tok.startswith("0x") else int(align_tok)
            if align_val < 0x4000:
                raise RuntimeError(f"{so}: PT_LOAD segment alignment {align_tok} is < 16 KB (0x4000)")
        print(f"[ok] Android {rid}: SONAME ok, NX stack ok, {len(load_lines)} LOAD segments 16KB aligned")


def _assert_macho_platform(binary: Path, load_cmds: str, expected_platform: str) -> None:
    tokens = APPLE_PLATFORM_TOKENS[expected_platform]
    pattern = rf"\bplatform\s+(?:{'|'.join(re.escape(tok) for tok in tokens)})\b"
    if re.search(pattern, load_cmds, re.IGNORECASE):
        return
    # Older deployment targets can emit LC_VERSION_MIN_* instead of LC_BUILD_VERSION.
    if expected_platform == "MACOS" and "LC_VERSION_MIN_MACOSX" in load_cmds:
        return
    if expected_platform in ("IOS", "IOSSIMULATOR") and "LC_VERSION_MIN_IPHONEOS" in load_cmds:
        return

    relevant = [
        line.strip()
        for line in load_cmds.splitlines()
        if any(k in line for k in ("LC_BUILD_VERSION", "LC_VERSION_MIN", "platform"))
    ]
    excerpt = "; ".join(relevant[:12]) if relevant else "<none>"
    raise RuntimeError(f"{binary}: expected Mach-O platform {expected_platform}, saw: {excerpt}")


def verify_macos(runtimes_dir: Path) -> None:
    for tool in ("lipo", "otool", "nm"):
        if not shutil.which(tool):
            raise RuntimeError(f"'{tool}' is required for --mode macos")

    for rid, (arch, expected_platform) in APPLE_DYLIB_PLATFORMS.items():
        dylib = runtimes_dir / rid / "native" / "libe_sqlite3.dylib"
        archs = run_text(["lipo", "-archs", str(dylib)]).split()
        if arch not in archs:
            raise RuntimeError(f"{dylib}: expected arch {arch}, got {archs}")

        install_id = run_text(["otool", "-D", str(dylib)])
        if "@rpath/libe_sqlite3.dylib" not in install_id:
            raise RuntimeError(f"{dylib}: unexpected install_name:\n{install_id}")

        otool_l = run_text(["otool", "-L", str(dylib)])
        if not re.search(r"current version [1-9]\d*\.\d+\.\d+", otool_l):
            raise RuntimeError(f"{dylib}: missing non-zero Mach-O current version in otool -L:\n{otool_l}")

        load_cmds = run_text(["otool", "-l", str(dylib)])
        _assert_macho_platform(dylib, load_cmds, expected_platform)

        nm_out = run_text(["nm", "-gU", str(dylib)])
        missing_syms = [s for s in REQUIRED_EXPORTS if not re.search(rf"\b_{re.escape(s)}\b", nm_out)]
        if missing_syms:
            raise RuntimeError(f"{dylib}: missing defined symbols {missing_syms}")
        raw_bytes = dylib.read_bytes()
        if b"native library built from https://sqlite.org/" not in raw_bytes:
            raise RuntimeError(f"{dylib}: missing expected provenance fingerprint in Mach-O binary")
        print(f"[ok] Apple dylib {rid}: arch={arch}, platform={expected_platform}, install_name ok")

    for rid, (arch, expected_platform) in APPLE_STATIC_PLATFORMS.items():
        archive = runtimes_dir / rid / "native" / "e_sqlite3.a"
        archs = run_text(["lipo", "-archs", str(archive)]).split()
        if arch not in archs:
            raise RuntimeError(f"{archive}: expected arch {arch}, got {archs}")

        load_cmds = run_text(["otool", "-l", str(archive)])
        _assert_macho_platform(archive, load_cmds, expected_platform)

        nm_out = run_text(["nm", "-gU", str(archive)])
        missing_syms = [s for s in REQUIRED_EXPORTS if not re.search(rf"\b_{re.escape(s)}\b", nm_out)]
        if missing_syms:
            raise RuntimeError(f"{archive}: missing defined symbols {missing_syms}")
        if re.search(r"\b_sqlite3_load_extension\b", nm_out):
            raise RuntimeError(f"{archive}: unexpectedly defines _sqlite3_load_extension")
        raw_bytes = archive.read_bytes()
        if b"native library built from https://sqlite.org/" not in raw_bytes:
            raise RuntimeError(f"{archive}: missing expected provenance fingerprint in static archive")
        print(f"[ok] Apple static {rid}: arch={arch}, platform={expected_platform}, SQLITE_OMIT_LOAD_EXTENSION=1")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify binary headers, ABIs, alignment, and exports inside a .nupkg.")
    parser.add_argument("--nupkg", type=Path, required=True, help="Path to built .nupkg")
    parser.add_argument("--mode", choices=("portable", "linux", "macos"), required=True)
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="Only check native files present in --nupkg (for local single-OS smoke runs)",
    )
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="verify_nupkg_") as tmp:
        tmp_path = Path(tmp)
        with zipfile.ZipFile(args.nupkg, "r") as zf:
            if args.mode == "portable":
                verify_msbuild_targets_symmetry(zf, check_all=not args.allow_partial)
            for member in zf.infolist():
                if not member.filename.startswith("runtimes/"):
                    continue
                target = (tmp_path / member.filename).resolve()
                if tmp_path.resolve() not in target.parents:
                    raise RuntimeError(f"Blocked unsafe zip path: {member.filename}")
                zf.extract(member, tmp_path)

        runtimes_dir = tmp_path / "runtimes"
        if args.mode == "portable":
            verify_portable(runtimes_dir, check_all=not args.allow_partial)
        elif args.mode == "linux":
            verify_linux(runtimes_dir)
        elif args.mode == "macos":
            verify_macos(runtimes_dir)

    return 0


if __name__ == "__main__":
    sys.exit(main())
