#!/usr/bin/env bash
set -euo pipefail
mkdir -p out
echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm4all.rules
sudo udevadm control --reload-rules; sudo udevadm trigger --name-match=kvm
test -r /dev/kvm && test -w /dev/kvm
export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"
image='system-images;android-34;google_apis;x86_64'
sdkmanager --install "platform-tools" "emulator" "$image"
avdmanager create avd -n loom-perf -k "$image" --device 'pixel_3' --force <<< no
emulator -avd loom-perf -accel on -no-window -no-snapshot -no-boot-anim -no-audio -gpu swiftshader_indirect -cores 2 -memory 3072 > out/emulator.log 2>&1 &
emupid=$!
trap 'adb exec-out screencap -p >out/display.png || true; adb shell dumpsys SurfaceFlinger --list >out/layers.txt || true; adb logcat -d -t 800 -s loom_android LoomAndroid ActivityTaskManager AndroidRuntime DEBUG >out/client.log || true; adb emu kill >/dev/null 2>&1 || true; kill "$emupid" 2>/dev/null || true' EXIT
timeout 360 bash -c 'adb wait-for-device; until [[ "$(adb shell getprop sys.boot_completed | tr -d "\r")" == 1 ]]; do sleep 2; done'
adb shell input keyevent 82
adb shell wm size 720x1440; adb shell wm density 280
adb shell settings put system peak_refresh_rate 60.0
adb shell settings put system min_refresh_rate 60.0
adb shell settings put global window_animation_scale 1.0
adb shell settings put global transition_animation_scale 1.0
adb shell settings put global animator_duration_scale 1.0
{ uname -srm; lscpu | grep -E 'Model name|^CPU\(s\)'; emulator -version | head -1; adb shell getprop ro.build.fingerprint; adb shell getprop ro.product.cpu.abilist; adb shell getprop ro.dalvik.vm.native.bridge; adb shell wm size; adb shell wm density; df -h .; } | tee out/environment.txt
adb install --abi arm64-v8a -r input/TelegramAndroid.apk
python3 -u tools/android/bench-run.py --runs 3 | tee out/summary.md
