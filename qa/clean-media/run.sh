#!/usr/bin/env bash
set -euo pipefail
[[ ",$(adb shell getprop ro.product.cpu.abilist | tr -d '\r')," == *,arm64-v8a,* ]] || { echo 'ARM64 native execution is unavailable' >&2; exit 2; }
adb install -r -t "${1:?probe APK}"
log="${2:?result log}"
timeout 240 adb shell am instrument -w -r org.telegram.loom.mediasmoke/.Checks | tr -d '\r' | tee "$log"
grep -Fq 'PASS: clean feature JNI context, isolated Binder and reference pixels' "$log"
grep -Fxq 'INSTRUMENTATION_CODE: -1' "$log"
