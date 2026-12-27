#!/usr/bin/env bash
# Apply to the exact submodule checked out by the enclosing Git tree.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
loom=$root/packages/Loom
expected=$(git -C "$root" rev-parse HEAD:packages/Loom)
if [[ ! -e $loom/.git ]]; then
  git -C "$root" -c url.https://github.com/.insteadOf=git@github.com: submodule update --init --depth 1 -- packages/Loom
fi
[[ $(git -C "$loom" rev-parse HEAD) == "$expected" ]] || { echo "Loom checkout is not at the enclosing repository's pin" >&2; exit 1; }
for name in loom-android-host loom-android-system-bars loom-android-ime-insets loom-android-ime-caret loom-android-fixture-exports loom-android-telegram-rust loom-android-tlottie-capi loom-android-media-bootstrap; do
  patch=$root/tools/android/$name.diff
  if git -C "$loom" apply --reverse --check "$patch" >/dev/null 2>&1; then continue; fi
  git -C "$loom" apply --check "$patch"
  git -C "$loom" apply "$patch"
done
