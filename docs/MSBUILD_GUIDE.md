# MSBuild Copy & Layout Guide

[← README](../README.md) · **MSBuild Guide** · [WASM, iOS & NativeAOT](WASM_AND_AOT.md) · [Verifiable Builds](VERIFIABLE_BUILDS.md)

![MSBuild Native Asset Layout Modes](assets/msbuild-layouts.webp)

`SQLite3.NativeAssets` works out of the box (`Auto`) across direct and transitive `PackageReference` projects as well as `.NET Framework 4.7.1+`.

## 1. Default `Auto` Behavior

| Target | Build Command | Output Layout |
| :--- | :--- | :--- |
| **`.NET 5` – `.NET 11+`** | `dotnet build` / `publish` (no `-r`) | `runtimes/<rid>/native/<binary>` |
| **`.NET 5` – `.NET 11+`** | `dotnet build -r <rid>` / `publish -r <rid>` | Single `<binary>` for target RID |
| **`.NET Framework`** | `AnyCPU` (no concrete `PlatformTarget`) | `x64/`, `x86/`, `arm64/` (`ArchFolders`) |
| **`.NET Framework`** | `x64` / `x86` / `ARM64` (`Platform` or `PlatformTarget`) | `e_sqlite3.dll` in output root (`Flat`) |
| **`browser-wasm`** | `<WasmBuildNative>true</WasmBuildNative>` | Statically linked (`no wwwroot .a leak`) |
| **`.NET for iOS`** | Standard iOS build / publish | Statically linked (`e_sqlite3.a`) |

## 2. MSBuild Properties

| Property | Values | Default | Purpose |
| :--- | :--- | :--- | :--- |
| `SQLite3NativeCopyMode` | `Auto`, `Single` (`RuntimeOnly`), `All`, `None` | `Auto` | Select active RID only, all RIDs, or disable |
| `SQLite3NativeLayout` | `Auto`, `Flat`, `Runtimes`, `ArchFolders` | `Auto` | Override output folder structure |
| `SQLite3NativeRids` | `win-x64;linux-x64` (`\|` or `,` on CLI) | *(empty)* | Keep only listed RIDs on build & publish |

### Common Recipes

```xml
<!-- Single matching binary in output root -->
<PropertyGroup>
  <SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>
</PropertyGroup>
```

```xml
<!-- Ship only selected RIDs -->
<PropertyGroup>
  <SQLite3NativeRids>win-x64;win-arm64;linux-x64;linux-musl-x64</SQLite3NativeRids>
</PropertyGroup>
```

```xml
<!-- .NET Framework AnyCPU: switch from x64/x86/arm64 to runtimes/win-*/native/ -->
<PropertyGroup>
  <SQLite3NativeLayout>Runtimes</SQLite3NativeLayout>
</PropertyGroup>
```

```xml
<!-- Disable native copy (and browser-wasm NativeFileReference) -->
<PropertyGroup>
  <SQLite3NativeCopyMode>None</SQLite3NativeCopyMode>
</PropertyGroup>
```

```bash
# CLI tip: use '|' or ',' so shells do not split ';'
dotnet build -p:SQLite3NativeRids="win-x64|linux-x64|osx-arm64"
```

## 3. Distro & Versioned RID Fallback

Non-portable SDK and OS RIDs automatically resolve to packaged portable RIDs:

| Input RID | Resolved RID |
| :--- | :--- |
| `win10-x64`, `win11-arm64` | `win-x64`, `win-arm64` |
| `osx.15-arm64`, `macos-x64` | `osx-arm64`, `osx-x64` |
| `alpine.3.21-x64`, `alpine-arm64` | `linux-musl-x64`, `linux-musl-arm64` |
| `fedora.41-x64`, `rhel.9-arm64`, `ubuntu.24.04-x64`, `arch-x64`, `uos.20-mips64` | `linux-x64`, `linux-arm64`, `linux-mips64` |

## 4. `.NET Framework` Notes

- **`AnyCPU` + `PlatformTarget`**: Setting `Platform=AnyCPU` with `<PlatformTarget>x86</PlatformTarget>` (`Prefer32Bit=false`) automatically emits a single `win-x86` `e_sqlite3.dll` in the output root.
- **Intermediate class libraries**: If an `AnyCPU` class library is referenced by an `x64`-only `.exe`, set `<SQLite3NativeCopyMode>None</SQLite3NativeCopyMode>` in the class library so `x64/` + `x86/` + `arm64/` folders do not flow into the `.exe` output.
- **`SQLitePCLRaw` on `AnyCPU`**: `System.Data.SQLite` probes `x64/` and `x86/` automatically, whereas `SQLitePCLRaw.provider.e_sqlite3` uses bare `[DllImport("e_sqlite3")]`. Either set `<SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>`, or point Windows to the active subfolder before `SetProvider`:

```csharp
if (RuntimeInformation.FrameworkDescription.StartsWith(".NET Framework", StringComparison.OrdinalIgnoreCase))
{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool SetDllDirectory(string lpPathName);

    string arch = RuntimeInformation.ProcessArchitecture switch
    {
        Architecture.Arm64 => "arm64",
        Architecture.X86   => "x86",
        _                  => "x64",
    };
    SetDllDirectory(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, arch));
}
SQLitePCL.raw.SetProvider(new SQLitePCL.SQLite3Provider_e_sqlite3());
```

## 5. Troubleshooting

| Symptom | Fix |
| :--- | :--- |
| `DllNotFoundException` on NetFx `AnyCPU` + `Microsoft.Data.Sqlite` | Set `SQLite3NativeCopyMode=Single` or call `SetDllDirectory` above |
| `BadImageFormatException` (`0x8007000B`) | Match `PlatformTarget` bitness or remove hardcoded `SQLite3NativeRids` |
| `Flat cannot be used with multiple RIDs` | Pair `SQLite3NativeLayout=Flat` with `SQLite3NativeCopyMode=Single` |
| Blazor `WorkloadManifest.targets` `NativeFileReference` warning | Enable `<WasmBuildNative>true</WasmBuildNative>` or set `SQLite3NativeCopyMode=None` |
| Old layout files remain when re-running `dotnet build -o <dir>` | Clean `<dir>` or pass `--no-incremental` |
