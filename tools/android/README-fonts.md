# Weights and italics in the official Android Loom renderer

The application packages `loomhost` and `gpui_platform`, not the example Stage renderer. On the official Loom revision `3a3404d17fe4edf706da18a01c4537fdc6296fa9`, the Android font loader registered `Roboto-Regular.ttf` and selected Noto fallbacks, but did not register the other eleven Roboto faces listed in Android 9's [stock sans-serif family](https://android.googlesource.com/platform/frameworks/base/+/android-9.0.0_r1/data/fonts/fonts.xml). On systems shipping separate weights, the engine had no corresponding system fonts for medium/bold and italic UI text. This does not imply variable-font Android versions all displayed this defect.

The patch keeps the same renderer, family selection, emoji and fallback priority; it also loads valid additional system faces and maps a symlinked font file only once. No fonts are bundled. Apply it after checking out the official Loom submodule and before the Cargo build (`LOOM_DIR` may override its checkout):

```sh
tools/android/prepare-fonts.sh
rustc --edition=2024 --test packages/Loom/Devkit/android/platform/src/font_files.rs -o /tmp/loom-android-font-files
/tmp/loom-android-font-files
```

Regression coverage: Android P's 12 face names, variable-font filenames, supported file extensions, deterministic enumeration, duplicate file aliases, and dangling symlinks. A cross-compiled regression object checks target compatibility; neither test is an on-device screenshot or a test of a user's particular system font installation. On a device with separate Roboto faces, compare medium/bold conversation names and italic message text at default and enlarged font size.
