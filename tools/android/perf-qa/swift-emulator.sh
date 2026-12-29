#!/usr/bin/env bash
set -euo pipefail
# GitHub standard hosted runner; validated Android 11 ARM64 translation image.
echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm4all.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --name-match=kvm
test -r /dev/kvm && test -w /dev/kvm
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"
image='system-images;android-30;google_apis;x86_64'
manager=$(command -v sdkmanager || true)
if [[ -z $manager ]]; then
    manager=$(find "$ANDROID_HOME/cmdline-tools" -name sdkmanager -type f 2>/dev/null | sort -V | tail -n 1 || true)
fi
if [[ ! -x $manager ]]; then
    # Exact official Google archive pinned and verified by the previous 0.3 build.
    zip="$RUNNER_TEMP/commandline-tools.zip"
    curl --proto '=https' -fsSL --retry 4 --retry-all-errors https://dl.google.com/android/repository/commandlinetools-linux-17093898_latest.zip -o "$zip"
    printf '%s  %s\n' 004febf4fc1c08a429c3a8bb9811ce5b48c69652 "$zip" | sha1sum -c -
    unzip -q "$zip" -d "$RUNNER_TEMP/commandline"
    manager="$RUNNER_TEMP/commandline/cmdline-tools/bin/sdkmanager"
fi
export PATH="$(dirname "$manager"):$PATH"
"$manager" --sdk_root="$ANDROID_HOME" --install "platform-tools" "emulator" "$image"
export ANDROID_USER_HOME="$RUNNER_TEMP/loom-android-user"
export ANDROID_EMULATOR_HOME="$ANDROID_USER_HOME"
export ANDROID_AVD_HOME="$ANDROID_USER_HOME/avd"
mkdir -p "$ANDROID_AVD_HOME" out
avdmanager create avd -n loom-swift-perf -k "$image" --device 'pixel' --path "$ANDROID_AVD_HOME/loom-swift-perf.avd" --force <<< no
# Verify the actual config and the launcher agree before waiting for a device.
ls -la "$ANDROID_AVD_HOME"
test -s "$ANDROID_AVD_HOME/loom-swift-perf.avd/config.ini"
if [[ ! -s "$ANDROID_AVD_HOME/loom-swift-perf.ini" ]]; then
    printf 'avd.ini.encoding=UTF-8\npath=%s\npath.rel=avd/loom-swift-perf.avd\ntarget=android-30\n' "$ANDROID_AVD_HOME/loom-swift-perf.avd" > "$ANDROID_AVD_HOME/loom-swift-perf.ini"
fi
emulator -list-avds | tee out/avd-list.txt
grep -Fxq loom-swift-perf out/avd-list.txt
emulator -avd loom-swift-perf -accel on -no-window -no-snapshot -no-boot-anim -no-audio -gpu swiftshader_indirect -cores 2 -memory 3072 > out/emulator.log 2>&1 &
emulator_pid=$!
trap 'adb emu kill >/dev/null 2>&1 || true; kill "$emulator_pid" 2>/dev/null || true' EXIT
booted=0
for attempt in $(seq 1 180); do
    if ! kill -0 "$emulator_pid" 2>/dev/null; then
        echo 'Emulator exited before boot'; cat out/emulator.log; exit 1
    fi
    if [[ "$(timeout 5 adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)" == 1 ]]; then booted=1; break; fi
    sleep 2
done
if [[ "$booted" != 1 ]]; then tail -100 out/emulator.log; exit 1; fi
echo "Android emulator booted"
adb root
adb wait-for-device
adb shell id | grep -q 'uid=0'
adb shell getprop ro.product.cpu.abilist | grep -q arm64-v8a
adb shell input keyevent 82
adb shell wm size 720x1440
adb shell wm density 280
adb shell settings put system accelerometer_rotation 0
adb shell settings put system user_rotation 0
adb shell settings put system peak_refresh_rate 60.0
adb shell settings put system min_refresh_rate 60.0
adb shell settings put global stay_on_while_plugged_in 3
adb shell svc wifi disable
adb shell svc data disable
command -v tesseract >/dev/null || { sudo apt-get update -qq && sudo apt-get install -y --no-install-recommends tesseract-ocr; }
python3 -c 'from PIL import Image' || python3 -m pip install --user Pillow
python3 tools/android/perf-qa/swift-present-bench.py "$@"
