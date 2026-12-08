# Blazor WebAssembly, iOS & NativeAOT

[← README](../README.md) · [MSBuild Guide](MSBUILD_GUIDE.md) · **WASM, iOS & NativeAOT** · [Verifiable Builds](VERIFIABLE_BUILDS.md)

## 1. Blazor WebAssembly (`net8.0` – `net11.0`)

Each `.NET` release ships a distinct Emscripten ABI. `SQLite3.NativeAssets` packages dedicated per-TFM archives (`runtimes/browser-wasm/nativeassets/net{8.0,9.0,10.0,11.0}/e_sqlite3.a`) built with `SQLITE_THREADSAFE=0`, `SQLITE_OMIT_LOAD_EXTENSION=1`, and full `FTS5` / `RTREE` / `GEOPOLY` / `SESSION` parity.

- **Direct & transitive parity**: Symmetric `build/<tfm>/` and `buildTransitive/<tfm>/` targets register `<NativeFileReference>` automatically.
- **Clean `wwwroot`**: `e_sqlite3.a` is linked at compile time and stripped from `CopyLocal` publish output.

### Setup

```bash
dotnet workload install wasm-tools
```

```xml
<Project Sdk="Microsoft.NET.Sdk.BlazorWebAssembly">
  <PropertyGroup>
    <TargetFramework>net10.0</TargetFramework>
    <WasmBuildNative>true</WasmBuildNative>
    <NoWarn>$(NoWarn);WASM0001</NoWarn>
  </PropertyGroup>

  <ItemGroup>
    <PackageReference Include="Microsoft.Data.Sqlite.Core" Version="11.0.0" />
    <PackageReference Include="SQLitePCLRaw.provider.e_sqlite3" Version="3.0.5" />
    <PackageReference Include="SQLite3.NativeAssets" Version="3.*" />
  </ItemGroup>
</Project>
```

```csharp
// Program.cs
SQLitePCL.raw.SetProvider(new SQLitePCL.SQLite3Provider_e_sqlite3());
```

> **Shared client projects without SQLite**: Set `<SQLite3NativeCopyMode>None</SQLite3NativeCopyMode>` to suppress `<NativeFileReference>` when `WasmBuildNative` is disabled.

## 2. iOS, Simulator & MacCatalyst

| Platform | RIDs | Artifact | Linking |
| :--- | :--- | :--- | :--- |
| **iOS Device** | `ios-arm64` | `e_sqlite3.a` | Static AOT (`iOS 12.0+`, `OMIT_LOAD_EXTENSION=1`) |
| **iOS Simulator** | `iossimulator-arm64`, `iossimulator-x64` | `e_sqlite3.a` | Static AOT (`OMIT_LOAD_EXTENSION=1`) |
| **MacCatalyst** | `maccatalyst-arm64`, `maccatalyst-x64` | `libe_sqlite3.dylib` | Dynamic `@rpath` (`MacABI 14.2+`) |

No extra MSBuild flags are required for `.NET for iOS` or `.NET MAUI`.

## 3. Desktop & Server NativeAOT (`PublishAot=true`)

Windows, Linux (`glibc` & `musl`), and macOS targets load `e_sqlite3` dynamically via P/Invoke — do **not** add `<DirectPInvoke Include="e_sqlite3" />`.

```xml
<PropertyGroup>
  <PublishAot>true</PublishAot>
  <SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>
</PropertyGroup>
```

```bash
dotnet publish -c Release -r win-x64          # <App>.exe + e_sqlite3.dll (KERNEL32.dll only)
dotnet publish -c Release -r linux-x64        # <App> + libe_sqlite3.so (glibc >= 2.17)
dotnet publish -c Release -r linux-musl-x64   # <App> + libe_sqlite3.so (Alpine / zero GLIBC)
dotnet publish -c Release -r osx-arm64        # <App> + libe_sqlite3.dylib
```
