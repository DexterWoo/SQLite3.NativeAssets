<p align="center">
  <img src="https://raw.githubusercontent.com/DexterWoo/SQLite3.NativeAssets/main/docs/assets/hero-banner.png" alt="SQLite3.NativeAssets — Drop-In e_sqlite3 Native Package for .NET" width="100%" />
</p>

<!-- badges:start -->
<p align="center">
  <a href="https://www.nuget.org/packages/SQLite3.NativeAssets"><img src="https://img.shields.io/nuget/v/SQLite3.NativeAssets.svg?logo=nuget" alt="NuGet Version" /></a>
  <a href="https://www.nuget.org/packages/SQLite3.NativeAssets"><img src="https://img.shields.io/nuget/dt/SQLite3.NativeAssets.svg?logo=nuget" alt="NuGet Downloads" /></a>
  <a href="https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml"><img src="https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml/badge.svg" alt="Build and Release" /></a>
  <a href="https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-Public%20Domain%20%2F%20Unlicense-blue.svg" alt="License" /></a>
</p>
<!-- badges:end -->

<p align="center">
  Drop-in, always-up-to-date native <code>e_sqlite3</code> binaries for <strong>System.Data.SQLite 2.0+</strong> &amp; <strong>Microsoft.Data.Sqlite</strong> — auto-synced with <a href="https://sqlite.org/">sqlite.org</a>.<br/>
  <strong>Don't trust us — verify us.</strong> 32 bit-for-bit reproducible binaries, 4-source upstream checks, archived source, and Sigstore SLSA v1 provenance.
</p>

## Quick Start

### 1. With `System.Data.SQLite` 2.0+

```xml
<ItemGroup>
  <PackageReference Include="System.Data.SQLite" Version="2.0.4" />
  <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
</ItemGroup>
```

No initialization code is needed — `System.Data.SQLite` 2.0+ loads `e_sqlite3` automatically across `.NET 5+` and `.NET Framework 4.7.1+`.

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

*(For `Microsoft.Data.Sqlite.Core` 9.x on `SQLitePCLRaw.core` 2.x, use `SQLitePCLRaw.provider.e_sqlite3` `2.1.11`.)* Call once at startup:

```csharp
SQLitePCL.raw.SetProvider(new SQLitePCL.SQLite3Provider_e_sqlite3());
```

## Platform Coverage, ABI & Compile Options

![32 Native Binaries Across 8 Runtime Families](https://raw.githubusercontent.com/DexterWoo/SQLite3.NativeAssets/main/docs/assets/platform-matrix.png)

- Exact compile flags: [`build/common-flags.txt`](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/build/common-flags.txt)
- Blazor WebAssembly (`net8.0`–`net11.0`), iOS static archives & NativeAOT (`PublishAot=true`): **[docs/WASM_AND_AOT.md](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/WASM_AND_AOT.md)**

## MSBuild Copy & Output Layouts

![MSBuild Native Asset Layout Modes](https://raw.githubusercontent.com/DexterWoo/SQLite3.NativeAssets/main/docs/assets/msbuild-layouts.png)

Full properties reference (`SQLite3NativeCopyMode`, `SQLite3NativeRids`, `SQLite3NativeLayout`), XML snippets & `.NET Framework` notes: **[docs/MSBUILD_GUIDE.md](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/MSBUILD_GUIDE.md)**.

## Verifiable & Reproducible Supply Chain

![End-to-End Verifiable and Reproducible Supply Chain](https://raw.githubusercontent.com/DexterWoo/SQLite3.NativeAssets/main/docs/assets/verifiable-pipeline.png)

```bash
# End-to-end verification (SLSA attestations, manifest, source archive, NuGet.org parity, upstream check-in)
python scripts/verify_release.py --version <version> --all-files

# Verify a single shipped DLL / .so / .dylib
gh attestation verify e_sqlite3.dll --repo DexterWoo/SQLite3.NativeAssets
```

Full 6-party evidence matrix, local byte-for-byte rebuild instructions (`reproduce.py`), hardening details & `SQLITE_DBCONFIG_DEFENSIVE` guidance: **[docs/VERIFIABLE_BUILDS.md](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/docs/VERIFIABLE_BUILDS.md)**.

## Versioning & License

- **Versioning**: Mirrors upstream SQLite (`MAJOR.MINOR.PATCH`, e.g. `3.55.0`; packaging-only revisions append a 4th digit, e.g. `3.55.0.1`).
- **License**: SQLite source & binaries are Public Domain ([sqlite.org/copyright.html](https://sqlite.org/copyright.html)); build scripts & MSBuild assets are dedicated under [The Unlicense](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/LICENSE).
