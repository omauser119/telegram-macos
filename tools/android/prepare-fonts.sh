#!/usr/bin/env bash
# The main application ships loomhost -> gpui_platform (not the demo Stage).
# Keep the official submodule gitlink and patch only its Android font catalog.
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
loom="${LOOM_DIR:-$root/packages/Loom}"
pin=$(git -C "$root" rev-parse HEAD:packages/Loom)
patch="$root/tools/android/patches/loom-android-system-fonts.patch"
[[ "$(git -C "$loom" rev-parse HEAD)" == "$pin" ]] || { printf 'Android font patch: wrong Loom revision (expected %s)\n' "$pin" >&2; exit 1; }
if git -C "$loom" apply --reverse --check "$patch" 2>/dev/null; then echo "Android system font fix already present"; exit 0; fi
git -C "$loom" apply --check "$patch"
git -C "$loom" apply "$patch"
