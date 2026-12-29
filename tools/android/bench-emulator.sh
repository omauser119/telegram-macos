#!/usr/bin/env bash
set -euo pipefail
mkdir -p out
echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm4all.rules
sudo udevadm control --reload-rules; sudo udevadm trigger --name-match=kvm
test -r /dev/kvm && test -w /dev/kvm
export PATH="$ANDROID_HOME/cmdline-tools/latest/bin:$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH"
image='system-images;android-34;google_apis;x86_64'
sdkmanager --install "platform-tools" "emulator" "$image" 'ndk;28.2.13676358' 'build-tools;36.0.0'
avdmanager create avd -n loom-perf -k "$image" --device 'pixel_3' --force <<< no
emulator -avd loom-perf -accel on -no-window -no-snapshot -no-boot-anim -no-audio -gpu swiftshader -cores 2 -memory 3072 > out/emulator.log 2>&1 &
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
# Generate two equally signed testing packages which differ ONLY in libloomhost.so.
export PATH="$ANDROID_HOME/build-tools/36.0.0:$PATH"
if ! command -v apksigner >/dev/null; then sdkmanager --install 'build-tools;36.0.0'; fi
python3 tools/android/bench-verify-processes.py input/TelegramAndroid.apk >out/base-abi.json
python3 tools/android/bench-verify-processes.py swift-input/TelegramAndroid.apk >out/swift-abi.json
mkdir -p packagesAA
cp input/TelegramAndroid.apk packagesAA/base.apk; cp input/TelegramAndroid.apk packagesAA/rust.apk
cp swift-input/TelegramAndroid.apk packagesAA/swift.apk
mkdir -p patch/lib/arm64-v8a
ndkstrip="$ANDROID_HOME/ndk/28.2.13676358/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip"
test -x "$ndkstrip"
test -n "$ndkstrip"
"$ndkstrip" --strip-unneeded -o patch/lib/arm64-v8a/libloomhost.so optimized/libloomhost.so
zip -qd packagesAA/rust.apk lib/arm64-v8a/libloomhost.so
(cd patch && zip -q -1 ../packagesAA/rust.apk lib/arm64-v8a/libloomhost.so)
keytool -genkeypair -keystore "$RUNNER_TEMP/pair.jks" -storepass android -keypass android -alias bench -keyalg RSA -validity 2 -dname 'CN=Temporary benchmark'
for v in base rust swift; do
    zipalign -f -p 4 "packagesAA/$v.apk" "packagesAA/$v-aligned.apk"
    apksigner sign --ks "$RUNNER_TEMP/pair.jks" --ks-pass pass:android --out "packagesAA/$v-signed.apk" "packagesAA/$v-aligned.apk"
done
python3 - <<'PY'
from zipfile import ZipFile
from hashlib import file_digest
a=ZipFile('packagesAA/base-signed.apk'); b=ZipFile('packagesAA/rust-signed.apk')
def files(z):
    out={}
    for x in z.infolist():
        if not x.filename.startswith("META-INF/"):
            with z.open(x) as entry: out[x.filename]=file_digest(entry,"sha256").digest()
    return out
xs,ys=files(a),files(b)
assert xs.keys()==ys.keys()
delta=[n for n in xs if xs[n]!=ys[n]]
assert delta==['lib/arm64-v8a/libloomhost.so'],delta
PY
if ! command -v ffmpeg >/dev/null; then sudo apt-get -qy install ffmpeg; fi
python3 tools/android/bench-fixtures.py sample-media > out/fixtures.json
tar -C sample-media -cf input/sample-media.tar .
# Alternate order to avoid mistaking one-sided shader/cache warm-up for a speed-up.
for row in base:1 rust:1 swift:1 swift:2 base:2 rust:2 rust:3 swift:3 base:3; do
    v=${row%:*}; j=${row#*:}; mkdir -p "out/$v-$j"
    adb shell pm uninstall org.telegram.loom.preview >/dev/null || true
    adb install --abi arm64-v8a -r "packagesAA/$v-signed.apk"
    adb shell "run-as org.telegram.loom.preview mkdir -p files/sample-media"
    adb shell -T "run-as org.telegram.loom.preview sh -c 'cd files/sample-media && tar xf -'" <input/sample-media.tar
    adb logcat -c
    BENCH_RUNNER_SAMPLE="out/$v-$j" python3 -u tools/android/bench-run.py --runs 1 | tee "out/$v-$j/summary.md"
    adb logcat -d >"out/$v-$j/run.log"
    grep 'LOOM_QA_MERGE ns=' "out/$v-$j/run.log" >"out/$v-$j/merge-events.txt" || true
    grep 'LOOM_QA_NATIVE_PAGE' "out/$v-$j/run.log" >"out/$v-$j/native-page-route.txt" || true
done
