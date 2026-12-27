# Android media smoke test

This is a **separate, disposable instrumentation APK**, not part of Telegram and not a replacement UI. Run on an empty emulator or dedicated test device. The script installs a preview client, so do not use a device that must keep a differently signed existing preview installation.

Build the client as usual with `BUILD_MEDIA_SMOKE=1`. Then run:

    bash packages/TelegramHost/Android/Smoke/run-device.sh "$SCRATCH/MediaSmoke.apk" "$SCRATCH/TelegramAndroid.apk"

The first stage installs the probe under its own ID. Its Swift client uses the production Binder/isolated-UID transport. The two service libraries and their renderer are copied **byte-for-byte from the actual APK**; the packaging stage checks their SHA-256 hashes. The JPEG and lossless WebP have distinct red, green, blue and white quadrants. The real gzipped `menu_apps.tgs` is opened directly from the APK payload; frames 0, 7 and 15 must differ and match expected visible areas. A ready service, an image header, three blank frames or an untested ABI cannot pass.

The second stage installs the actual client and starts its original native Activity, without an account. It requires a positive log from its Java/JNI media registration **after** the normal native load. This check is distinct from the pixel test; neither checks delivery of files from a live Telegram account.

Only the final device-gated workflow job publishes the release artifact. The CI Google APIs Android 11 x86_64 emulator must advertise ARM64 execution; the test fails, rather than substituting x86_64 native libraries, if it cannot execute the two shipped ARM64 libraries. The same script also runs on a native ARM64 test device.
