# Verifiable & Reproducible Builds

[← README](../README.md) · [MSBuild Guide](MSBUILD_GUIDE.md) · [WASM, iOS & NativeAOT](WASM_AND_AOT.md) · **Verifiable Builds**

![End-to-End Verifiable and Reproducible Supply Chain](assets/verifiable-pipeline.webp)

Every binary in `SQLite3.NativeAssets` traces back to one frozen upstream `sqlite.org` amalgamation archive and a public GitHub Actions run logged in Sigstore Rekor.

## 1. Five-Pillar Verification Matrix

| Claim | Verification Mechanism | Independent Party |
| :--- | :--- | :--- |
| **1. Genuine SQLite source** | Single `sqlite-amalgamation-*.zip` cross-checked across 4 sources, attested, and archived in the GitHub Release | `sqlite.org` · `github.com/sqlite/sqlite` |
| **2. Bit-for-bit reproducibility** | Built twice on separate fresh CI runners (`32/32` SHA-256 match required); locally rebuildable via `reproduce.py` | Independent rebuilders |
| **3. Authentic build provenance** | SLSA v1 attestations for `.nupkg`, `manifest.json`, `source .zip`, and all 32 binaries | GitHub OIDC · Sigstore Rekor |
| **4. NuGet.org byte parity** | Entry-for-entry SHA-256 match against GitHub Release + `dotnet nuget verify --all` | NuGet.org |
| **5. Runtime check-in identity** | `SELECT sqlite_source_id();` matches the verified 64-hex Fossil check-in across CI smoke suites | Your app at runtime |

## 2. Toolchains, ABI & Binary Hardening

All 32 binaries are compiled from one amalgamation snapshot and audited in CI by `scripts/verify_package_binaries.py`:

| Family | Artifact | ABI Floor | Enforced Hardening |
| :--- | :--- | :--- | :--- |
| **Windows** (`x64`, `x86`, `arm64`) | `e_sqlite3.dll` | Static `/MT` (`KERNEL32.dll` only) | `/guard:cf`, `/CETCOMPAT`, `/HIGHENTROPYVA`, `/NXCOMPAT`, `VS_VERSION_INFO` |
| **Linux glibc** (9 arches, `mips64el`) | `libe_sqlite3.so` | `glibc 2.17` (`2.19` ppc64le, `2.27` riscv64) | `zig cc 0.14.1`, Full RELRO, NX stack, hidden internals, ELF `.comment` |
| **Linux musl** (5 arches) | `libe_sqlite3.so` | Static `musl` (zero `GLIBC` refs) | `zig cc 0.14.1`, Full RELRO, NX stack, hidden internals, ELF `.comment` |
| **Android** (`arm64`, `arm`, `x64`, `x86`) | `libe_sqlite3.so` | NDK API 21 (Android 5.0+) | **16 KB page-aligned**, stack protector, Full RELRO, NX stack, ELF `.comment` |
| **macOS & MacCatalyst** | `libe_sqlite3.dylib` | `macOS 11.0+` / `MacABI 14.2+` | Hidden internals, Mach-O `current_version` & `__TEXT,__const` provenance |
| **iOS & Simulator** | `e_sqlite3.a` | `iOS 12.0+` (`ZERO_AR_DATE=1`) | Hidden internals, `OMIT_LOAD_EXTENSION=1`, `__TEXT,__const` provenance |
| **Browser WASM** (`net8.0`–`net11.0`) | `e_sqlite3.a` | Per-SDK `.NET wasm-tools` ABI | `THREADSAFE=0`, `OMIT_LOAD_EXTENSION=1`, `emar rcsD` provenance |

## 3. Verify & Reproduce Locally

```bash
git clone https://github.com/DexterWoo/SQLite3.NativeAssets && cd SQLite3.NativeAssets

# 1. End-to-end release audit (requires 'gh' CLI; fails closed if attestation is missing)
python scripts/verify_release.py --version 3.55.0.1 --all-files

# 2. Compare your local NuGet cache copy against the attested release
python scripts/verify_release.py --version 3.55.0.1 \
  --nupkg ~/.nuget/packages/sqlite3.nativeassets/3.55.0.1/sqlite3.nativeassets.3.55.0.1.nupkg

# 3. Verify any single deployed binary against Sigstore Rekor
gh attestation verify ./e_sqlite3.dll --repo DexterWoo/SQLite3.NativeAssets

# 4. Rebuild a platform from the attested release source archive and compare SHA-256
git checkout <commit-from-manifest.json>
python scripts/reproduce.py release --version 3.55.0.1 --platform linux          # Zig 0.14.1
python scripts/reproduce.py release --version 3.55.0.1 --platform wasm --tfm net10.0
```

> **Determinism scope**: SHA-256-pinned `Zig 0.14.1` reproduces all 14 Linux binaries bit-for-bit on any Linux `x64` host across time. Windows, Apple, Android, and WASM rebuilds match the compiler revision recorded in `manifest.json` (`reproduce.py` replays `commit`, `packageVersion`, and `buildUrl` automatically).

### Inspect Embedded Provenance Directly

```powershell
# Windows (PowerShell)
(Get-Item .\e_sqlite3.dll).VersionInfo | Select-Object FileVersion, FileDescription, Comments
```

```bash
readelf -p .comment ./libe_sqlite3.so                 # Linux & Android
strings -a ./libe_sqlite3.dylib | grep NativeAssets   # macOS & iOS
strings -a ./e_sqlite3.a | grep NativeAssets           # Browser WASM
```

## 4. Runtime Hardening (`SQLITE_DBCONFIG_DEFENSIVE`)

For drop-in parity with official `sqlite.org` DLLs, `SQLITE_ENABLE_DBPAGE_VTAB` and `SQLITE_USE_URI=1` are compiled in (extension loading remains disabled until `sqlite3_enable_load_extension` is explicitly called). When executing untrusted SQL, enable **Defensive Mode** (`1010`) so `sqlite_dbpage` stays strictly read-only:

```csharp
using Microsoft.Data.Sqlite;
using SQLitePCL;

public static void EnableDefensiveMode(SqliteConnection connection)
{
    const int SQLITE_DBCONFIG_DEFENSIVE = 1010;
    int rc = raw.sqlite3_db_config(connection.Handle!, SQLITE_DBCONFIG_DEFENSIVE, 1, out int enabled);
    if (rc != raw.SQLITE_OK || enabled != 1)
        throw new InvalidOperationException($"Failed to enable SQLITE_DBCONFIG_DEFENSIVE (rc={rc}).");
}
```
