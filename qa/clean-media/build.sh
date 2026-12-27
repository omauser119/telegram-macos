#!/usr/bin/env bash
# Standalone fork-only device-test driver. No CI code or test keys belong in a feature PR.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
src="$(cd "${1:?clean candidate checkout}" && pwd)"
feature="${2:?image or lottie}"; mkdir -p "${3:?output path}"; out="$(cd "$3" && pwd)"
case "$feature" in image) svc=ImageDecodeService; pkg=ImageDecodeXPC; client=ImageDecodeXPC;; lottie) svc=LottieRenderService; pkg=TelegramXPC; client=LottieRenderCore;; *) exit 2;; esac
host="$src/packages/TelegramHost"; a="$host/Android"
test -e "$a/media-context.c" && test -e "$a/java/org/telegram/platform/isolated/$svc.java"
base="$out/media"; native="$base/lib"; build="$out/build"; art="$out/package"
SDK="${ANDROID_HOME:?}"; tools="$SDK/build-tools/36.0.0"; jar="$SDK/platforms/android-36/android.jar"
ndks=("${ANDROID_NDK_HOME:?}"/toolchains/llvm/prebuilt/*); n="${ndks[0]}"; llvm="$n/bin"; sys="$n/sysroot/usr/lib/aarch64-linux-android"
export ANDROID_ABI=arm64-v8a LOOM_PORTABLE=1 TELEGRAM_ANDROID_MEDIA_NATIVE="$native"
# These upstream manifests use a nonempty engine path to select the window-library configuration.
# No TelegramEngine APIs or private sources are used by this probe or by either isolated helper.
export TELEGRAM_ENGINE="${TELEGRAM_ENGINE:-$src/packages/TelegramHost}" LOOM_ANDROID_HOST="$native"
mkdir -p "$native" "$out/pkg/Sources" "$art/dex" "$art/classes" "$art/assets/fixtures"
if [[ -z ${PREBUILT_CLEAN_MEDIA:-} ]]; then bash "$a/build-media-native.sh" "$base" "android-$feature-helper"
else cp "${PREBUILT_CLEAN_MEDIA:?}" "$native/libtelegram_rust.so"; fi
# Confirm the exact native file exists and is an ARM64 dynamic library before Swift linking.
ls -l "$native/libtelegram_rust.so"
"$llvm/llvm-readelf" -h "$native/libtelegram_rust.so"
"$llvm/aarch64-linux-android28-clang" -shared -x c /dev/null -L"$native" -Wl,--no-as-needed -ltelegram_rust -o "$out/link-check.so"
"$llvm/aarch64-linux-android28-clang" -std=c11 -Oz -shared -fPIC -fvisibility=hidden \
  -Wl,-soname,libMediaContext.so,-z,max-page-size=16384,--no-undefined "$a/media-context.c" -o "$native/libMediaContext.so"
ln -sfn "$host/Sources/CAndroidProcess" "$out/pkg/Sources/CAndroidProcess"
mkdir -p "$out/pkg/Sources/LoomMediaProbe"
cp "$here/src/Probe.swift" "$out/pkg/Sources/LoomMediaProbe/"
python3 - "$out/pkg" "$src" "$native" "$pkg" "$client" "$feature" <<'PY'
from pathlib import Path
import sys
dest,src,native=map(Path,sys.argv[1:4]);pkg,client,feature=sys.argv[4:]
deps={'PlatformIsolation':'IsolatedProcess',pkg:client,'PlatformServices':'PlatformServices'}
(dest/'Package.swift').write_text('// swift-tools-version:5.9\nimport PackageDescription\nlet package = Package(name:"AndroidMediaProbe",products:[.library(name:"LoomMediaProbe",type:.dynamic,targets:["LoomMediaProbe"])],dependencies:['+','.join(f'.package(name:"{n}",path:"{src}/packages/{n}")' for n in deps)+'],targets:[.target(name:"CAndroidProcess"),.target(name:"LoomMediaProbe",dependencies:["CAndroidProcess",'+','.join(f'.product(name:"{p}",package:"{n}")' for n,p in deps.items())+'],swiftSettings:[.define("CHECK_'+feature.upper()+'")],linkerSettings:[.unsafeFlags(["-L'+str(native)+'"]),.linkedLibrary("MediaContext"),.linkedLibrary("telegram_rust")])])\n')
PY
args=(swift build --build-system native -Xlinker "-L$native" --package-path "$out/pkg" --scratch-path "${PROBE_SCRATCH:-$build}" --swift-sdk swift-6.4.4-RELEASE_android --triple aarch64-unknown-linux-android28 --toolset "$a/toolset.json" -c release --disable-index-store -Xswiftc -gnone -Xcc -g0)
if [[ -n ${LOCAL_SWIFT_SDKS:-} ]]; then args+=(--swift-sdks-path "$LOCAL_SWIFT_SDKS"); fi
"${args[@]}" --product "$svc" -j "${JOBS:-3}"
"${args[@]}" --product LoomMediaProbe -j "${JOBS:-3}"
prods="$("${args[@]}" --show-bin-path)"
# No full renderer, no integration APK, no other codec library. Fail if that accidentally changes.
for lib in "$prods/lib$svc.so" "$prods/libLoomMediaProbe.so"; do
    test -s "$lib"
    if "$llvm/llvm-readelf" -d "$lib" | grep -Eq 'lib(loomhost|Telegram)\.so'; then echo "Unexpected fork/window dependency in $lib" >&2; exit 1; fi
done
"$llvm/llvm-nm" -D --defined-only "$prods/lib$svc.so" > "$out/helper-exports"
for s in isolated_helper_main Java_org_telegram_platform_isolated_IsolatedHelperService_run; do grep -Eq "[[:space:]]$s$" "$out/helper-exports"; done
if [[ -z ${SWIFT_RUNTIME:-} ]]; then
 p="$(find "${XDG_DATA_HOME:-$HOME/.local/share}/swiftpm/swift-sdks" "$HOME/.swiftpm" -path '*/swift-aarch64/android/libswiftCore.so' -print -quit 2>/dev/null || true)"
 [[ -n $p ]] || { echo 'Missing ARM64 Swift runtime' >&2; exit 2; }; SWIFT_RUNTIME="$(dirname "$p")"
fi
# Use the candidate's own deployment-time strip/copy algorithm and normal DT_NEEDED closure.
python3 -B "$a/pack.py" libraries --readelf "$llvm/llvm-readelf" --system "$sys/28" --search "$native" --search "$prods" --search "$sys" --search "$SWIFT_RUNTIME" --output "$art/lib/arm64-v8a" "$prods/lib$svc.so" "$prods/libLoomMediaProbe.so"
for lib in MediaContext telegram_rust; do test -s "$art/lib/arm64-v8a/lib$lib.so"; done
sha256sum "$art/lib/arm64-v8a/lib$svc.so" "$art/lib/arm64-v8a/libtelegram_rust.so" "$art/lib/arm64-v8a/libMediaContext.so" > "$out/native.sha256"
python3 "$here/fixtures.py" "$src" "$feature" "$art/assets/fixtures" "$art/AndroidManifest.xml"
find "$here/src" "$a/java" "$src/packages/PlatformIsolation/Android/java" -name '*.java' -print0 | xargs -0 javac --release 11 -classpath "$jar" -d "$art/classes"
find "$art/classes" -name '*.class' -print0 | xargs -0 "$tools/d8" --min-api 28 --lib "$jar" --output "$art/dex"
"$tools/aapt2" link -I "$jar" --manifest "$art/AndroidManifest.xml" -A "$art/assets" -o "$art/test.apk"
(cd "$art/dex" && zip -q -0 ../test.apk classes.dex); (cd "$art" && zip -q -1 test.apk lib/arm64-v8a/*.so)
"$tools/zipalign" -f -P 16 4 "$art/test.apk" "$art/aligned.apk"
if [[ ${PROBE_BUILD_ONLY:-0} == 1 ]]; then
  printf 'Unsigned instrumentation APK (not run): %s\n' "$art/aligned.apk"
  exit 0
fi
# This disposable instrumentation-only credential comes from the executor; never used by the preview client.
"$tools/apksigner" sign --ks "${MEDIA_PROBE_KEYSTORE:?test-only keystore}" --ks-pass pass:android --out "$out/$feature-probe.apk" "$art/aligned.apk"
"$tools/apksigner" verify --min-sdk-version 28 "$out/$feature-probe.apk"
