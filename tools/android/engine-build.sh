#!/usr/bin/env bash
# Build a real target, not a synthetic substitute for the Android APK.
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
export TELEGRAM_ENGINE="${ENGINE:-${TELEGRAM_ENGINE:-$root/.build/android-engine}}"
[[ -s "$TELEGRAM_ENGINE/Package.swift" ]] || { echo 'Run tools/android/engine-prepare.sh first.' >&2; exit 1; }
export CLIENT_NATIVE_LIBRARY="$TELEGRAM_ENGINE/native/target/aarch64-linux-android/release"
target="${1:-TelegramCore}"
jobs="${BUILD_JOBS:-2}"
[[ "$#" -le 1 && "$jobs" =~ ^[1-9][0-9]*$ ]] || { echo 'Usage: engine-build.sh [SwiftPM-target]; BUILD_JOBS must be positive.' >&2; exit 2; }
local_sdks=()
[[ -z "${LOCAL_SWIFT_SDKS:-}" ]] || local_sdks+=(--swift-sdks-path "$LOCAL_SWIFT_SDKS")
swift build --package-path "$TELEGRAM_ENGINE" --scratch-path "${ENGINE_SCRATCH:-$TELEGRAM_ENGINE/.build}" --swift-sdk "${SWIFT_ANDROID_SDK:-swift-6.4.4-RELEASE_android}" "${local_sdks[@]}" --triple aarch64-unknown-linux-android28 --toolset "$root/packages/TelegramHost/Android/toolset.json" --jobs "$jobs" --target "$target" -c "${CONFIGURATION:-debug}"
