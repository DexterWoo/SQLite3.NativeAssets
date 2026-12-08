# Blazor WebAssembly, iOS, and NativeAOT

## Blazor WebAssembly (`net8.0` – `net11.0`)

Both `build/net{8.0,9.0,10.0,11.0}/` and `buildTransitive/net{8.0,9.0,10.0,11.0}/` register `<NativeFileReference>` for the TFM-matched `runtimes/browser-wasm/nativeassets/netX.0/e_sqlite3.a` compiled with the matching .NET `wasm-tools` Emscripten toolchain (preventing Emscripten symbol/ABI mismatches).

- Works identically for both direct and transitive `PackageReference` consumers.
- Static archive `e_sqlite3.a` is stripped from `CopyLocal` / `ResolvedFileToPublish` so it is never leaked into published `wwwroot` output.
- Setting `<SQLite3NativeCopyMode>None</SQLite3NativeCopyMode>` also suppresses `<NativeFileReference>` injection.

Install the workload (`dotnet workload install wasm-tools`) and enable native relinking in your Blazor project:

```xml
<PropertyGroup>
  <WasmBuildNative>true</WasmBuildNative>
</PropertyGroup>
```

## iOS & iOS Simulator

Static archives (`ios-arm64`, `iossimulator-arm64`, `iossimulator-x64` — `e_sqlite3.a`, compiled with `SQLITE_OMIT_LOAD_EXTENSION=1`) are automatically linked by the .NET for iOS toolchain from `runtimes/<rid>/native/e_sqlite3.a` with no extra MSBuild configuration required.

## NativeAOT (`PublishAot=true`)

On **Windows, Linux, and macOS**, `SQLite3.NativeAssets` distributes dynamic shared libraries (`e_sqlite3.dll`, `libe_sqlite3.so`, `libe_sqlite3.dylib`) loaded via standard P/Invoke — do **not** add `<DirectPInvoke Include="e_sqlite3" />` on desktop/server targets (that setting applies only to static library linking).

Combine `<PublishAot>true</PublishAot>` with a single-RID publish (e.g. `dotnet publish -c Release -r linux-x64`) and `<SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>` so your build and publish directory contains only the AOT executable plus the single matching `e_sqlite3` library:

```xml
<PropertyGroup>
  <PublishAot>true</PublishAot>
  <SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>
</PropertyGroup>
```
