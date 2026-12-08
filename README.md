# SQLite3.NativeAssets

<!-- badges:start -->
[![NuGet Version](https://img.shields.io/nuget/v/SQLite3.NativeAssets.svg?logo=nuget)](https://www.nuget.org/packages/SQLite3.NativeAssets)
[![NuGet Downloads](https://img.shields.io/nuget/dt/SQLite3.NativeAssets.svg?logo=nuget)](https://www.nuget.org/packages/SQLite3.NativeAssets)
[![Build and Release](https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml/badge.svg)](https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml)
[![License: Public Domain / Unlicense](https://img.shields.io/badge/License-Public%20Domain%20%2F%20Unlicense-blue.svg)](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/LICENSE)
<!-- badges:end -->

![SQLite3.NativeAssets — Drop-In e_sqlite3 Native Package for .NET](https://raw.githubusercontent.com/DexterWoo/SQLite3.NativeAssets/main/docs/assets/hero-banner.webp)

Drop-in `e_sqlite3` native binaries for **System.Data.SQLite 2.0+** and **Microsoft.Data.Sqlite**, automatically synced with [sqlite.org](https://sqlite.org/).

**Don't trust us — verify us.** 32 reproducible binaries compiled from one attested source snapshot and signed with Sigstore SLSA v1.

## Quick Start

### 1. `System.Data.SQLite` 2.0+

```xml
<ItemGroup>
  <PackageReference Include="System.Data.SQLite" Version="2.0.4" />
  <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
</ItemGroup>
```

Zero setup — loads automatically across `.NET 5+` and `.NET Framework 4.7.1+`.

### 2. Migrate from `SourceGear.sqlite3`

```diff
 <ItemGroup>
-  <PackageReference Include="SourceGear.sqlite3" Version="3.53.4" />
+  <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
 </ItemGroup>
```

### 3. `Microsoft.Data.Sqlite.Core` + `SQLitePCLRaw`

```xml
<ItemGroup>
  <PackageReference Include="Microsoft.Data.Sqlite.Core" Version="11.0.0" />
  <PackageReference Include="SQLitePCLRaw.provider.e_sqlite3" Version="3.0.5" />
  <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
</ItemGroup>
```

```csharp
// Call once at startup (for Microsoft.Data.Sqlite.Core 9.x, use provider 2.1.11)
SQLitePCL.raw.SetProvider(new SQLitePCL.SQLite3Provider_e_sqlite3());
```

## 32 Native Binaries Across 8 Platforms

![32 Native Binaries Across 8 Runtime Families](https://raw.githubusercontent.com/DexterWoo/SQLite3.NativeAssets/main/docs/assets/platform-matrix.webp)

- **100% flag & symbol parity**: Windows (`x64`/`x86`/`arm64`), Linux (`glibc`/`musl`), macOS, MacCatalyst, Android (`16 KB` aligned), iOS, and WASM — [`build/common-flags.txt`](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/build/common-flags.txt)
- **Static & AOT targets**: Blazor WebAssembly (`net8.0`–`net11.0`), `.NET for iOS`, and `PublishAot=true` — **[WASM, iOS & NativeAOT Guide →](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/WASM_AND_AOT.md)**

## MSBuild Output Control

![MSBuild Native Asset Layout Modes](https://raw.githubusercontent.com/DexterWoo/SQLite3.NativeAssets/main/docs/assets/msbuild-layouts.webp)

```xml
<!-- Optional: copy only the single matching target binary to the output root -->
<PropertyGroup>
  <SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>
</PropertyGroup>
```

- RID trimming (`SQLite3NativeRids`), layout overrides, distro RID fallback, and `.NET Framework` notes — **[MSBuild Copy & Layout Guide →](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/MSBUILD_GUIDE.md)**

## Verifiable & Reproducible Supply Chain

![End-to-End Verifiable and Reproducible Supply Chain](https://raw.githubusercontent.com/DexterWoo/SQLite3.NativeAssets/main/docs/assets/verifiable-pipeline.webp)

```bash
# Verify SLSA attestations, archived source .zip, NuGet.org parity, and upstream check-in
python scripts/verify_release.py --version <version> --all-files

# Verify any single deployed binary against Sigstore Rekor
gh attestation verify e_sqlite3.dll --repo DexterWoo/SQLite3.NativeAssets

# Rebuild a platform locally from the release source archive and compare SHA-256 bit-for-bit
python scripts/reproduce.py release --version <version> --platform linux   # or windows | android | apple | wasm
```

- 5-pillar evidence matrix, binary hardening audit, and `SQLITE_DBCONFIG_DEFENSIVE` guide — **[Verifiable Builds & Hardening →](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/VERIFIABLE_BUILDS.md)**

## Versioning & License

- **Versioning**: Tracks upstream SQLite (`3.55.0`); packaging-only revisions append a 4th segment (`3.55.0.1`).
- **License**: SQLite is [Public Domain](https://sqlite.org/copyright.html); build scripts and MSBuild targets use [The Unlicense](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/LICENSE).
