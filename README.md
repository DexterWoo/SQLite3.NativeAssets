# SQLite3.NativeAssets

<!-- badges:start -->
[![NuGet Version](https://img.shields.io/nuget/v/SQLite3.NativeAssets.svg?logo=nuget)](https://www.nuget.org/packages/SQLite3.NativeAssets)
[![NuGet Downloads](https://img.shields.io/nuget/dt/SQLite3.NativeAssets.svg?logo=nuget)](https://www.nuget.org/packages/SQLite3.NativeAssets)
[![Build and Release](https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml/badge.svg)](https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml)
[![License: Unlicense / Public Domain](https://img.shields.io/badge/License-Public%20Domain%20%2F%20Unlicense-blue.svg)](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/LICENSE)
<!-- badges:end -->

Cross-platform native SQLite (`e_sqlite3`) NuGet package — a drop-in, always-up-to-date alternative to `SourceGear.sqlite3` for **System.Data.SQLite 2.0+** and **SQLitePCLRaw** (`Microsoft.Data.Sqlite`), automatically synchronized with upstream [sqlite.org](https://sqlite.org/) releases.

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

No extra initialization code is required — `System.Data.SQLite` 2.0+ discovers and loads `e_sqlite3` automatically on .NET (Core / 5+) as well as .NET Framework 4.7.1+ (both `AnyCPU` and platform-specific builds).

### 2. Migrating from `SourceGear.sqlite3`

Swap the package reference — no C# code changes needed:

```diff
 <ItemGroup>
-  <PackageReference Include="SourceGear.sqlite3" Version="3.53.4" />
+  <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
 </ItemGroup>
```

### 3. With `Microsoft.Data.Sqlite.Core` + `SQLitePCLRaw`

`SQLitePCLRaw.provider.e_sqlite3` is a managed-only P/Invoke bridge (it contains no native binaries); `SQLite3.NativeAssets` replaces `SourceGear.sqlite3` / `SQLitePCLRaw.lib.e_sqlite3` without pulling in `SQLitePCLRaw.bundle_e_sqlite3`.

```xml
<ItemGroup>
  <PackageReference Include="Microsoft.Data.Sqlite.Core" Version="11.0.0" />
  <PackageReference Include="SQLitePCLRaw.provider.e_sqlite3" Version="3.0.5" />
  <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
</ItemGroup>
```

*(For `Microsoft.Data.Sqlite.Core` 9.x on `SQLitePCLRaw.core` 2.x, pair it with `SQLitePCLRaw.provider.e_sqlite3` `2.1.11` instead of `3.x`.)*

Register the provider once at application startup (because `Microsoft.Data.Sqlite.Core` does not auto-initialize a `SQLitePCLRaw` bundle):

```csharp
SQLitePCL.raw.SetProvider(new SQLitePCL.SQLite3Provider_e_sqlite3());
```

> **Note for `.NET Framework` + `SQLitePCLRaw.provider.e_sqlite3`:** Unlike `System.Data.SQLite` 2.0+, `SQLitePCLRaw.provider.e_sqlite3` 3.x uses plain `[DllImport("e_sqlite3")]` without probing `x64\` / `x86\` / `runtimes\` subfolders on .NET Framework. Target a concrete platform (`x64`, `x86`, or `ARM64`), enable `<SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>`, or preload `e_sqlite3.dll` manually before opening a connection.

## Controlling Native Asset Copying (MSBuild)

By default (`Auto`), `.NET 5+` follows standard SDK rules and `.NET Framework 4.7.1+` copies `e_sqlite3.dll` to the output root (`Flat`) for concrete platforms or `x64\`, `x86\`, `arm64\` side-by-side (`ArchFolders`) for `AnyCPU`.

### Scenario Cheat Sheet

| What you want | Property to set | Output |
| :--- | :--- | :--- |
| Default behavior | *(none / `Auto`)* | `.NET 5+`: `runtimes/<rid>/native/` (or single RID on publish); `.NET Framework`: `Flat` (x64/x86/ARM64) or `ArchFolders` (`AnyCPU`) |
| Minimal output (only current/target arch) | `<SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>` | Single matching native binary in output root |
| Ship only specific RIDs side-by-side | `<SQLite3NativeRids>win-x64;linux-x64</SQLite3NativeRids>` | Only the listed RIDs copied on both build & publish |
| Use `runtimes\win-*\native\` on `.NET Framework AnyCPU` | `<SQLite3NativeLayout>Runtimes</SQLite3NativeLayout>` | `runtimes\win-{x64,x86,arm64}\native\e_sqlite3.dll` |
| Disable automatic copying completely | `<SQLite3NativeCopyMode>None</SQLite3NativeCopyMode>` | No `e_sqlite3` binaries copied |

### MSBuild Properties Reference

| Property | Supported Values | Default | Notes |
| :--- | :--- | :--- | :--- |
| `SQLite3NativeCopyMode` | `Auto`, `Single` (`RuntimeOnly`), `All`, `None` | `Auto` | `Single` / `RuntimeOnly` narrows output to one matching RID; `All` copies all architectures side-by-side. |
| `SQLite3NativeRids` | Semicolon-separated RIDs (e.g. `win-x64;win-arm64`) | *(empty)* | Trims unused binaries in both `dotnet build` and `dotnet publish` (on CLI, separate with `\|` or `%3B`). |
| `SQLite3NativeLayout` | `Auto`, `ArchFolders`, `Runtimes`, `Flat` | `Auto` | `ArchFolders`: `x64/`, `x86/`, `arm64/` (default for `.NET Framework AnyCPU`); `Runtimes`: `runtimes/<rid>/native/`; `Flat`: output root (single RID only). |

### Configuration Examples

```xml
<!-- Minimal output directory: keep only the single matching architecture -->
<PropertyGroup>
  <SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>
</PropertyGroup>
```

```xml
<!-- Multi-platform trimming: ship only Windows x64, Windows ARM64, and Linux x64 -->
<PropertyGroup>
  <SQLite3NativeRids>win-x64;win-arm64;linux-x64</SQLite3NativeRids>
</PropertyGroup>
```

```xml
<!-- .NET Framework AnyCPU: switch from x64/x86/arm64 folders to runtimes/ layout -->
<PropertyGroup>
  <SQLite3NativeLayout>Runtimes</SQLite3NativeLayout>
</PropertyGroup>
```

```xml
<!-- Disable automatic copying when providing e_sqlite3 externally -->
<PropertyGroup>
  <SQLite3NativeCopyMode>None</SQLite3NativeCopyMode>
</PropertyGroup>
```

## Blazor WebAssembly & iOS (Static Linking)

- **Blazor WebAssembly (`net8.0`, `net9.0`, `net10.0`, `net11.0`)**: `buildTransitive/net{8.0,9.0,10.0,11.0}/SQLite3.NativeAssets.targets` automatically registers `<NativeFileReference>` for the TFM-matched `runtimes/browser-wasm/nativeassets/netX.0/e_sqlite3.a` compiled with the exact .NET `wasm-tools` Emscripten toolchain (preventing Emscripten symbol/ABI mismatches). Install the workload (`dotnet workload install wasm-tools`) and enable native relinking in your Blazor project:

  ```xml
  <PropertyGroup>
    <WasmBuildNative>true</WasmBuildNative>
  </PropertyGroup>
  ```

- **iOS & iOS Simulator (`ios-arm64`, `iossimulator-arm64`, `iossimulator-x64`)**: Static archives (`e_sqlite3.a`, built with `SQLITE_OMIT_LOAD_EXTENSION=1`) are automatically linked by the .NET for iOS toolchain from `runtimes/<rid>/native/e_sqlite3.a` with no extra MSBuild configuration required.

## NativeAOT (`PublishAot=true`)

On **Windows, Linux, and macOS**, `SQLite3.NativeAssets` distributes dynamic shared libraries (`e_sqlite3.dll`, `libe_sqlite3.so`, `libe_sqlite3.dylib`) loaded via standard P/Invoke — do **not** add `<DirectPInvoke Include="e_sqlite3" />` on desktop/server targets (that setting applies only to static library linking).

Combine `<PublishAot>true</PublishAot>` with a single-RID publish (e.g. `dotnet publish -c Release -r linux-x64`) and `<SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>` so your build and publish directory contains only the AOT executable plus the single matching `e_sqlite3` library — ideal for compact CLIs, edge services, and local SQLite + FTS5 knowledge or memory stores:

```xml
<PropertyGroup>
  <PublishAot>true</PublishAot>
  <SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>
</PropertyGroup>
```

## Supported Platforms

| Family | Runtime Identifiers (RIDs) | Binary | Upstream Source |
| :--- | :--- | :--- | :--- |
| **Windows (x64, x86)** | `win-x64`, `win-x86` | `e_sqlite3.dll` | Official `sqlite.org` prebuilt DLL (SHA3-256 verified) |
| **Windows (ARM64)** | `win-arm64` | `e_sqlite3.dll` | Official amalgamation (MSVC ARM64, `/MT` static CRT — `KERNEL32.dll` only) |
| **Linux (glibc)** | `linux-x64`, `linux-x86`, `linux-arm64`, `linux-arm`, `linux-armel`, `linux-riscv64`, `linux-s390x`, `linux-ppc64le`, `linux-mips64` | `libe_sqlite3.so` | Official amalgamation (`zig cc`, glibc 2.17 / 2.19 / 2.27 ABI) |
| **Linux (musl)** | `linux-musl-x64`, `linux-musl-arm64`, `linux-musl-arm`, `linux-musl-riscv64`, `linux-musl-s390x` | `libe_sqlite3.so` | Official amalgamation (`zig cc`, musl) |
| **macOS** | `osx-x64`, `osx-arm64` | `libe_sqlite3.dylib` | Official amalgamation (Xcode) |
| **MacCatalyst** | `maccatalyst-x64`, `maccatalyst-arm64` | `libe_sqlite3.dylib` | Official amalgamation (Xcode) |
| **Android** | `android-arm64`, `android-arm`, `android-x64`, `android-x86` | `libe_sqlite3.so` | Official amalgamation (Android NDK API 21, 16 KB page-aligned) |
| **iOS** | `ios-arm64`, `iossimulator-arm64`, `iossimulator-x64` | `e_sqlite3.a` | Official amalgamation (Xcode) |
| **Browser WASM** | `browser-wasm` (`net8.0`, `net9.0`, `net10.0`, `net11.0`) | `e_sqlite3.a` | Official amalgamation (.NET `wasm-tools` Emscripten) |

> **Why `win-arm64` is compiled from the official amalgamation:** Upstream `sqlite.org` currently builds its prebuilt `sqlite-dll-win-arm64` zip with a different recipe from `win-x64`/`win-x86` — omitting `SQLITE_ENABLE_SESSION`, `SQLITE_ENABLE_PREUPDATE_HOOK`, and `SQLITE_ENABLE_RBU` (79 exported symbols, including `sqlite3session_*` / `sqlite3changeset_*` / `sqlite3changegroup_*` APIs bound by `System.Data.SQLite`). To guarantee full feature parity and zero migration regressions from `SourceGear.sqlite3`, `win-arm64` is built in CI from the SHA3-256-verified official `sqlite-amalgamation` using MSVC ARM64 with `/MT` static CRT (no Visual C++ Redistributable dependency — importing only `KERNEL32.dll`, identical to the official `win-x64` / `win-x86` DLLs). CI monitors upstream `sqlite-dll-win-arm64` on every build and will switch back to the official prebuilt binary once upstream reaches full parity.
>
> **Note on `.NET 11` and future `.NET 12+`:** Desktop, server, and mobile targets (`.dll`, `.so`, `.dylib`, iOS `.a`) work across all `.NET 5+` releases — including `.NET 11` and future `.NET 12+` — via the package's `netstandard2.0` assets and MSBuild targets. Only `browser-wasm` requires a TFM-matched static archive built against each released .NET SDK's Emscripten ABI (currently `net8.0` through `net11.0`).

## Compile Options

`win-arm64` and all non-Windows binaries are compiled from the official `sqlite.org` amalgamation using flags aligned with the official Windows `win-x64`/`win-x86` DLLs (preserving standard SQLite SQL defaults):

- `SQLITE_THREADSAFE=1` (`0` on `browser-wasm`)
- `SQLITE_ENABLE_COLUMN_METADATA`, `SQLITE_ENABLE_FTS3`, `SQLITE_ENABLE_FTS3_PARENTHESIS`, `SQLITE_ENABLE_FTS4`, `SQLITE_ENABLE_FTS5`
- `SQLITE_ENABLE_RTREE`, `SQLITE_ENABLE_GEOPOLY`, `SQLITE_ENABLE_MATH_FUNCTIONS`
- `SQLITE_ENABLE_SESSION`, `SQLITE_ENABLE_PREUPDATE_HOOK`, `SQLITE_ENABLE_SNAPSHOT`
- `SQLITE_ENABLE_BYTECODE_VTAB`, `SQLITE_ENABLE_DBPAGE_VTAB`, `SQLITE_ENABLE_DBSTAT_VTAB`, `SQLITE_ENABLE_STMTVTAB`
- `SQLITE_ENABLE_CARRAY`, `SQLITE_ENABLE_PERCENTILE`, `SQLITE_ENABLE_RBU`, `SQLITE_USE_URI=1`

See [`build/common-flags.txt`](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/build/common-flags.txt) for the exact flag list.

## Versioning

Package versions mirror the upstream SQLite version (`MAJOR.MINOR.PATCH`, e.g. `3.54.1`). If a packaging-only update is required for an existing SQLite release, a fourth segment is appended (e.g. `3.54.1.1`).

## Provenance & Verification

Every release publishes `SHA256SUMS.txt`, a binary manifest (`manifest.json`), and a GitHub Build Provenance Attestation. You can cryptographically verify any downloaded `.nupkg` using the GitHub CLI:

```bash
gh attestation verify SQLite3.NativeAssets.<version>.nupkg --repo DexterWoo/SQLite3.NativeAssets
```

## License

- **SQLite binaries**: Public Domain ([sqlite.org/copyright.html](https://sqlite.org/copyright.html)).
- **Build scripts and MSBuild packaging assets**: Dedicated to the Public Domain under [The Unlicense](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/LICENSE).
