#!/usr/bin/env bash
set -euo pipefail
# GitHub standard hosted runner; validated Android 11 ARM64 translation image.
echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm4all.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --name-match=kvm
test -r /dev/kvm && test -w /dev/kvm
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"
image='system-images;android-30;google_apis;x86_64'
sdkmanager --install "platform-tools" "emulator" "$image"
avdmanager create avd -n loom-swift-perf -k "$image" --device 'pixel' --force <<< no
mkdir -p out
emulator -avd loom-swift-perf -accel on -no-window -no-snapshot -no-boot-anim -no-audio -gpu swiftshader_indirect -cores 2 -memory 3072 > out/emulator.log 2>&1 &
emulator_pid=$!
trap 'adb emu kill >/dev/null 2>&1 || true; kill "$emulator_pid" 2>/dev/null || true' EXIT
timeout 360 bash -c 'adb wait-for-device; until [[ "$(adb shell getprop sys.boot_completed | tr -d "\r")" == 1 ]]; do sleep 2; done'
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
