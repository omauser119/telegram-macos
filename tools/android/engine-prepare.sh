#!/usr/bin/env bash
# Reproducible public inputs to the official Telegram-iOS -> SwiftPM stage.
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
source "$root/tools/android/engine-inputs.lock"
ios="$root/submodules/telegram-ios"
# The official Android host also compiles source symlinks outside the staged engine.
host_inputs=(submodules/MediaPlayer/Sources submodules/TelegramUI/Components/PeerInfo/{ProfileModel,ProfileMotion,ProfileMusicAnalysis}/Sources)
host_links=(packages/PeerInfoUI/Sources/PeerInfoUI/{ProfileBusinessHours,ProfileGiftSparkles,ProfileOrbit,ProfileOrbitPresenceSpring}.swift
  packages/TelegramMedia/{ProfileMusicAnalysis/ProfileMusicAnalysis,Sources/MediaPlayerAudioFeatureTap}.swift)
output="${ENGINE:-${TELEGRAM_ENGINE:-$root/.build/android-engine}}"
fatal(){ printf 'engine: %s\n' "$*" >&2; exit 1; }
linkrev(){ git -C "$1" ls-tree HEAD -- "$2" | awk '$1=="160000"{print $3}'; }
pin=$(linkrev "$root" submodules/telegram-ios)
[[ "$pin" == "$PRIVATE_IOS" ]] || fatal "unreviewed upstream Telegram-iOS gitlink $pin; update engine-inputs.lock first"
arg=${1:-stage}
[[ "$#" -le 1 && ( "$arg" == stage || "$arg" == --fetch-only ) ]] || fatal "usage: engine-prepare.sh [--fetch-only]"
# Do not reset, rewrite, or remove existing checkouts, even if they have edits.
if [[ ! -e "$ios/.git" ]]; then
  if [[ -d "$ios" && -n "$(ls -A "$ios")" ]]; then fatal "$ios exists without Git metadata"; fi
  git clone --no-checkout --filter=blob:none --depth=1 --single-branch --branch loom-macos-pin https://github.com/TelegramMessenger/Telegram-iOS.git "$ios"
  git -C "$ios" sparse-checkout init --cone
  git -C "$ios" sparse-checkout set build-system/lean third-party/lean-runtime submodules/{SSignalKit,ManagedFile,Utils/RangeSet,Emoji,MediaPreuploadRegistry,SimBindRules,TelegramUI/Components/RichTextEditor/Sources/RichTextEditorCore,TelegramCore,PasscodeCore,Postbox,MTProtoRustEngine,WebProxyTransport,WalletContext,sqlcipher,TelegramApi} "${host_inputs[@]}"
  if ! git -C "$ios" cat-file -e "$PUBLIC_IOS^{commit}" 2>/dev/null; then git -C "$ios" fetch --filter=blob:none --depth=1 origin "$PUBLIC_IOS"; fi
  git -C "$ios" checkout --detach "$PUBLIC_IOS"
fi
actual=$(git -C "$ios" rev-parse HEAD)
[[ "$actual" == "$pin" || "$actual" == "$PUBLIC_IOS" ]] || fatal "unrecognized Telegram-iOS checkout $actual"
for source in "${host_links[@]}"; do
  if [[ ! -s "$root/$source" && "$(git -C "$ios" config --bool --get core.sparseCheckout || :)" == true ]]; then
    git -C "$ios" sparse-checkout add "${host_inputs[@]}" # repair an earlier sparse checkout, not a full/dirty tree
    break
  fi
done
for source in "${host_links[@]}"; do [[ -s "$root/$source" ]] || fatal "missing official host source: $source"; done
if ! git -C "$ios" cat-file -e "$GENERATOR_TIP^" 2>/dev/null; then
  git -C "$ios" fetch --filter=blob:none --no-tags --depth=2 https://github.com/TelegramMessenger/Telegram-iOS.git "$GENERATOR_TIP"
fi
[[ "$(git -C "$ios" rev-parse "$GENERATOR_TIP^")" == "$GENERATOR_PARENT" ]] || fatal "unexpected SwiftTL generator revision"
[[ "$(linkrev "$ios" third-party/mtproto-engine)" == "$MTPROTO" ]] || fatal "MTProto gitlink has changed"
rust="$ios/third-party/mtproto-engine"
if [[ ! -e "$rust/.git" ]]; then
  if [[ -d "$rust" && -n "$(ls -A "$rust")" ]]; then fatal "nonempty unversioned checkout at $rust"; fi
  git clone --no-checkout --filter=blob:none --depth=1 https://github.com/TelegramMessenger/mtproto-engine.git "$rust"
  if ! git -C "$rust" cat-file -e "$MTPROTO^{commit}" 2>/dev/null; then git -C "$rust" fetch --filter=blob:none --depth=1 origin "$MTPROTO"; fi
  git -C "$rust" checkout --detach "$MTPROTO"
fi
[[ "$(git -C "$rust" rev-parse HEAD)" == "$MTPROTO" ]] || fatal "wrong MTProto revision"
printf 'Telegram-iOS=%s (%s); MTProto=%s; SwiftTL generator=%s\n' "$actual" "$([[ "$actual" == "$pin" ]] && printf 'exact private checkout' || printf 'documented public substitute')" "$MTPROTO" "$GENERATOR_PARENT"
if [[ "$arg" == --fetch-only ]]; then exit 0; fi
export ENGINE_BUILD_JOBS="${ENGINE_BUILD_JOBS:-${BUILD_JOBS:-2}}"
python3 -B "$root/tools/engine/stage.py" "$output"
test -s "$output/Package.swift" && test -s "$output/Sources/Postbox/SwiftPMGenerated/SyncIndexBindings.swift"
test -s "$output/Sources/TelegramCore/State/Core/SwiftPMGenerated/SyncCoreBindings.swift"
test -s "$output/Sources/MTProtoEngineFFI/include/mtproto_engine.h"
printf 'Staged engine: %s\n' "$output"
