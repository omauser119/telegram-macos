#!/usr/bin/env bash
# Run on a connected ARM64 device or on a Google APIs image that advertises ARM64 translation.
set -euo pipefail
apk="${1:?probe APK}"
client="${2:?production APK}"
abis="$(adb shell getprop ro.product.cpu.abilist | tr -d '\r')"
echo "Android ABIs: $abis"
[[ ",$abis," == *,arm64-v8a,* ]] || { echo "Cannot execute the exact ARM64 production helpers on this device" >&2; exit 2; }
adb install -r -t "$apk"
log="$(mktemp)"; trap 'rm -f "$log"' EXIT
timeout 240 adb shell am instrument -w -r org.telegram.loom.mediasmoke/.Checks | tr -d '\r' | tee "$log"
grep -Fq 'PASS: isolated JPEG/WebP quadrant pixels and changing built-in TGS frames' "$log"
grep -Fxq 'INSTRUMENTATION_CODE: -1' "$log"
# The native Activity must load the client first and install the same JNI connection.
# No account or credentials are used and the probe APK has its own package/data.
adb install -r -t "$client"
adb logcat -c
adb shell input keyevent 82
timeout 90 adb shell am start -W -n org.telegram.loom.preview/org.telegram.loom.android.LoomHostActivity
for turn in $(seq 1 60); do
    adb logcat -d -s 'Telegram:I' '*:S' > "$log"
    if grep -Fq 'isolated media bootstrap unavailable' "$log"; then cat "$log"; exit 1; fi
    if grep -Fq 'isolated media bootstrap ready' "$log"; then echo 'PASS: real APK JNI media bootstrap'; exit 0; fi
    sleep 1
done
cat "$log"; echo 'No positive production media bootstrap signal' >&2; exit 1
