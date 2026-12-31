# Getting started with Yugo and OttoText

**Human Note**: These instructions are human-followable but it might be easier to ask an agent to compile and install Ottotext for you.

Build and install the Yugo compiler, use it to compile a small program, then
build OttoText, the inspector, and OttoFont. The host instructions below
require **macOS 26 or newer on Apple Silicon**, with Xcode 26 or newer (or
matching Command Line Tools), to build and run the Yugo compiler. For Linux
hosts, see [Building and running on Linux](linux.md).

Yugo is the programming language and `yugoc` is its compiler and project build
driver. OttoText 2 and OttoFont are written in Yugo. **Use CMake to build Yugo,
then use `yugoc build` to build OttoText.**

## Get the source and host tools

The examples use the following directories for Yugo and OttoText. Adjust
the paths to match your checkouts.

```sh
YUGO_SOURCE="$HOME/src/yugolang"
OTTOTEXT_SOURCE="$HOME/src/ottotext2"
```

Clone the public [Yugo repository](https://github.com/serjective/yugo) if
you don't already have a checkout or a complete source archive.

```sh
mkdir -p "$HOME/src"
git clone https://github.com/serjective/yugo.git "$YUGO_SOURCE"
```

Make sure `OTTOTEXT_SOURCE` points to the root of your OttoText checkout or
extracted source archive.

The Yugo directory must contain `CMakeLists.txt`, `CMakePresets.json`, `stdlib/`,
`runtime/` and `tools/`, including binary assets supplied with the source. The
OttoText directory must include `yugo.toml`, `build.yugo`, `src/`, `ottofont/`,
`native/`, `shaders/`, `tools/`, and `tests/fonts/`. Keep these trees intact.

Install Apple's command-line tools if needed:

```sh
xcode-select --install
```

The default macOS build of OttoText compiles Metal kernels, including for
the command-line tools. Run `xcrun -sdk macosx metal --version` to check
that the Metal compiler is available. If it's missing, select Xcode 26 or
newer and install Apple's [Metal toolchain](https://developer.apple.com/documentation/xcode/downloading-and-installing-additional-xcode-components).

```sh
xcodebuild -downloadComponent metalToolchain
```

Install [Homebrew](https://brew.sh/) using its current instructions, then install
the dependencies. Yugo requires **LLVM and Clang 22.x**. Use the versioned
[LLVM 22](https://formulae.brew.sh/formula/llvm@22) and
[LLD 22](https://formulae.brew.sh/formula/lld@22) packages so a future Homebrew
upgrade does not select an unsupported LLVM major version:

```sh
brew install cmake ninja llvm@22 lld@22

YUGO_LLVM_PREFIX="$(brew --prefix llvm@22)"
YUGO_LLD_PREFIX="$(brew --prefix lld@22)"
export PATH="$YUGO_LLVM_PREFIX/bin:$YUGO_LLD_PREFIX/bin:$(brew --prefix)/bin:$PATH"

cmake --version
xcrun --show-sdk-path
```

Use CMake 3.28 or newer. Yugo itself requires a C++20 compiler and a
standard library with floating-point `std::from_chars` and `std::to_chars`;
Apple's implementation requires the macOS 26 toolchain and deployment target.
The selected LLVM libraries provide Yugo's native code generator.

Keep this shell open for the commands below. The variables and `PATH` setting
apply to this shell; recreate them if you start another terminal. If you plan to
run the optional FreeType comparison tests later, also install `pkgconf` and
`freetype` (`brew install pkgconf freetype`). They are not required to build or
use OttoText, `ottoinspect`, or `ottofont`.

## Build Yugo

Configure and build the native Release toolchain, including its binding generator:

```sh
cd "$YUGO_SOURCE"
cmake --preset release \
  -DCMAKE_OSX_DEPLOYMENT_TARGET=26.0 \
  -DLLVM_DIR="$YUGO_LLVM_PREFIX/lib/cmake/llvm" \
  -DClang_DIR="$YUGO_LLVM_PREFIX/lib/cmake/clang" \
  -DYUGO_ELF_LINKER="$YUGO_LLD_PREFIX/bin/ld.lld"
cmake --build --preset release --parallel 2

YUGOC="$YUGO_SOURCE/build/release/yugoc"
"$YUGOC" --version
ctest --preset release -R '^yugo_(async|borrow)_policy_tests$'
```

Two build jobs limit memory use; increase the count if your host has room.
The default configuration fetches Catch2 3.8.1 for compiler tests, so initial
configuration needs network access unless its source is supplied locally.
`ctest --preset release` runs the full set registered for the Release policy;
the command above is a shorter policy check.

The build produces `yugoc`, `yugo-bindgen`, `yugo-lsp`, `yugodbg` and runtime
archives under `build/release/`. The Release preset requires borrow checking
and disables user async. Keep these defaults for this workflow. A frontend-only
Yugo build cannot compile OttoText's native executables or generate C bindings
for the inspector.

The compiler's Release build and a program's Release build are separate choices.
This step optimizes the compiler. `yugoc build --release` later selects the
OttoText Release profile.

### Install Yugo for general use

You can use the source-tree executable directly, or install the complete
toolchain into a directory you own:

```sh
cmake --install "$YUGO_SOURCE/build/release" --prefix "$HOME/.local/yugo"
export PATH="$HOME/.local/yugo/bin:$PATH"
yugoc --version
```

Add the `PATH` line to your shell configuration to retain it in later sessions.
Keep the installed `bin/` and `lib/` layout together: the compiler needs its
standard library, runtime, build API and binding generator. Copying `yugoc`
alone is not a complete installation. Keep the LLVM libraries it links against
installed too.

The remaining examples use the explicit `YUGOC` variable, so a shell alias or
another compiler on `PATH` cannot change which compiler they invoke.

## Use Yugo

In a directory for your own examples, save this as `hello.yugo`:

```yugo
func main() {
    print("Hello from Yugo!")
}
```

Check it, interpret it, and compile and run it:

```sh
"$YUGOC" --check hello.yugo
"$YUGOC" --interpret hello.yugo
"$YUGOC" --run hello.yugo
```

The last two commands print `Hello from Yugo!`. `--check` reports diagnostics
without producing an executable; `--run` compiles and executes a temporary native
program. The interpreter has a work budget and does not support every native
service, including C calls.

To keep an executable:

```sh
"$YUGOC" --profile=release hello.yugo -o hello
./hello
```

`--profile=release` selects the program's Release semantics, including wrapping
ordinary integer arithmetic. `-O2` alone selects optimization without changing
the arithmetic profile.

For a project with a manifest, create a new directory through the compiler:

```sh
"$YUGOC" new hello_project
cd hello_project
"$YUGOC" run
"$YUGOC" test
```

The scaffold includes `yugo.toml`; it has no tests until you add `@test`
functions. Use `yugoc --help` for compiler commands. Yugo's
[build guide](https://github.com/serjective/yugo/blob/master/docs_public/building.md)
covers Linux setup and optional tools. Its
[project build reference](https://github.com/serjective/yugo/blob/master/docs_public/yugo-build-system.html)
describes project builds. These files are also included under `docs_public/`
in the Yugo source tree.

## Build OttoText, the inspector, and OttoFont

Return to the OttoText checkout:

```sh
cd "$OTTOTEXT_SOURCE"
```

### Live mode (default)

Use the compiler you built (or installed to `$HOME/.local/yugo/bin/yugoc`)
directly — no extra configuration file or snapshot is required:

```sh
YUGOC="$YUGO_SOURCE/build/release/yugoc"
"$YUGOC" build --release
"$YUGOC" build ottoinspect ottofont --release
```

`yugoc build --release` builds the command-line programs (`otto`, `ottoshape`,
and `otto-font`) into `build/release/`. The second command builds the two
desktop apps (`ottoinspect` and `ottofont`), which are on-request targets so
headless builds need no window system.

- `ottoinspect` compiles its Metal shaders with the selected `yugoc` and generates its C
  bindings with Clang 22 (using the Clang Yugo was built with, unless you pass
  `--clang /path/to/clang`).
- `ottofont` checks its pregenerated window bindings into the repository, so it
  builds without Clang 22.

### Pin a Yugo snapshot

This optional setup keeps a project on the same toolchain while you rebuild
Yugo. From the OttoText root, run the following after a native Yugo build
finishes. The script uses Bash and either `sha256sum` or `shasum`.

```sh
bash scripts/snapshot_toolchain.sh --source "$YUGO_SOURCE" --output build/toolchain
```

The script copies the compiler, binding generator, runtimes, standard library
and build API from the Yugo checkout. For a different build directory, add
`--binaries path/relative/to/checkout`. The default is `build/release`.

Copy the printed settings, including the actual SHA-256 digest, into
`yugo.local.toml` at the OttoText root. Merge entries into existing tables
if you already have local settings. Git ignores this file and `build/`.

```toml
[options]
toolchain-mode = "snapshot"

[toolchain.ottotext]
path = "build/toolchain"
snapshot-sha256 = "<64 hex digits printed by the script>"
```

Yugo verifies the manifest and the files it lists before using them. The
snapshot supplies the compiler for programs, shaders and core tests, plus
the binding generator. Invoke its own compiler to pin the build planner too.

```sh
YUGOC="$PWD/build/toolchain/bin/yugoc"
"$YUGOC" build --release
"$YUGOC" test --release core
```

To update the pin, choose a fresh output directory and replace both the path
and digest. The script refuses to overwrite an existing directory. To try a
different compiler once, invoke it with `--option toolchain-mode=live` on
`build` or `test`. Remove the local mode setting to return to live by default.

### Useful build commands

| Command | Purpose |
| --- | --- |
| `"$YUGOC" build` | Build Debug CLI programs in `build/debug/` |
| `"$YUGOC" build --release` | Build Release CLI programs (`otto`, `ottoshape`, `otto-font`) |
| `"$YUGOC" build ottoinspect ottofont --release` | Build the inspector and OttoFont glyph editor |
| `"$YUGOC" build --list` | List normal and on-request targets |
| `"$YUGOC" test --release core` | Run the core unit tests |
| `"$YUGOC" test --list` | List all test suites and labels |
| `"$YUGOC" build --plan` | Inspect the planned actions and tests |

## Programs

The executables below live in `build/release/`:

| Executable | Purpose |
| --- | --- |
| `otto` | Lay out and render text (PNG, SVG, PDF), render SRT/WebVTT subtitles, and list OpenType features |
| `ottoshape` | Shape one run of text and print visual-order glyph IDs, advances, and offsets |
| `otto-font` | List installed system font families (`--list`) or match a font file by family and style |
| `ottoinspect` | Desktop window to inspect text, scripts, fonts, OpenType features, variable axes, and effects |
| `ottofont` | Desktop glyph editor for UFO 3, TrueType, OpenType, WOFF/WOFF2, Designspace, Glyphs, and Fontra |

## Try it out

These examples use the fonts bundled in `tests/fonts/` and need no external
downloads.

Render mixed-script text (Latin, Ottoman Turkish in Nastaliq, Simplified
Chinese, and Cyrillic) to a PNG:

```sh
build/release/otto render 'İstanbul عثمانلی ۱۴۵۳ — 北京，Скопје.' \
  tests/fonts/source-sans/SourceSans3-Regular.ttf \
  tests/fonts/nastaliq/NotoNastaliqUrdu-Regular.ttf \
  tests/fonts/source-han/SourceHanSansSC-Regular.otf \
  --size 48 --width 800 --output build/mixed.png
```

Render styled caption text with outline, glow, and a rounded box:

```sh
build/release/otto render 'Golden
waffles' tests/fonts/source-sans/SourceSans3-Regular.ttf \
  --size 64 --bold --align center --gradient ffe060,ff4060 \
  --outline 2 --glow 12 --glow-color ff8040 \
  --box 201030e0 --box-padding 20,8 --box-radius 16 \
  --output build/effects.png
```

Open the interactive inspector:

```sh
build/release/ottoinspect \
  tests/fonts/nastaliq/NotoNastaliqUrdu-Regular.ttf \
  tests/fonts/source-sans/SourceSans3VF-Upright.otf \
  tests/fonts/devanagari/NotoSansDevanagari-Regular.ttf \
  tests/fonts/source-han/SourceHanSansTC-Regular.otf
```

Open OttoFont on a bundled font (or with no arguments to start a new font):

```sh
build/release/ottofont tests/fonts/NotoNaskhArabic-Regular.ttf
```

## Run tests

The core suite runs with the selected Yugo toolchain and standard shell tools.
Building the programs, pinning a snapshot and running this suite require no Python.

```sh
"$YUGOC" test --release --jobs 6 core
```

Install Python 3.11 or newer for the broader validation suite (`brew install python`):

```sh
"$YUGOC" test --release --jobs 6
```

- Test labels are `core`, `text`, `scripts`, `drawing`, `fonts`, `data`,
  `ottofont`, `inspector`, and `windows`. Pass one or more labels or test names
  to run a subset.
- If FreeType (`freetype2` via `pkg-config`) is not installed, add
  `--option freetype=false` to skip the FreeType comparison tests.
- The `ottofont` validation suites use [uv](https://docs.astral.sh/uv/) and are
  skipped automatically when `uv` is not installed.
- Reference shaping tests use HarfBuzz (`hb-shape` and `hb-raster`).
- On macOS, the live `windows` tests open real windows and only run when
  requested explicitly with `"$YUGOC" test --release windows`.

## Troubleshooting

| Symptom | Action |
| --- | --- |
| LLVM version or Clang package error during Yugo configuration | Select the LLVM 22 and Clang 22 CMake directories explicitly. |
| `yugo-bindgen`, standard library, or build API is missing | Build or install the complete Yugo toolchain and keep its `bin/` and `lib/` layout together. |
| `ottoinspect` cannot find Clang 22 for C bindings | Pass `--clang "$YUGO_LLVM_PREFIX/bin/clang"` to `yugoc build ottoinspect --release`. |
| Metal shader step fails during `ottoinspect` build | Check that the selected native `yugoc` supports `--emit-msl`, `--emit-gpu-header` and `--emit-gpu-reflection`. |
| `freetype2` not found during `yugoc test` | Install `pkgconf` and `freetype`, or pass `--option freetype=false`. |
| Snapshot is missing or verification fails | Check the path and digest in `yugo.local.toml`, or create a new snapshot in a fresh directory. |
| Executable missing under `build/release/` | Run `"$YUGOC" build --release` for CLI tools or `"$YUGOC" build ottoinspect ottofont --release` for the desktop apps. |

For project overview and screenshots, see the [README](../README.md).
