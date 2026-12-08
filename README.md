# SQLite3.NativeAssets

<!-- badges:start -->
[![NuGet Version](https://img.shields.io/nuget/v/SQLite3.NativeAssets.svg?logo=nuget)](https://www.nuget.org/packages/SQLite3.NativeAssets)
[![NuGet Downloads](https://img.shields.io/nuget/dt/SQLite3.NativeAssets.svg?logo=nuget)](https://www.nuget.org/packages/SQLite3.NativeAssets)
[![Build and Release](https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml/badge.svg)](https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml)
[![License: Unlicense / Public Domain](https://img.shields.io/badge/License-Public%20Domain%20%2F%20Unlicense-blue.svg)](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/LICENSE)
<!-- badges:end -->

Cross-platform native SQLite (`e_sqlite3`) NuGet package — a drop-in, always-up-to-date alternative to `SourceGear.sqlite3` for **System.Data.SQLite 2.0+** and **SQLitePCLRaw** (`Microsoft.Data.Sqlite`), automatically synchronized with upstream [sqlite.org](https://sqlite.org/) releases.

**Don't trust us — verify us.** Every binary is compiled from one cross-verified `sqlite.org` amalgamation snapshot (archived verbatim in every GitHub Release), is **bit-for-bit reproducible**, and carries a public Sigstore SLSA v1 provenance attestation. See [Verifiable & Reproducible Builds](#verifiable--reproducible-builds).

## Quick Start

### 1. With `System.Data.SQLite` 2.0+

```bash
dotnet add package System.Data.SQLite
dotnet add package SQLite3.NativeAssets
```

```xml
<ItemGroup>
  <PackageReference Include="System.Data.SQLite" Version="2.0.4" />
  <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
</ItemGroup>
```

No initialization code is needed — `System.Data.SQLite` 2.0+ discovers and loads `e_sqlite3` automatically on `.NET 5+` and `.NET Framework 4.7.1+`.

### 2. Migrating from `SourceGear.sqlite3`

```diff
 <ItemGroup>
-  <PackageReference Include="SourceGear.sqlite3" Version="3.53.4" />
+  <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
 </ItemGroup>
```

### 3. With `Microsoft.Data.Sqlite.Core` + `SQLitePCLRaw`

```xml
<ItemGroup>
  <PackageReference Include="Microsoft.Data.Sqlite.Core" Version="11.0.0" />
  <PackageReference Include="SQLitePCLRaw.provider.e_sqlite3" Version="3.0.5" />
  <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
</ItemGroup>
```

*(For `Microsoft.Data.Sqlite.Core` 9.x on `SQLitePCLRaw.core` 2.x, use `SQLitePCLRaw.provider.e_sqlite3` `2.1.11`.)* Register the provider once at startup:

```csharp
SQLitePCL.raw.SetProvider(new SQLitePCL.SQLite3Provider_e_sqlite3());
```

## Supported Platforms

All 32 binaries (`.dll`, `.so`, `.dylib`, `.a`) are compiled from a single cross-verified `sqlite.org` amalgamation snapshot with aligned feature flags and embedded provenance fingerprints.

| Family | Runtime Identifiers (RIDs) | Binary |
| :--- | :--- | :--- |
| **Windows** | `win-x64`, `win-x86`, `win-arm64` | `e_sqlite3.dll` |
| **Linux (glibc)** | `linux-x64`, `linux-x86`, `linux-arm64`, `linux-arm`, `linux-armel`, `linux-riscv64`, `linux-s390x`, `linux-ppc64le`, `linux-mips64` | `libe_sqlite3.so` |
| **Linux (musl)** | `linux-musl-x64`, `linux-musl-arm64`, `linux-musl-arm`, `linux-musl-riscv64`, `linux-musl-s390x` | `libe_sqlite3.so` |
| **macOS & MacCatalyst** | `osx-x64`, `osx-arm64`, `maccatalyst-x64`, `maccatalyst-arm64` | `libe_sqlite3.dylib` |
| **Android** *(16 KB aligned)* | `android-arm64`, `android-arm`, `android-x64`, `android-x86` | `libe_sqlite3.so` |
| **iOS** | `ios-arm64`, `iossimulator-arm64`, `iossimulator-x64` | `e_sqlite3.a` |
| **Browser WASM** | `browser-wasm` (`net8.0`, `net9.0`, `net10.0`, `net11.0`) | `e_sqlite3.a` |

> Desktop, server, and mobile targets work on all `.NET 5+` releases (including `.NET 11` and future `.NET 12+`). Only `browser-wasm` requires a TFM-matched static archive.

## MSBuild Copy & Layout Control

By default (`Auto`), `.NET 5+` uses standard SDK native asset rules (with automatic fallback from distro/versioned RIDs like `fedora.41-x64`, `alpine.3.21-x64`, or `win10-x64`), while `.NET Framework 4.7.1+` copies `Flat` (`e_sqlite3.dll`) for concrete `Platform` / `PlatformTarget` builds and `ArchFolders` (`x64/`, `x86/`, `arm64/`) for `AnyCPU`.

| Goal | Property |
| :--- | :--- |
| Copy only the single matching architecture | `<SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>` |
| Ship only specific RIDs side-by-side | `<SQLite3NativeRids>win-x64;linux-x64</SQLite3NativeRids>` |
| Use `runtimes/win-*/native/` on `.NET Framework AnyCPU` | `<SQLite3NativeLayout>Runtimes</SQLite3NativeLayout>` |
| Disable automatic copying (and WASM linking) | `<SQLite3NativeCopyMode>None</SQLite3NativeCopyMode>` |

Full properties reference, XML examples, and `.NET Framework` + `SQLitePCLRaw` notes: **[docs/msbuild.md](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/msbuild.md)**.

## Blazor WebAssembly, iOS & NativeAOT

- **Blazor WebAssembly (`net8.0`–`net11.0`)**: Install `wasm-tools` and set `<WasmBuildNative>true</WasmBuildNative>`; matching `e_sqlite3.a` is statically linked automatically via `build/` and `buildTransitive/` without leaking into `wwwroot`.
- **iOS / iOS Simulator**: Static archives (`SQLITE_OMIT_LOAD_EXTENSION=1`) are linked automatically by the .NET for iOS SDK.
- **NativeAOT (`PublishAot=true`)**: Pair with single-RID publish and `<SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>`; do **not** add `<DirectPInvoke Include="e_sqlite3" />` on desktop/server targets.

Details & project snippets: **[docs/static-linking-and-aot.md](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/static-linking-and-aot.md)**.

## Compile Options

All targets compile with aligned options (`SQLITE_THREADSAFE=1`, `0` on WASM): `FTS3`/`3_PARENTHESIS`/`4`/`5`, `RTREE`, `GEOPOLY`, `MATH_FUNCTIONS`, `COLUMN_METADATA`, `SESSION`, `PREUPDATE_HOOK`, `SNAPSHOT`, `RBU`, `CARRAY`, `PERCENTILE`, `BYTECODE_VTAB`, `DBPAGE_VTAB`, `DBSTAT_VTAB`, `STMTVTAB`, and `SQLITE_USE_URI=1`. See [`build/common-flags.txt`](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/build/common-flags.txt).

## Verifiable & Reproducible Builds

- **4-source upstream check + archived source**: Amalgamation SHA3-256 and `SQLITE_SOURCE_ID` are cross-verified against `sqlite.org`, Fossil, `github.com/sqlite/sqlite`, and `build/sqlite-source-lock.json`, and the `.zip` is archived in the GitHub Release.
- **Bit-for-bit reproducible**: Every platform builds twice on separate fresh runners; packing requires all 32 binaries to match identically.
- **SLSA v1 attestations**: Cover the `.nupkg`, `manifest.json`, archived source `.zip`, and every individual native binary in Sigstore Rekor, plus entry-for-entry parity with NuGet.org.

```bash
# End-to-end verification (attestations, manifest, source archive, NuGet.org parity, upstream check-in)
python scripts/verify_release.py --version <version> --all-files

# Verify a single shipped DLL / .so / .dylib
gh attestation verify e_sqlite3.dll --repo DexterWoo/SQLite3.NativeAssets
```

Full evidence chain, compiler hardening matrix (PE `/guard:cf`/`/CETCOMPAT`, ELF Full RELRO + NX stack), and local rebuild steps: **[docs/verifiable-builds.md](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/verifiable-builds.md)**.

## Versioning & License

- **Versioning**: Mirrors upstream SQLite (`MAJOR.MINOR.PATCH`, e.g. `3.55.0`; packaging-only revisions append a 4th digit, e.g. `3.55.0.1`).
- **License**: SQLite source & binaries are Public Domain ([sqlite.org/copyright.html](https://sqlite.org/copyright.html)); build scripts & MSBuild assets are dedicated under [The Unlicense](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/LICENSE).
