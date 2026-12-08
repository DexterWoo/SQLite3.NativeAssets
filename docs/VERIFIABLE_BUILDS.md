# Verifiable & Reproducible Builds, Hardening, and Verification

![End-to-End Verifiable and Reproducible Supply Chain](assets/verifiable-pipeline.png)

Anyone can trace every binary in `SQLite3.NativeAssets` back to the exact upstream SQLite source archive and the exact build recipe that produced it, at any time, without having to trust this project. Each claim is backed by a party other than us:

| Claim | Evidence | Who vouches for it |
| :--- | :--- | :--- |
| **The source is genuine upstream SQLite and permanently archived** | Before anything is compiled, the amalgamation `.zip` is fetched once, cross-checked against `sqlite.org` SHA3-256 metadata, `SQLITE_SOURCE_ID` in `sqlite.org` [Fossil](https://sqlite.org/src) and [`github.com/sqlite/sqlite`](https://github.com/sqlite/sqlite), plus [`build/sqlite-source-lock.json`](https://github.com/DexterWoo/SQLite3.NativeAssets/blob/main/build/sqlite-source-lock.json) when pinned — and the exact `sqlite-amalgamation-*.zip` is attested and attached to the GitHub Release. | sqlite.org · github.com/sqlite/sqlite · GitHub Release archive |
| **The binaries are deterministic outputs of the recipe** | Every platform is built **twice on two separate fresh runners**. Packing only proceeds when all 32 binaries are **bit-for-bit identical**, and you can rebuild any platform locally from the archived release source (`reproduce.py` feeds the commit, package version, and CI run URL recorded in the attested `manifest.json` back into the build, because they are part of each binary's fingerprint). | Independent rebuilders (including you) |
| **The package and source archive came from this workflow at a specific commit** | SLSA v1 provenance attestations cover the `.nupkg`, `manifest.json`, `sqlite-amalgamation-*.zip`, **and all 32 individual native binaries**, permanently logged in the public Sigstore Rekor transparency log. | GitHub (OIDC signer) · Sigstore |
| **NuGet.org serves the same bytes** | The NuGet.org package is entry-for-entry identical to the attested GitHub Release apart from NuGet's own repository signature (`.signature.p7s`), which is verified via `dotnet nuget verify`. | NuGet.org |
| **The library your app loads is the verified check-in** | `SELECT sqlite_source_id();` returns the cross-verified check-in, asserted by CI across Windows (`x64`/`x86`/`ARM64`), Linux (`glibc`/`musl`), macOS, and Browser WASM. | Your app, at runtime |

## Platform Toolchains, ABI & Binary Hardening

Why all 32 binaries (including Windows) are compiled from the single SHA3-256-verified `sqlite-amalgamation`: building every target from one verified snapshot guarantees 100% compile-flag and exported-symbol parity (avoiding upstream `win-arm64` missing `SESSION`/`PREUPDATE_HOOK`/`RBU` exports), produces compact hardened Windows DLLs with zero Visual C++ Redistributable dependency (`KERNEL32.dll` only), and embeds native provenance metadata across all 32 binaries.

| Family | Binary | Toolchain, ABI & Hardening |
| :--- | :--- | :--- |
| **Windows** (`win-x64`, `win-x86`, `win-arm64`) | `e_sqlite3.dll` | MSVC `/O2 /MT /GL /LTCG /OPT:REF /OPT:ICF /Brepro /guard:cf` + `/GUARD:CF`, `/DYNAMICBASE`, `/NXCOMPAT`, `/HIGHENTROPYVA` (`x64`/`arm64`), `/CETCOMPAT` (`x64`/`x86`), `KERNEL32.dll` only, `VS_VERSION_INFO` |
| **Linux (glibc)** (`x64`, `x86`, `arm64`, `arm`, `armel`, `riscv64`, `s390x`, `ppc64le`, `mips64` / `mips64el`) | `libe_sqlite3.so` | `zig cc` `0.14.1`, glibc `2.17` / `2.19` / `2.27` ABI, `-fvisibility=hidden`, `-fno-semantic-interposition`, Full RELRO (`-Wl,-z,relro,-z,now`), NX stack (`-Wl,-z,noexecstack`), ELF `.comment` |
| **Linux (musl)** (`x64`, `arm64`, `arm`, `riscv64`, `s390x`) | `libe_sqlite3.so` | `zig cc` `0.14.1`, musl static libc, `-fvisibility=hidden`, `-fno-semantic-interposition`, Full RELRO, NX stack, ELF `.comment` |
| **macOS & MacCatalyst** (`osx-*`, `maccatalyst-*`) | `libe_sqlite3.dylib` | Xcode `clang`, `-fvisibility=hidden`, Mach-O `current_version`, `__TEXT,__const` provenance |
| **Android** (`arm64`, `arm`, `x64`, `x86`) | `libe_sqlite3.so` | Android NDK API 21, 16 KB page-aligned (`-Wl,-z,max-page-size=16384`), `-fvisibility=hidden`, `-fstack-protector-strong`, `-Wl,-Bsymbolic-functions`, Full RELRO, NX stack, ELF `.comment` |
| **iOS & Simulator** (`ios-arm64`, `iossimulator-*`) | `e_sqlite3.a` | Xcode `clang`, `-fvisibility=hidden`, `SQLITE_OMIT_LOAD_EXTENSION=1`, `ZERO_AR_DATE=1`, `__TEXT,__const` provenance |
| **Browser WASM** (`net8.0` – `net11.0`) | `e_sqlite3.a` | .NET `wasm-tools` Emscripten, `SQLITE_THREADSAFE=0`, `SQLITE_OMIT_LOAD_EXTENSION=1`, `emar rcsD` deterministic provenance |

> **Security note on official Windows DLL parity flags:** To maintain drop-in parity with official `sqlite.org` prebuilt binaries, `SQLITE_ENABLE_DBPAGE_VTAB` and `SQLITE_USE_URI=1` are enabled (and `sqlite3_load_extension` remains compiled in on desktop/Android, disabled by default until `sqlite3_enable_load_extension` is explicitly called). Applications executing untrusted SQL or accepting user-supplied connection file paths should enable `SQLITE_DBCONFIG_DEFENSIVE` on opened connections so `sqlite_dbpage` stays read-only.

## What Each Release Ships & Build Hygiene

Every GitHub Release attaches the `.nupkg`, `sqlite-amalgamation-*.zip`, `SHA256SUMS.txt`, and an attested `manifest.json` containing:

- the SHA-256 of the `.nupkg`, the archived `sqlite-amalgamation-*.zip` (plus its SHA3-256), and all 32 native binaries
- the upstream URL, SHA3-256, `SQLITE_SOURCE_ID`, and verification source URLs
- the exact compiler and SDK versions (MSVC and Windows SDK, SHA-256-pinned Zig `0.14.1`, Android NDK revision, Xcode and Apple SDKs, .NET Emscripten workload pack)
- the runner image versions, Git commit SHA, and CI run URL

All 32 binaries also carry an embedded provenance fingerprint (source archive URL, SHA3-256, commit, and the GitHub Actions run link).

**Build hygiene:**

- Runner OS families are fixed (`windows-2025-vs2026`, `ubuntu-26.04`, `macos-15` — no `*-latest`), and exact runner image and compiler versions are recorded in `manifest.json`.
- Every GitHub Action is pinned to a full commit SHA, and Dependabot keeps the pins current.
- The Zig toolchain (`0.14.1`) is pinned and verified by SHA-256.
- Builds are deterministic via MSVC `/Brepro`, `-ffile-prefix-map`, `ZERO_AR_DATE`, and `emar rcsD`.

## Verify a Release Yourself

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
