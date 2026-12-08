# Blazor WebAssembly, iOS & NativeAOT

[← README](../README.md) · [MSBuild Guide](MSBUILD_GUIDE.md) · **WASM, iOS & NativeAOT** · [Verifiable Builds](VERIFIABLE_BUILDS.md)

## 1. Blazor WebAssembly (net8.0 – net11.0)

Each `.NET` release ships its own Emscripten ABI. `SQLite3.NativeAssets` includes dedicated per-TFM archives (`runtimes/browser-wasm/nativeassets/net{8.0,9.0,10.0,11.0}/e_sqlite3.a`) compiled with `SQLITE_THREADSAFE=0`, `SQLITE_OMIT_LOAD_EXTENSION=1`, and full `FTS5` / `RTREE` / `GEOPOLY` / `SESSION` parity.

- **Direct & transitive projects**: Matching `build/<tfm>/` and `buildTransitive/<tfm>/` targets inject `<NativeFileReference>` automatically.
- **Clean publish output**: `e_sqlite3.a` links statically into `dotnet.native.wasm` without leaking into `wwwroot/_framework`.

### Project Configuration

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

If a shared project references `SQLite3.NativeAssets` transitively without enabling `WasmBuildNative`, set `<SQLite3NativeCopyMode>None</SQLite3NativeCopyMode>` to skip `<NativeFileReference>`.

## 2. iOS, Simulator & MacCatalyst

| Platform | RIDs | Artifact | Linking Mode |
| :--- | :--- | :--- | :--- |
| **iOS Device** | `ios-arm64` | `e_sqlite3.a` | Static AOT (`iOS 12.0+`, `OMIT_LOAD_EXTENSION=1`) |
| **iOS Simulator** | `iossimulator-arm64`, `iossimulator-x64` | `e_sqlite3.a` | Static AOT (`OMIT_LOAD_EXTENSION=1`) |
| **MacCatalyst** | `maccatalyst-arm64`, `maccatalyst-x64` | `libe_sqlite3.dylib` | Dynamic `@rpath` (`MacABI 14.2+`) |

No extra MSBuild properties are required for `.NET for iOS` or `.NET MAUI`.

## 3. Desktop & Server NativeAOT

Windows, Linux (`glibc` and `musl`), and macOS NativeAOT builds resolve `e_sqlite3` dynamically via P/Invoke — do **not** add `<DirectPInvoke Include="e_sqlite3" />`.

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
