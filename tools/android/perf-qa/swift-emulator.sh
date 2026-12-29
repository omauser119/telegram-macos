#!/usr/bin/env bash
set -euo pipefail
# GitHub standard hosted runner; official Android 14 Google APIs image, checked for ARM64 native translation.
echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm4all.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --name-match=kvm
test -r /dev/kvm && test -w /dev/kvm
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"
image='system-images;android-34;google_apis;x86_64'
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
export ANDROID_USER_HOME="$RUNNER_TEMP/android-user"
export ANDROID_AVD_HOME="$ANDROID_USER_HOME/avd"
mkdir -p "$ANDROID_AVD_HOME" out
avdmanager create avd -n loom-swift-perf -k "$image" --device 'pixel' --path "$ANDROID_AVD_HOME/loom-swift-perf.avd" --force <<< no
# This exact explicit home/path pattern booted the verified 0.3 Android 11 Binder QA run.
avdmanager list avd
ls -la "$ANDROID_AVD_HOME"
test -s "$ANDROID_AVD_HOME/loom-swift-perf.avd/config.ini"
test -s "$ANDROID_AVD_HOME/loom-swift-perf.ini"
emulator -list-avds | tee out/avd-list.txt
grep -Fxq loom-swift-perf out/avd-list.txt
emulator -avd loom-swift-perf -accel on -no-window -no-snapshot -no-boot-anim -no-audio -gpu swiftshader_indirect -cores 2 -memory 3072 > out/emulator.log 2>&1 &
emulator_pid=$!
trap 'adb emu kill >/dev/null 2>&1 || true; kill "$emulator_pid" 2>/dev/null || true' EXIT
booted=0
for attempt in $(seq 1 300); do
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
abi="$(adb shell getprop ro.product.cpu.abilist | tr -d '\r')"
bridge="$(adb shell getprop ro.dalvik.vm.native.bridge | tr -d '\r')"
printf 'ABI=%s\nNative bridge=%s\n' "$abi" "$bridge" | tee out/translation.txt
grep -qw arm64-v8a <<< "${abi//,/ }"
[[ "$bridge" != 0 && -n "$bridge" ]] || { echo 'No official ARM64 translation available; stop before installing APKs'; exit 2; }
adb shell "getprop ro.build.fingerprint; getprop ro.dalvik.vm.isa.arm64; ls -l /system/lib64/$bridge 2>/dev/null; sha256sum /system/lib64/$bridge 2>/dev/null" | tee -a out/translation.txt || true
printf 'Host CPU count: '; nproc
lscpu | grep -E 'Architecture:|Model name:|CPU\(s\):' | head -10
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
