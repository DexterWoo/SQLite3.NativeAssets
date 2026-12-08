# SQLite3.NativeAssets

<!-- badges:start -->
[![NuGet Version](https://img.shields.io/nuget/v/SQLite3.NativeAssets.svg?logo=nuget)](https://www.nuget.org/packages/SQLite3.NativeAssets)
[![NuGet Downloads](https://img.shields.io/nuget/dt/SQLite3.NativeAssets.svg?logo=nuget)](https://www.nuget.org/packages/SQLite3.NativeAssets)
[![Build and Release](https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml/badge.svg)](https://github.com/DexterWoo/SQLite3.NativeAssets/actions/workflows/build-and-release.yml)
[![License: Unlicense / Public Domain](https://img.shields.io/badge/License-Public%20Domain%20%2F%20Unlicense-blue.svg)](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/LICENSE)
<!-- badges:end -->

Cross-platform native SQLite (`e_sqlite3`) NuGet package — a drop-in, always-up-to-date alternative to `SourceGear.sqlite3` for **System.Data.SQLite 2.0+** and **SQLitePCLRaw** (`Microsoft.Data.Sqlite`), automatically synchronized with upstream [sqlite.org](https://sqlite.org/) releases.

**Don't trust us — verify us.** Every binary is compiled from a single cross-verified `sqlite.org` amalgamation snapshot (archived verbatim in every GitHub Release), is **bit-for-bit reproducible**, and carries a public SLSA v1 provenance attestation. One command proves a release end-to-end — see [Verifiable & Reproducible Builds](#verifiable--reproducible-builds).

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

No extra initialization code is required — `System.Data.SQLite` 2.0+ discovers and loads `e_sqlite3` automatically on .NET (Core / 5+) as well as .NET Framework 4.7.1+ (both `AnyCPU` and concrete `Platform` / `PlatformTarget` builds).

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

By default (`Auto`), `.NET 5+` follows standard SDK rules and `.NET Framework 4.7.1+` copies `e_sqlite3.dll` to the output root (`Flat`) for concrete platforms (`Platform` or `PlatformTarget`) or `x64/`, `x86/`, `arm64/` side-by-side (`ArchFolders`) for `AnyCPU`. Versioned and distro-specific RIDs (such as `fedora.41-x64`, `alpine.3.21-x64`, `win10-x64`, or `osx.15-arm64`) automatically fall back to their matching portable RID (`linux-x64`, `linux-musl-x64`, `win-x64`, `osx-arm64`).

### Scenario Cheat Sheet

| What you want | Property to set | Output |
| :--- | :--- | :--- |
| Default behavior | *(none / `Auto`)* | `.NET 5+`: `runtimes/<rid>/native/` (or single RID on publish); `.NET Framework`: `Flat` (x64/x86/ARM64) or `ArchFolders` (`AnyCPU`) |
| Minimal output (only current/target arch) | `<SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>` | Single matching native binary in output root |
| Ship only specific RIDs side-by-side | `<SQLite3NativeRids>win-x64;linux-x64</SQLite3NativeRids>` | Only the listed RIDs copied on both build & publish |
| Use `runtimes/win-*/native/` on `.NET Framework AnyCPU` | `<SQLite3NativeLayout>Runtimes</SQLite3NativeLayout>` | `runtimes/win-{x64,x86,arm64}/native/e_sqlite3.dll` |
| Disable automatic copying (and WASM linking) | `<SQLite3NativeCopyMode>None</SQLite3NativeCopyMode>` | No `e_sqlite3` binaries copied or linked |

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
<!-- Disable automatic copying (and browser-wasm NativeFileReference injection) -->
<PropertyGroup>
  <SQLite3NativeCopyMode>None</SQLite3NativeCopyMode>
</PropertyGroup>
```

## Blazor WebAssembly & iOS (Static Linking)

- **Blazor WebAssembly (`net8.0`, `net9.0`, `net10.0`, `net11.0`)**: Both `build/net{8.0,9.0,10.0,11.0}/` and `buildTransitive/net{8.0,9.0,10.0,11.0}/` register `<NativeFileReference>` for the TFM-matched `runtimes/browser-wasm/nativeassets/netX.0/e_sqlite3.a` compiled with the matching .NET `wasm-tools` Emscripten toolchain (working identically for direct and transitive `PackageReference` consumers without leaking `e_sqlite3.a` into published `wwwroot` output). Install the workload (`dotnet workload install wasm-tools`) and enable native relinking in your Blazor project:

  ```xml
  <PropertyGroup>
    <WasmBuildNative>true</WasmBuildNative>
  </PropertyGroup>
  ```

- **iOS & iOS Simulator (`ios-arm64`, `iossimulator-arm64`, `iossimulator-x64`)**: Static archives (`e_sqlite3.a`, built with `SQLITE_OMIT_LOAD_EXTENSION=1`) are automatically linked by the .NET for iOS toolchain from `runtimes/<rid>/native/e_sqlite3.a` with no extra MSBuild configuration required.

## NativeAOT (`PublishAot=true`)

On **Windows, Linux, and macOS**, `SQLite3.NativeAssets` distributes dynamic shared libraries (`e_sqlite3.dll`, `libe_sqlite3.so`, `libe_sqlite3.dylib`) loaded via standard P/Invoke — do **not** add `<DirectPInvoke Include="e_sqlite3" />` on desktop/server targets (that setting applies only to static library linking).

Combine `<PublishAot>true</PublishAot>` with a single-RID publish (e.g. `dotnet publish -c Release -r linux-x64`) and `<SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>` so your build and publish directory contains only the AOT executable plus the single matching `e_sqlite3` library:

```xml
<PropertyGroup>
  <PublishAot>true</PublishAot>
  <SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>
</PropertyGroup>
```

## Supported Platforms

| Family | Runtime Identifiers (RIDs) | Binary | Upstream Source |
| :--- | :--- | :--- | :--- |
| **Windows** | `win-x64`, `win-x86`, `win-arm64` | `e_sqlite3.dll` | Official amalgamation (MSVC `/MT /GL /LTCG /guard:cf /CETCOMPAT` + `VERSIONINFO`, `KERNEL32.dll` only) |
| **Linux (glibc)** | `linux-x64`, `linux-x86`, `linux-arm64`, `linux-arm`, `linux-armel`, `linux-riscv64`, `linux-s390x`, `linux-ppc64le`, `linux-mips64` (`mips64el`) | `libe_sqlite3.so` | Official amalgamation (`zig cc`, glibc 2.17 / 2.19 / 2.27 ABI, Full RELRO + NX stack, ELF `.comment` provenance) |
| **Linux (musl)** | `linux-musl-x64`, `linux-musl-arm64`, `linux-musl-arm`, `linux-musl-riscv64`, `linux-musl-s390x` | `libe_sqlite3.so` | Official amalgamation (`zig cc`, musl, Full RELRO + NX stack, ELF `.comment` provenance) |
| **macOS** | `osx-x64`, `osx-arm64` | `libe_sqlite3.dylib` | Official amalgamation (Xcode, hidden internal symbols, Mach-O `current_version` + provenance) |
| **MacCatalyst** | `maccatalyst-x64`, `maccatalyst-arm64` | `libe_sqlite3.dylib` | Official amalgamation (Xcode, hidden internal symbols, Mach-O `current_version` + provenance) |
| **Android** | `android-arm64`, `android-arm`, `android-x64`, `android-x86` | `libe_sqlite3.so` | Official amalgamation (Android NDK API 21, 16 KB page-aligned, Full RELRO + NX stack, ELF `.comment` provenance) |
| **iOS** | `ios-arm64`, `iossimulator-arm64`, `iossimulator-x64` | `e_sqlite3.a` | Official amalgamation (Xcode, `SQLITE_OMIT_LOAD_EXTENSION=1`, Mach-O provenance) |
| **Browser WASM** | `browser-wasm` (`net8.0`, `net9.0`, `net10.0`, `net11.0`) | `e_sqlite3.a` | Official amalgamation (.NET `wasm-tools` Emscripten, `emar rcsD` deterministic provenance) |

> **Why all binaries (including Windows) are compiled from the official amalgamation:** Building every target from one SHA3-256-verified official `sqlite-amalgamation` snapshot guarantees 100% compile-flag and exported-symbol parity across `win-x64`, `win-x86`, `win-arm64`, Linux, macOS, Android, iOS, and WASM (avoiding upstream `win-arm64` missing `SESSION`/`PREUPDATE_HOOK`/`RBU` exports), produces compact hardened Windows DLLs via MSVC `/O2 /MT /GL /LTCG /guard:cf` with zero Visual C++ Redistributable dependency (`KERNEL32.dll` only), and embeds deterministic version & source-hash provenance metadata across all 32 binaries.
>
> **Note on `.NET 11` and future `.NET 12+`:** Desktop, server, and mobile targets (`.dll`, `.so`, `.dylib`, iOS `.a`) work across all `.NET 5+` releases — including `.NET 11` and future `.NET 12+` — via the package's `netstandard2.0` assets and MSBuild targets. Only `browser-wasm` requires a TFM-matched static archive built against each released .NET SDK's Emscripten ABI (currently `net8.0` through `net11.0`).

## Compile Options

All binaries across every platform are compiled from the official `sqlite.org` amalgamation using one consistent set of compile flags (preserving standard SQLite SQL defaults):

- `SQLITE_THREADSAFE=1` (`0` on `browser-wasm`)
- `SQLITE_ENABLE_COLUMN_METADATA`, `SQLITE_ENABLE_FTS3`, `SQLITE_ENABLE_FTS3_PARENTHESIS`, `SQLITE_ENABLE_FTS4`, `SQLITE_ENABLE_FTS5`
- `SQLITE_ENABLE_RTREE`, `SQLITE_ENABLE_GEOPOLY`, `SQLITE_ENABLE_MATH_FUNCTIONS`
- `SQLITE_ENABLE_SESSION`, `SQLITE_ENABLE_PREUPDATE_HOOK`, `SQLITE_ENABLE_SNAPSHOT`
- `SQLITE_ENABLE_BYTECODE_VTAB`, `SQLITE_ENABLE_DBPAGE_VTAB`, `SQLITE_ENABLE_DBSTAT_VTAB`, `SQLITE_ENABLE_STMTVTAB`
- `SQLITE_ENABLE_CARRAY`, `SQLITE_ENABLE_PERCENTILE`, `SQLITE_ENABLE_RBU`, `SQLITE_USE_URI=1`

See [`build/common-flags.txt`](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/build/common-flags.txt) for the exact flag list.

> **Security note on official Windows DLL parity flags:** To maintain drop-in parity with official `sqlite.org` prebuilt binaries, `SQLITE_ENABLE_DBPAGE_VTAB` and `SQLITE_USE_URI=1` are enabled (and `sqlite3_load_extension` remains compiled in on desktop/Android, disabled by default until `sqlite3_enable_load_extension` is explicitly called). Applications executing untrusted SQL or accepting user-supplied connection file paths should enable `SQLITE_DBCONFIG_DEFENSIVE` on opened connections so `sqlite_dbpage` stays read-only.

## Versioning

Package versions mirror the upstream SQLite version (`MAJOR.MINOR.PATCH`, e.g. `3.55.0`). If a packaging-only update is required for an existing SQLite release, a fourth segment is appended (e.g. `3.55.0.1`).

## Verifiable & Reproducible Builds

Anyone can trace every binary in this package back to the exact upstream SQLite source archive and the exact build recipe that produced it, at any time, without having to trust this project. Each claim is backed by a party other than us:

| Claim | Evidence | Who vouches for it |
| :--- | :--- | :--- |
| **The source is genuine upstream SQLite and permanently archived** | Before anything is compiled, the amalgamation `.zip` is fetched once, cross-checked against `sqlite.org` SHA3-256 metadata, `SQLITE_SOURCE_ID` in `sqlite.org` [Fossil](https://sqlite.org/src) and [`github.com/sqlite/sqlite`](https://github.com/sqlite/sqlite), plus [`build/sqlite-source-lock.json`](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/build/sqlite-source-lock.json) when pinned — and the exact `sqlite-amalgamation-*.zip` is attested and attached to the GitHub Release. | sqlite.org · github.com/sqlite/sqlite · GitHub Release archive |
| **The binaries are deterministic outputs of the recipe** | Every platform is built **twice on two separate fresh runners**. Packing only proceeds when all 32 binaries are **bit-for-bit identical**, and you can rebuild any platform locally from the archived release source (`reproduce.py` feeds the commit, package version, and CI run URL recorded in the attested `manifest.json` back into the build, because they are part of each binary's fingerprint). | Independent rebuilders (including you) |
| **The package and source archive came from this workflow at a specific commit** | SLSA v1 provenance attestations cover the `.nupkg`, `manifest.json`, `sqlite-amalgamation-*.zip`, **and all 32 individual native binaries**, permanently logged in the public Sigstore Rekor transparency log. | GitHub (OIDC signer) · Sigstore |
| **NuGet.org serves the same bytes** | The NuGet.org package is entry-for-entry identical to the attested GitHub Release apart from NuGet's own repository signature (`.signature.p7s`), which is verified via `dotnet nuget verify`. | NuGet.org |
| **The library your app loads is the verified check-in** | `SELECT sqlite_source_id();` returns the cross-verified check-in, asserted by CI across Windows (`x64`/`x86`/`ARM64`), Linux (`glibc`/`musl`), macOS, and Browser WASM. | Your app, at runtime |

**What each release ships and records.** Every GitHub Release attaches the `.nupkg`, `sqlite-amalgamation-*.zip`, `SHA256SUMS.txt`, and an attested `manifest.json` containing:

- the SHA-256 of the `.nupkg`, the archived `sqlite-amalgamation-*.zip` (plus its SHA3-256), and all 32 native binaries
- the upstream URL, SHA3-256, `SQLITE_SOURCE_ID`, and verification source URLs
- the exact compiler and SDK versions (MSVC and Windows SDK, SHA-256-pinned Zig `0.14.1`, Android NDK revision, Xcode and Apple SDKs, .NET Emscripten workload pack)
- the runner image versions, Git commit SHA, and CI run URL

All 32 binaries also carry an embedded provenance fingerprint (source archive URL, SHA3-256, commit, and the GitHub Actions run link): Windows `VS_VERSION_INFO`, ELF `.comment` on Linux and Android, Mach-O `__TEXT,__const` on Apple platforms, and static archive provenance in Browser WASM `e_sqlite3.a`.

**Build hygiene:**

- Runner OS families are fixed (`windows-2025-vs2026`, `ubuntu-26.04`, `macos-15` — no `*-latest`), and exact runner image and compiler versions are recorded in `manifest.json`.
- Every GitHub Action is pinned to a full commit SHA, and Dependabot keeps the pins current.
- The Zig toolchain (`0.14.1`) is pinned and verified by SHA-256.
- Builds are deterministic via MSVC `/Brepro`, `-ffile-prefix-map`, `ZERO_AR_DATE`, and `emar rcsD`.

### Verify a release yourself

```bash
git clone https://github.com/DexterWoo/SQLite3.NativeAssets && cd SQLite3.NativeAssets

# One command: SLSA attestations, manifest, archived source .zip, NuGet.org parity + signature, upstream check-in
python scripts/verify_release.py --version <version> --all-files

# Also compare the exact .nupkg in your own NuGet cache
python scripts/verify_release.py --version <version> \
  --nupkg ~/.nuget/packages/sqlite3.nativeassets/<version>/sqlite3.nativeassets.<version>.nupkg
```

Verify a single binary you shipped (for example, a DLL from your app's output folder):

```bash
gh attestation verify e_sqlite3.dll --repo DexterWoo/SQLite3.NativeAssets
```

Rebuild a platform from the attested release source archive and compare it bit-for-bit with `manifest.json` (matching the compiler version recorded in `manifest.json`):

```bash
git checkout <commit from manifest.json>
python scripts/reproduce.py release --version <version> --platform linux     # or windows | android | apple | wasm
```

Re-check the upstream source independently:

```bash
python scripts/verify_upstream_source.py --version <sqlite-version>
```

> **Note:** Releases from `3.55.0.1` onward include the archived `sqlite-amalgamation-*.zip` asset, provenance fingerprints across all 32 binaries (including WASM), and `--platform wasm` reproduction support.

## License

- **SQLite source and binaries**: Public Domain ([sqlite.org/copyright.html](https://sqlite.org/copyright.html)).
- **Build scripts and MSBuild packaging assets**: Dedicated to the Public Domain under [The Unlicense](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/LICENSE).
