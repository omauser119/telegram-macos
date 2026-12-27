#!/bin/bash
set -euo pipefail
unset CDPATH
here="$(cd "$(dirname "$0")" && pwd)"
host="$(dirname "$here")"
root="$(cd "$host/../.." && pwd)"
loom="$root/packages/Loom/Devkit/android"

swift_version=6.4.4-RELEASE
case "$(uname -s)" in
    Darwin)
        export ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}}"
        export JAVA_HOME="${JAVA_HOME:-$(/usr/libexec/java_home -v 21)}"
        PATH="$HOME/Library/Developer/Toolchains/swift-$swift_version.xctoolchain/usr/bin:$PATH"
        sdk_base="$HOME/Library/org.swift.swiftpm/swift-sdks"
        ;;
    Linux)
        export ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Android/Sdk}}"
        sdk_base="${XDG_DATA_HOME:-$HOME/.local/share}/swiftpm/swift-sdks"
        ;;
    *) echo "Need Linux or macOS" >&2; exit 2 ;;
esac
export ANDROID_NDK_HOME="${ANDROID_NDK_HOME:-$ANDROID_HOME/ndk/28.2.13676358}"
export RUSTUP_TOOLCHAIN="${RUSTUP_TOOLCHAIN:-1.100.0}"
export PATH="${JAVA_HOME:+$JAVA_HOME/bin:}$HOME/.cargo/bin:$ANDROID_HOME/build-tools/36.0.0:$PATH"
configuration="${CONFIGURATION:-debug}"
scratch="${SCRATCH:-$host/.build/android}"
jobs="${JOBS:-$(python3 "$root/tools/android/build-budget.py" swift)}"
rust_jobs="${RUST_JOBS:-$(python3 "$root/tools/android/build-budget.py" rust)}"
mkdir -p "$scratch"
scratch="$(cd "$scratch" && pwd)"
platform="$ANDROID_HOME/platforms/android-36/android.jar"
ndks=("$ANDROID_NDK_HOME"/toolchains/llvm/prebuilt/*)
[[ ${#ndks[@]} -eq 1 && -d ${ndks[0]} ]] || { echo "No unique NDK toolchain in $ANDROID_NDK_HOME" >&2; exit 2; }
ndk=${ndks[0]}
sysroot="$ndk/sysroot/usr/lib/aarch64-linux-android"
if [[ -z ${SWIFT_RUNTIME:-} ]]; then
    for base in "${SWIFT_ANDROID_SDK_PATH:-$sdk_base}" "$HOME/.swiftpm/swift-sdks" "$HOME/.swiftpm/swiftpm/swift-sdks"; do
        [[ -d $base ]] || continue
        runtime=$(find "$base" -type f -path "*/swift-aarch64/android/libswiftCore.so" -path "*/swift-$swift_version*/*" -print -quit)
        [[ -z $runtime ]] || { SWIFT_RUNTIME=$(dirname "$runtime"); break; }
    done
fi
runtime="${SWIFT_RUNTIME:?Provide the matching Swift Android SDK runtime folder in SWIFT_RUNTIME}"
for file in "$platform" "$runtime/libswiftCore.so" "$ndk/bin/llvm-readelf"; do
    [[ -f $file ]] || { echo "Missing $file" >&2; exit 2; }
done
bash "$root/tools/android/prepare-host.sh"
bash "$root/tools/android/prepare-fonts.sh"

export LOOM_PORTABLE=1
export PYTHON="${PYTHON:-$(python3 -c 'import sys; print(sys.executable)')}"
export LOOM_ANDROID_HOST="${LOOM_ANDROID_HOST:-$loom/target/aarch64-linux-android/release}"
products="${PRODUCTS:-}"

if [[ "${SKIP_SWIFT:-0}" != 1 ]]; then
    export TELEGRAM_ENGINE="${ENGINE:-${TELEGRAM_ENGINE:?Stage the engine with tools/engine/stage.py and name its folder in ENGINE}}"
fi
if [[ -n "${TELEGRAM_ENGINE:-${ENGINE:-}}" ]]; then
    export TELEGRAM_ENGINE="$(cd "${ENGINE:-$TELEGRAM_ENGINE}" && pwd)"
    export CLIENT_NATIVE_LIBRARY="$TELEGRAM_ENGINE/native/target/aarch64-linux-android/release"
fi
build=(swift build --package-path "$host" --scratch-path "$scratch/swift" --swift-sdk "${SWIFT_ANDROID_SDK:-swift-${swift_version}_android}" --triple aarch64-unknown-linux-android28 --toolset "$host/Android/toolset.json" -c "$configuration")
if [[ -n ${LOCAL_SWIFT_SDKS:-} ]]; then build+=(--swift-sdks-path "$LOCAL_SWIFT_SDKS"); fi
if [[ ${COMPACT_BUILD:-0} == 1 ]]; then build+=(--disable-index-store -Xswiftc -gnone -Xcc -g0); fi
if [[ "${SKIP_SWIFT:-0}" != 1 ]]; then
    if [[ "${PREBUILT_NATIVE:-0}" != 1 ]]; then
        (cd "$TELEGRAM_ENGINE/native" && cargo ndk -t arm64-v8a --platform 28 build --release --lib --locked -j "$rust_jobs")
        (cd "$loom" && cargo ndk -t arm64-v8a --platform 28 build --release --locked -p loomhost -j "$rust_jobs")
    fi
    [[ -s "$CLIENT_NATIVE_LIBRARY/libclient_native.a" && -s "$LOOM_ANDROID_HOST/libloomhost.so" ]] || { echo "Both real native libraries must exist before Swift linking" >&2; exit 2; }
    # SwiftPM compiler plugins execute on the build machine, not Android.
    # Loom's manifest looks for the native Telegram Rust bridge in rust/app/build.
    # Keep the host Rust compilation separate from both ARM64 libraries.
    if command -v rustup >/dev/null && ! rustup run "$RUSTUP_TOOLCHAIN" rustc --version >/dev/null 2>&1; then
        rustup toolchain install "$RUSTUP_TOOLCHAIN" --profile minimal --no-self-update
    fi
    host_rust_target="$(rustc -vV | sed -n 's/^host: //p')"
    [[ -n "$host_rust_target" ]] || { echo "Can't determine the Rust host target" >&2; exit 2; }
    (
        unset CARGO_BUILD_TARGET
        export CARGO_TARGET_DIR="$scratch/host-rust"
        cargo fetch --manifest-path "$root/rust/app/Cargo.toml" --locked --target "$host_rust_target"
        CARGO_BUILD_JOBS="$rust_jobs" bash "$root/rust/app/build.sh"
    )
    case "$(uname -s)" in
        Linux) host_bridge="$root/rust/app/build/libloom_bridge.a" ;;
        Darwin) host_bridge="$root/rust/app/build/libloom_bridge.dylib" ;;
    esac
    [[ -s "$host_bridge" ]] || { echo "Missing host Rust bridge $host_bridge" >&2; exit 2; }
    bash "$root/tools/android/build-media-helpers.sh" "$scratch/media-native"
    # All three are independent products of the same graph, so dependent Swift objects are reused.
    products_to_build=(Telegram ImageDecodeService LottieRenderService)
    if [[ ${BUILD_MEDIA_SMOKE:-0} == 1 ]]; then products_to_build+=(LoomMediaSmoke); fi
    for product in "${products_to_build[@]}"; do
        "${build[@]}" --product "$product" --jobs "$jobs"
    done
fi
if [[ -z "$products" ]]; then products="$("${build[@]}" --show-bin-path)"; fi
roots=("$LOOM_ANDROID_HOST/libloomhost.so")
for product in Telegram ImageDecodeService LottieRenderService; do
    lib="$products/lib$product.so"
    [[ -s "$lib" ]] || { echo "Missing arm64 product: $lib" >&2; exit 1; }
    roots+=("$lib")
done

python3 -B "$root/tools/android/check-media-abi.py" --nm "$ndk/bin/llvm-nm" --renderer "$LOOM_ANDROID_HOST/libloomhost.so" \
    --helpers "$products/libImageDecodeService.so" "$products/libLottieRenderService.so"
apk="$scratch/apk"
rm -rf "$apk"
mkdir -p "$apk/lib" "$apk/assets" "$apk/classes" "$apk/icons"

python3 -B -I "$root/skins/pack.py" --official
python3 -B "$here/pack.py" files --products "$products" --configuration "$configuration" --folder "$apk/app" --archive "$apk/assets/app.tar"
python3 -B "$here/pack.py" libraries --readelf "$ndk/bin/llvm-readelf" --system "$sysroot/28" --search "$products" --search "$LOOM_ANDROID_HOST" --search "$runtime" --search "$sysroot" --output "$apk/lib/arm64-v8a" "${roots[@]}"

icon="$root/Telegram-Mac/Assets.xcassets/AppIcon.appiconset/Logo_512.png"
for density in mdpi:48 hdpi:72 xhdpi:96 xxhdpi:144 xxxhdpi:192; do
    mkdir -p "$apk/icons/mipmap-${density%:*}"
    output="$apk/icons/mipmap-${density%:*}/icon.png"
    if command -v sips >/dev/null; then sips -Z "${density#*:}" "$icon" --out "$output" >/dev/null
    else python3 -c 'from PIL import Image; import sys; n=int(sys.argv[3]); Image.open(sys.argv[1]).convert("RGBA").resize((n,n),Image.Resampling.LANCZOS).save(sys.argv[2])' "$icon" "$output" "${density#*:}"; fi
done
find "$loom/java" "$here/java" "$root/packages/PlatformIsolation/Android/java" -name '*.java' -print0 | xargs -0 javac --release 11 -Xlint:-options -classpath "$platform" -d "$apk/classes"
find "$apk/classes" -name '*.class' -print0 | xargs -0 d8 --min-api 28 --lib "$platform" --output "$apk"
aapt2 compile --dir "$here/res" -o "$apk/res.zip"
aapt2 compile --dir "$apk/icons" -o "$apk/icons.zip"
# The host streams app.tar via AAsset_read; it does not require an mmap-able asset.
aapt2 link "$apk/res.zip" "$apk/icons.zip" -I "$platform" --manifest "$here/AndroidManifest.xml" -A "$apk/assets" -o "$apk/base.apk"
(cd "$apk" && zip -q -0 base.apk classes.dex && zip -q -1 base.apk lib/arm64-v8a/*.so)
zipalign -f -P 16 4 "$apk/base.apk" "$apk/aligned.apk"
[[ -f "$scratch/debug.jks" ]] || keytool -genkeypair -keystore "$scratch/debug.jks" -storepass android -keypass android -alias androiddebugkey -keyalg RSA -validity 3650 -dname 'CN=Android Debug'
apksigner sign --ks "$scratch/debug.jks" --ks-pass pass:android --out "$scratch/TelegramAndroid.apk" "$apk/aligned.apk"
apksigner verify --verbose --min-sdk-version 28 "$scratch/TelegramAndroid.apk"
python3 "$here/verify_apk.py" "$scratch/TelegramAndroid.apk" --tools "$ndk/bin" --system "$sysroot/28" --report "$scratch/size-report.json"
rm -f "$apk/base.apk" "$apk/aligned.apk"
if [[ ${BUILD_MEDIA_SMOKE:-0} == 1 ]]; then
    bash "$here/Smoke/package.sh" "$scratch/TelegramAndroid.apk" "$products/libLoomMediaSmoke.so" "$scratch/debug.jks" "$scratch/MediaSmoke.apk"
fi
echo "$scratch/TelegramAndroid.apk"
