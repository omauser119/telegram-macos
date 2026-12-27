#!/usr/bin/env bash
# Prepare the pinned tlottie C interface (the Rust code is already in libloomhost.so).
# Verify the actual Android ELF, not just a feature flag or manifest.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
scratch=${1:?provide a temporary directory}
host=${LOOM_ANDROID_HOST:?provide the directory with the Android renderer}
ndks=("${ANDROID_NDK_HOME:?provide the NDK}"/toolchains/llvm/prebuilt/*)
[[ ${#ndks[@]} -eq 1 && -x ${ndks[0]}/bin/llvm-nm ]] || { echo 'Missing NDK llvm-nm' >&2; exit 2; }
so="$host/libloomhost.so"; tlottie="$root/submodules/tlottie"
pin=$(git -C "$root" rev-parse HEAD:submodules/tlottie)
if [[ ! -e $tlottie/.git ]]; then
    git -C "$root" -c url.https://github.com/.insteadOf=git@github.com: submodule update --init --depth 1 -- submodules/tlottie
fi
[[ $(git -C "$tlottie" rev-parse HEAD) == "$pin" && -s $tlottie/include/tlottie.h ]] || { echo 'Wrong tlottie headers for renderer' >&2; exit 1; }
# A source or library change cannot silently decouple the C header from the Rust implementation.
grep -Fq "tlottie?rev=$pin#$pin" "$root/packages/Loom/Devkit/android/Cargo.lock" || { echo 'tlottie Cargo pin differs from header pin' >&2; exit 1; }
mkdir -p "$scratch"
case ${ANDROID_ABI:-arm64-v8a} in
    arm64-v8a) machine=AArch64 ;;
    x86_64) machine='Advanced Micro Devices X86-64' ;;
    *) echo "Unsupported renderer ABI: $ANDROID_ABI" >&2; exit 2 ;;
esac
"${ndks[0]}/bin/llvm-readelf" -h "$so" | grep -q "Machine:.*$machine" || { echo "Wrong renderer ABI: $so" >&2; exit 1; }
"${ndks[0]}/bin/llvm-nm" -D --defined-only "$so" | awk '{print $NF}' | LC_ALL=C sort -u > "$scratch/exports"
# Required by the existing LoomMediaNative/TelegramRust/TLottieNative adapters.
for symbol in loom_bridge_read loom_bridge_free telegram_images_file_header \
              loom_media_open_bytes loom_media_width loom_media_height loom_media_frame_at loom_media_frame_count \
              loom_media_frame_start loom_media_duration loom_media_close loom_media_shrink \
              tlottie_new_with_options tlottie_drop tlottie_width tlottie_height tlottie_frame_rate tlottie_frame_count tlottie_render; do
    grep -Fqx "$symbol" "$scratch/exports" || { echo "Missing media ABI in $so: $symbol" >&2; exit 1; }
done
