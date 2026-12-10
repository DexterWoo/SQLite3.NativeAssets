![SQLite3.NativeAssets — Verifiable e_sqlite3 Native Builds for .NET](https://raw.githubusercontent.com/DexterWoo/SQLite3.NativeAssets/main/docs/assets/hero-banner.webp)

<!-- badges:start -->
[![NuGet Version](https://img.shields.io/nuget/v/SQLite3.NativeAssets.svg?logo=nuget)](https://www.nuget.org/packages/SQLite3.NativeAssets)
[![NuGet Downloads](https://img.shields.io/nuget/dt/SQLite3.NativeAssets.svg?logo=nuget)](https://www.nuget.org/packages/SQLite3.NativeAssets)
[![Build and Release](https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml/badge.svg)](https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml)
[![License: Public Domain / Unlicense](https://img.shields.io/badge/License-Public%20Domain%20%2F%20Unlicense-blue.svg)](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/LICENSE)
<!-- badges:end -->

Native `e_sqlite3` builds of SQLite 3.55.0 for .NET. Each GitHub Release publishes the official [sqlite.org](https://sqlite.org/) amalgamation, all 32 binaries, and Sigstore attestations together, so anyone can verify the package or rebuild a platform and compare SHA-256 digests.

`USE_URI`, `dbstat`, `percentile()`, and `carray` are enabled by default. Browser WASM static libraries cover `net8.0` through `net11.0`, and native file copying can be trimmed or disabled with `SQLite3NativeRids` and `SQLite3NativeCopyMode`.

**[MSBuild & Trimming Guide](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/MSBUILD_GUIDE.md)** · **[Blazor WASM, iOS & NativeAOT](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/WASM_AND_AOT.md)** · **[Verifiable Builds & Hardening](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/VERIFIABLE_BUILDS.md)**

## Quick Start

### System.Data.SQLite 2.0+

```xml
<ItemGroup>
  <PackageReference Include="System.Data.SQLite" Version="2.0.4" />
  <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
</ItemGroup>
```

### Use this package instead of SourceGear.sqlite3

```diff
 <ItemGroup>
-  <PackageReference Include="SourceGear.sqlite3" Version="3.55.0" />
+  <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
 </ItemGroup>
```

This is a separate build with different compile options, not a byte-for-byte or behavior-identical replacement.

- Enabled here, and not in `SourceGear.sqlite3` 3.55.0: URI filenames (`USE_URI`), `dbstat`, `percentile()`, `carray`, `sqlite_dbpage`, RBU, and the statement/bytecode virtual tables.
- Enabled in `SourceGear.sqlite3` 3.55.0, and not here: foreign keys on by default (`DEFAULT_FOREIGN_KEYS=1`), double-quoted strings treated strictly as identifiers (`DQS=0`), and `LIKE` not matching BLOBs (`LIKE_DOESNT_MATCH_BLOBS`).
- When running untrusted SQL, enable `SQLITE_DBCONFIG_DEFENSIVE` so `sqlite_dbpage` stays read-only.
- `SQLitePCLRaw.bundle_e_sqlite3` 3.0.5 pulls package ID `SQLite`; reference `Microsoft.Data.Sqlite.Core`, `SQLitePCLRaw.provider.e_sqlite3`, and `SQLite3.NativeAssets` instead of that bundle.
- `System.Data.SQLite`'s native preloader (`UseSystemDataSQLiteNativePreloader=true`) looks in `runtimes/win-*/native/`, which requires `<SQLite3NativeLayout>Runtimes</SQLite3NativeLayout>` on .NET Framework `AnyCPU`.

### Microsoft.Data.Sqlite.Core

```xml
<ItemGroup>
  <PackageReference Include="Microsoft.Data.Sqlite.Core" Version="11.0.0" />
  <PackageReference Include="SQLitePCLRaw.provider.e_sqlite3" Version="3.0.5" />
  <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
</ItemGroup>
```

```csharp
// Call once at startup (for Microsoft.Data.Sqlite.Core 9.x, pair with provider 2.1.11)
SQLitePCL.raw.SetProvider(new SQLitePCL.SQLite3Provider_e_sqlite3());
```

## Supported Platforms

![32 Native Binaries Across 8 Runtime Families](https://raw.githubusercontent.com/DexterWoo/SQLite3.NativeAssets/main/docs/assets/platform-matrix.webp)

Compile definitions: [build/common-flags.txt](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/build/common-flags.txt) · Static linking & AOT: **[Blazor WASM, iOS & NativeAOT Guide →](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/WASM_AND_AOT.md)**

## MSBuild Output Control

![MSBuild Native Asset Layout Modes](https://raw.githubusercontent.com/DexterWoo/SQLite3.NativeAssets/main/docs/assets/msbuild-layouts.webp)

```xml
<PropertyGroup>
  <!-- Optional: copy only the active target binary, or restrict multi-RID output -->
  <SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>
  <!-- <SQLite3NativeRids>win-x64;linux-x64;osx-arm64</SQLite3NativeRids> -->
</PropertyGroup>
```

Property reference, RID trimming, distro fallback, and .NET Framework notes: **[MSBuild Copy & Layout Guide →](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/MSBUILD_GUIDE.md)**

## Verifiable Supply Chain

![End-to-End Verifiable and Reproducible Supply Chain](https://raw.githubusercontent.com/DexterWoo/SQLite3.NativeAssets/main/docs/assets/verifiable-pipeline.webp)

```bash
# Audit SLSA attestations, archived amalgamation .zip, NuGet.org parity, and Fossil check-in
python scripts/verify_release.py --version <version> --all-files

# Verify any deployed binary directly against Sigstore Rekor
gh attestation verify e_sqlite3.dll --repo DexterWoo/SQLite3.NativeAssets

# Rebuild a platform locally (linux | windows | android | apple | wasm) and compare SHA-256
python scripts/reproduce.py release --version <version> --platform linux
```

5-pillar verification matrix, binary hardening audit, and defensive SQL mode: **[Verifiable Builds & Hardening →](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/VERIFIABLE_BUILDS.md)**

## Versioning & License

- **Versioning**: Mirrors upstream SQLite (e.g. 3.55.0); packaging-only updates append a fourth segment (3.55.0.1).
- **License**: SQLite is in the [Public Domain](https://sqlite.org/copyright.html); build tooling and MSBuild targets use [The Unlicense](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/LICENSE).
