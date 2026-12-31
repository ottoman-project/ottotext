# Building and running on Linux

On x86-64 Linux, OttoText builds all command-line tools (`otto`, `ottoshape`,
`otto-font`) as well as the GTK 4 desktop apps (`ottoinspect` and `ottofont`).
On ARM64 Linux, the headless CPU command-line path is supported.

All shaping and rendering on Linux runs on the CPU. Metal GPU rendering and
opt-in Metal GPU shaping are macOS-only.

## Install dependencies

First build and install Yugo for Linux following Yugo's
[build guide](https://github.com/serjective/yugo/blob/master/docs_public/building.md)
(also included under `docs_public/building.md` in the Yugo source tree).

Then install a C compiler, `pkg-config`, and the development files for
Fontconfig 2.14 or newer (required for the CLI tools) and GTK 4.14 or newer
(required for `ottoinspect` and `ottofont`).

### Fedora

```sh
sudo dnf install gcc clang pkgconf-pkg-config fontconfig-devel gtk4-devel
```

### Debian and Ubuntu

```sh
sudo apt install gcc clang pkg-config libfontconfig-dev libgtk-4-dev
```

For optional test suites:

- The broader validation suite uses Python 3.11 or newer. Builds, snapshot
  creation and the `core` suite run without Python.
- **FreeType comparison tests:** `freetype-devel` (Fedora) or `libfreetype-dev`
  (Debian/Ubuntu). Without it, pass `--option freetype=false` when running tests.
- **Window input tests (`inspector_events`, `ottofont_events`):** these drive a
  virtual display using `xvfb-run`, `libX11`, and `libXtst`. Install
  `xorg-x11-server-Xvfb libX11-devel libXtst-devel` on Fedora, or
  `xvfb libx11-dev libxtst-dev` on Debian/Ubuntu.
- **OttoFont validation suites:** install [uv](https://docs.astral.sh/uv/); tests
  that need it are skipped automatically when it is absent.

## Build

From the OttoText repository root:

```sh
# Command-line tools (otto, ottoshape, otto-font)
yugoc build --release

# Desktop inspector and OttoFont glyph editor (GTK 4)
yugoc build ottoinspect ottofont --release
```

`ottoinspect` generates its C bindings with Clang 22 (the one Yugo was built
with). If Yugo does not find a suitable Clang 22 automatically, pass it
explicitly:

```sh
yugoc build ottoinspect --release --clang /usr/bin/clang-22
```

`ottofont` keeps its generated window bindings in the repository and does not
require Clang 22.

By default, builds and tests use the invoking Yugo toolchain. To
[pin a snapshot](getting-started.md#pin-a-yugo-snapshot) of a native Linux
Yugo build, run the following from the OttoText root.

```sh
bash scripts/snapshot_toolchain.sh --source /path/to/yugolang --output build/toolchain
```

Copy the printed settings into the ignored `yugo.local.toml`. Use
`build/toolchain/bin/yugoc build --release` to run the planner from the
snapshot too. Pass `--option toolchain-mode=live` to use the invoking
compiler for a single build or test run.

## Try it out

Render a mixed-script PNG using the bundled fonts:

```sh
build/release/otto render 'İstanbul عثمانلی ۱۴۵۳ — 北京，Скопје.' \
  tests/fonts/source-sans/SourceSans3-Regular.ttf \
  tests/fonts/nastaliq/NotoNastaliqUrdu-Regular.ttf \
  tests/fonts/source-han/SourceHanSansSC-Regular.otf \
  --size 48 --width 800 --output build/mixed.png
```

Launch the GTK 4 inspector or OttoFont:

```sh
build/release/ottoinspect \
  tests/fonts/nastaliq/NotoNastaliqUrdu-Regular.ttf \
  tests/fonts/source-sans/SourceSans3VF-Upright.otf

build/release/ottofont tests/fonts/NotoNaskhArabic-Regular.ttf
```

In both desktop apps on Linux, use **Ctrl** in place of **Command** and **Alt**
in place of **Option**. To open a UFO folder in OttoFont, use
**File > Open UFO Folder…** (or pick any file inside the folder).

## Checks

```sh
yugoc test --release --jobs 6 core
yugoc test --release --jobs 6 --option freetype=false
```

To run the desktop window tests on a virtual display (requires `xvfb-run`,
`libX11`, and `libXtst`):

```sh
yugoc test --release windows
```

For macOS setup, general Yugo installation, and program overview, see
[Getting started with Yugo and OttoText](getting-started.md) and the
[README](../README.md).
