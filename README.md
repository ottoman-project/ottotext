# OttoText

<img align="right" src="./assets/ottotext.png" alt="OttoText logo in Arabic and Latin scripts" width="220"/>

OttoText is a multiscript text shaping, paragraph layout, and glyph rendering engine written in [Yugo](https://serjective.org/yugo). It also includes an interactive desktop inspector and **OttoFont**, a built-in glyph editor.

On macOS (Apple Silicon), the inspector renders with Metal and supports opt-in Metal GPU shaping. On x86-64 Linux, the command-line tools, inspector, and OttoFont run on the CPU with GTK 4. The headless CPU path also runs on ARM64 Linux.

## What it includes

- **Multiscript shaping and layout (`ottotext`, `otto`, `ottoshape`).** Shapes UTF-8 text through OpenType (`GSUB`, `GPOS`, `kern`) and Apple (`morx`, `kerx`, `ankr`) tables. Supports Latin, Cyrillic, Arabic and Ottoman Turkish (Naskh and Nastaliq), Hebrew, Syriac, Thaana, Devanagari and Indic scripts, Thai, Khmer, Burmese, Lao (with built-in word-break dictionaries), CJK (including vertical text, ruby readings, punctuation trimming, and emphasis marks), and ~60 Universal Shaping Engine scripts. Reads TrueType, CFF1/CFF2, WOFF/WOFF2, variable fonts, color fonts (`COLR` v0/v1, `sbix`, `CBDT`, `SVG`), and TrueType hints.
- **Subtitles, effects, and vector export.** Renders SRT and WebVTT subtitle files (with optional FCPXML timelines), karaoke-style word highlighting, outlines, shadows, glows, gradients, background boxes, inline images, and text on a path. Exports PNG, SVG, and PDF.
- **Desktop inspector (`ottoinspect`).** Interactive window (AppKit + Metal on macOS, GTK 4 on Linux) for trying out mixed-script text, caret and selection behavior, variable font axes, OpenType features, layout modes, and effects.
- **Glyph editor (`ottofont`).** Opens and edits UFO 3, TrueType, OpenType, WOFF/WOFF2, and `.designspace` multi-master families, and converts Glyphs and Fontra files to UFO. Previews live shaped text with OttoText as you draw, and supports outline/boolean tools, kerning, anchors, `features.fea` compilation, and variable font export.
- **System font lookup (`otto-font`).** Lists and matches installed fonts via CoreText on macOS and Fontconfig on Linux, with automatic script fallback (`--system-fonts`).

## Build and try it

Install Yugo and the host dependencies using the
[getting-started guide](docs_public/getting-started.md) (or the
[Linux guide](docs_public/linux.md) on Linux), then build from this directory:

```sh
# Build the command-line tools (otto, ottoshape, otto-font)
yugoc build --release

# Build the desktop inspector and OttoFont glyph editor
yugoc build ottoinspect ottofont --release
```

By default, OttoText uses the Yugo toolchain you invoke. If you rebuild Yugo
frequently, you can [pin a snapshot](docs_public/getting-started.md#pin-a-yugo-snapshot)
in the ignored `yugo.local.toml`. Both modes support building all five programs
and running `yugoc test --release core` without Python.

Try rendering mixed-script text using the bundled fonts:

```sh
build/release/otto render 'İstanbul عثمانلی ۱۴۵۳ — 北京，Скопје.' \
  tests/fonts/source-sans/SourceSans3-Regular.ttf \
  tests/fonts/nastaliq/NotoNastaliqUrdu-Regular.ttf \
  tests/fonts/source-han/SourceHanSansSC-Regular.otf \
  --size 48 --width 800 --output build/mixed.png
```

Or launch the inspector or OttoFont:

```sh
build/release/ottoinspect \
  tests/fonts/nastaliq/NotoNastaliqUrdu-Regular.ttf \
  tests/fonts/source-sans/SourceSans3VF-Upright.otf \
  tests/fonts/devanagari/NotoSansDevanagari-Regular.ttf \
  tests/fonts/source-han/SourceHanSansTC-Regular.otf

build/release/ottofont tests/fonts/NotoNaskhArabic-Regular.ttf
```

## Screenshots

**Inspector** — mixed-script bidirectional text, selection, and Metal rendering in `ottoinspect`:

[<img src="./screenshots/inspector.png" alt="OttoText 2 inspector window displaying mixed Latin, Nastaliq Arabic, Chinese, Devanagari, and Cyrillic text with bidirectional selection" width="800"/>](./screenshots/inspector.png)

**Text layout** — text on a curve, Ottoman Turkish in Nastaliq, and vertical Japanese with ruby (furigana) readings:

[<img src="./screenshots/text-layout.png" alt="OttoText 2 text layout examples showing curved text, Nastaliq Ottoman Turkish, and vertical Japanese with ruby readings" width="800"/>](./screenshots/text-layout.png)

**Subtitles and effects** — word-by-word highlighting, gradients, glows, outlines, shadows, and background boxes:

[<img src="./screenshots/captions.png" alt="OttoText 2 caption and text effects examples showing karaoke word highlighting, glowing gradient text in a box, and shaded Nastaliq text" width="800"/>](./screenshots/captions.png)

**OttoFont** — editing an Arabic glyph with live OttoText shaping preview at the bottom:

[<img src="./screenshots/ottofont.png" alt="OttoFont glyph editor showing an Arabic glyph outline with live shaped sample text below" width="800"/>](./screenshots/ottofont.png)

## License

OttoText and OttoFont are dual-licensed under your choice of:

- [MIT License](LICENSE-MIT)
- [Apache License, Version 2.0](LICENSE-APACHE)

Bundled fonts, Unicode data, word lists, Brotli data, and test passages keep their own licenses in their respective directories.
