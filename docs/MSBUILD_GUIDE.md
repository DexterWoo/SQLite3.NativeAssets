# Controlling Native Asset Copying (MSBuild)

![MSBuild Native Asset Layout Modes](assets/msbuild-layouts.png)

By default (`Auto`), `.NET 5+` follows standard SDK rules and `.NET Framework 4.7.1+` copies `e_sqlite3.dll` to the output root (`Flat`) for concrete platforms (`Platform` or `PlatformTarget`) or `x64/`, `x86/`, `arm64/` side-by-side (`ArchFolders`) for `AnyCPU`.

Versioned and distro-specific RIDs (such as `fedora.41-x64`, `alpine.3.21-x64`, `win10-x64`, or `osx.15-arm64`) automatically fall back to their matching portable RID (`linux-x64`, `linux-musl-x64`, `win-x64`, `osx-arm64`).

## Scenario Cheat Sheet

| What you want | Property to set | Output |
| :--- | :--- | :--- |
| Default behavior | *(none / `Auto`)* | `.NET 5+`: `runtimes/<rid>/native/` (or single RID on publish); `.NET Framework`: `Flat` (x64/x86/ARM64) or `ArchFolders` (`AnyCPU`) |
| Minimal output (only current/target arch) | `<SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>` | Single matching native binary in output root |
| Ship only specific RIDs side-by-side | `<SQLite3NativeRids>win-x64;linux-x64</SQLite3NativeRids>` | Only the listed RIDs copied on both build & publish |
| Use `runtimes/win-*/native/` on `.NET Framework AnyCPU` | `<SQLite3NativeLayout>Runtimes</SQLite3NativeLayout>` | `runtimes/win-{x64,x86,arm64}/native/e_sqlite3.dll` |
| Disable automatic copying (and WASM linking) | `<SQLite3NativeCopyMode>None</SQLite3NativeCopyMode>` | No `e_sqlite3` binaries copied or linked |

## MSBuild Properties Reference

| Property | Supported Values | Default | Notes |
| :--- | :--- | :--- | :--- |
| `SQLite3NativeCopyMode` | `Auto`, `Single` (`RuntimeOnly`), `All`, `None` | `Auto` | `Single` / `RuntimeOnly` narrows output to one matching RID; `All` copies all architectures side-by-side. |
| `SQLite3NativeRids` | Semicolon-separated RIDs (e.g. `win-x64;win-arm64`) | *(empty)* | Trims unused binaries in both `dotnet build` and `dotnet publish` (on CLI, separate with `\|` or `%3B`). |
| `SQLite3NativeLayout` | `Auto`, `ArchFolders`, `Runtimes`, `Flat` | `Auto` | `ArchFolders`: `x64/`, `x86/`, `arm64/` (default for `.NET Framework AnyCPU`); `Runtimes`: `runtimes/<rid>/native/`; `Flat`: output root (single RID only). |

## Configuration Examples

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

## `.NET Framework` Notes

- **AnyCPU + `PlatformTarget`**: Both `Platform` and `PlatformTarget` are reconciled on `.NET Framework`. Setting `Platform=AnyCPU` with `PlatformTarget=x86` and `Prefer32Bit=false` automatically switches from `ArchFolders` to a single `win-x86` `e_sqlite3.dll` in the output root.
- **`SQLitePCLRaw.provider.e_sqlite3` on `.NET Framework`**: Unlike `System.Data.SQLite` 2.0+, `SQLitePCLRaw.provider.e_sqlite3` uses plain `[DllImport("e_sqlite3")]` without probing `x64/` / `x86/` / `runtimes/` subfolders on `.NET Framework`. Target a concrete platform (`x64`, `x86`, or `ARM64`), set `<SQLite3NativeCopyMode>Single</SQLite3NativeCopyMode>`, or preload `e_sqlite3.dll` manually before opening a connection.
