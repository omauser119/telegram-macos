#!/usr/bin/env bash
# Set up only a pristine official Swift Android SDK. Never replace an existing sysroot.
set -euo pipefail
bundle=${1:?pass the official swift-android directory}
ndk=${ANDROID_NDK_HOME:?set ANDROID_NDK_HOME to the pinned Android NDK}
sysroot=$bundle/ndk-sysroot
ready() {
  [[ -f $sysroot/usr/include/stdio.h && -f $sysroot/usr/lib/aarch64-linux-android/28/libc.so &&
     -s $sysroot/usr/lib/swift/android/aarch64/swiftrt.o ]]
}
[[ -f $bundle/swift-sdk.json && -f $ndk/source.properties ]] || { echo 'Missing Swift SDK manifest or NDK metadata.' >&2; exit 2; }
if ready; then exit 0; fi
if [[ -e $sysroot || -L $sysroot ]]; then
  echo "Incomplete Swift Android sysroot at $sysroot; not overwriting an existing SDK." >&2; exit 2
fi
SWIFT_ANDROID_NDK_LINK=1 bash "$bundle/scripts/setup-android-sdk.sh"
ready || { echo 'Swift Android sysroot still lacks the API 28 libc, headers or Swift startup object.' >&2; exit 2; }
