# SQLite3.NativeAssets

[![NuGet Version](https://img.shields.io/nuget/v/SQLite3.NativeAssets.svg?logo=nuget)](https://www.nuget.org/packages/SQLite3.NativeAssets)
[![NuGet Downloads](https://img.shields.io/nuget/dt/SQLite3.NativeAssets.svg?logo=nuget)](https://www.nuget.org/packages/SQLite3.NativeAssets)
[![Build and Release](https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml/badge.svg)](https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml)
[![License: Unlicense / Public Domain](https://img.shields.io/badge/License-Public%20Domain%20%2F%20Unlicense-blue.svg)](LICENSE)

Cross-platform native SQLite (`e_sqlite3`) NuGet package — a drop-in, always-up-to-date alternative to `SourceGear.sqlite3` for **System.Data.SQLite 2.0+** and **SQLitePCLRaw** (`Microsoft.Data.Sqlite`), automatically synchronized with upstream [sqlite.org](https://sqlite.org/) releases.

## Installation

### With `System.Data.SQLite` 2.0+

```xml
<ItemGroup>
  <PackageReference Include="System.Data.SQLite" Version="2.0.4" />
  <PackageReference Include="SQLite3.NativeAssets" Version="3.54.1" />
</ItemGroup>
```

### With `Microsoft.Data.Sqlite.Core` / `SQLitePCLRaw`

```xml
<ItemGroup>
  <PackageReference Include="Microsoft.Data.Sqlite.Core" Version="9.0.0" />
  <PackageReference Include="SQLitePCLRaw.provider.e_sqlite3" Version="2.1.11" />
  <PackageReference Include="SQLite3.NativeAssets" Version="3.54.1" />
</ItemGroup>
```

> **.NET Framework 4.7.1+**: Target a specific platform (`x64`, `x86`, or `ARM64`) so MSBuild copies the matching `e_sqlite3.dll` to your output directory. If your application loads `e_sqlite3.dll` manually in an `AnyCPU` build, set `<AllowAnyCpuSqliteNative>true</AllowAnyCpuSqliteNative>`.

## Supported Platforms

| Family | Runtime Identifiers (RIDs) | Binary | Upstream Source |
| :--- | :--- | :--- | :--- |
| **Windows** | `win-x64`, `win-x86`, `win-arm64` | `e_sqlite3.dll` | Official `sqlite.org` prebuilt DLL (SHA3-256 verified) |
| **Linux (glibc)** | `linux-x64`, `linux-x86`, `linux-arm64`, `linux-arm`, `linux-armel`, `linux-riscv64`, `linux-s390x`, `linux-ppc64le`, `linux-mips64` | `libe_sqlite3.so` | Official amalgamation (`zig cc`, glibc 2.17 / 2.27 ABI) |
| **Linux (musl)** | `linux-musl-x64`, `linux-musl-arm64`, `linux-musl-arm`, `linux-musl-riscv64`, `linux-musl-s390x` | `libe_sqlite3.so` | Official amalgamation (`zig cc`, musl) |
| **macOS** | `osx-x64`, `osx-arm64` | `libe_sqlite3.dylib` | Official amalgamation (Xcode) |
| **MacCatalyst** | `maccatalyst-x64`, `maccatalyst-arm64` | `libe_sqlite3.dylib` | Official amalgamation (Xcode) |
| **Android** | `android-arm64`, `android-arm`, `android-x64`, `android-x86` | `libe_sqlite3.so` | Official amalgamation (Android NDK API 21, 16 KB page-aligned) |
| **iOS** | `ios-arm64`, `iossimulator-arm64`, `iossimulator-x64` | `e_sqlite3.a` | Official amalgamation (Xcode) |
| **Browser WASM** | `browser-wasm` (`net8.0`, `net9.0`, `net10.0`) | `e_sqlite3.a` | Official amalgamation (.NET `wasm-tools` Emscripten) |

## Compile Options

Non-Windows binaries are compiled from the official `sqlite.org` amalgamation using flags aligned with the official Windows DLLs (preserving standard SQLite SQL defaults):

- `SQLITE_THREADSAFE=1` (`0` on `browser-wasm`)
- `SQLITE_ENABLE_COLUMN_METADATA`, `SQLITE_ENABLE_FTS3`, `SQLITE_ENABLE_FTS3_PARENTHESIS`, `SQLITE_ENABLE_FTS4`, `SQLITE_ENABLE_FTS5`
- `SQLITE_ENABLE_RTREE`, `SQLITE_ENABLE_GEOPOLY`, `SQLITE_ENABLE_MATH_FUNCTIONS`
- `SQLITE_ENABLE_SESSION`, `SQLITE_ENABLE_PREUPDATE_HOOK`, `SQLITE_ENABLE_SNAPSHOT`
- `SQLITE_ENABLE_BYTECODE_VTAB`, `SQLITE_ENABLE_DBPAGE_VTAB`, `SQLITE_ENABLE_DBSTAT_VTAB`, `SQLITE_ENABLE_STMTVTAB`
- `SQLITE_ENABLE_CARRAY`, `SQLITE_ENABLE_PERCENTILE`, `SQLITE_ENABLE_RBU`, `SQLITE_USE_URI=1`

See [`build/common-flags.txt`](build/common-flags.txt) for the exact flag list.

## Versioning

Package versions match the upstream SQLite version (`MAJOR.MINOR.PATCH`, e.g. `3.54.1`). If a packaging-only update is required for an existing SQLite release, a fourth segment is appended (e.g. `3.54.1.1`).

## Provenance & Verification

Every release publishes `SHA256SUMS.txt`, a binary manifest (`manifest.json`), and a GitHub Build Provenance Attestation. You can cryptographically verify any downloaded `.nupkg` using the GitHub CLI:

```bash
gh attestation verify SQLite3.NativeAssets.<version>.nupkg --repo DexterWoo/SQLite3.NativeAssets
```

## License

- **SQLite binaries**: Public Domain ([sqlite.org/copyright.html](https://sqlite.org/copyright.html)).
- **Build scripts and MSBuild packaging assets**: Dedicated to the Public Domain under [The Unlicense](LICENSE).
