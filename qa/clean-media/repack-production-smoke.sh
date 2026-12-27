#!/usr/bin/env bash
# Fix only the disposable instrumentation package. Production APK and helper binaries remain untouched.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "${1:?production checkout}" && pwd)"
original="${2:?original smoke APK}"; production="${3:?production APK}"; output="${4:?replacement test APK}"
stage="$(mktemp -d)"; trap 'rm -rf "$stage"' EXIT
sdk="${ANDROID_HOME:?}"
tools="$sdk/build-tools/36.0.0"
llvm="$sdk/ndk/28.2.13676358/toolchains/llvm/prebuilt/linux-x86_64/bin"
mkdir -p "$stage/classes" "$stage/dex" "$stage/src"
cp "$here/ProductionChecks.java" "$stage/src/Checks.java"
host="$root/packages/TelegramHost/Android"
find "$stage/src" "$host/java/org/telegram/platform/isolated" "$root/packages/PlatformIsolation/Android/java" -name '*.java' -print0 | xargs -0 javac --release 11 -classpath "$sdk/platforms/android-36/android.jar" -d "$stage/classes"
find "$stage/classes" -name '*.class' -print0 | xargs -0 "$tools/d8" --min-api 28 --lib "$sdk/platforms/android-36/android.jar" --output "$stage/dex"
cat > "$stage/bootstrap.c" <<'C'
#include <jni.h>
#include <stdlib.h>
JNIEXPORT jint JNICALL Java_org_telegram_loom_mediasmoke_Checks_setFixtureDirectory(JNIEnv *env, jclass type, jstring path) {
  (void)type;
  const char *value = (*env)->GetStringUTFChars(env, path, 0);
  if (!value) return -1;
  int result = setenv("LOOM_MEDIA_FIXTURES",value,1);
  (*env)->ReleaseStringUTFChars(env,path,value);
  return result;
}
C
"$llvm/aarch64-linux-android28-clang" -shared -fPIC -Oz -Wl,-soname,libProbeBootstrap.so,-z,max-page-size=16384,--no-undefined "$stage/bootstrap.c" -o "$stage/libProbeBootstrap.so"
unzip -p "$original" lib/arm64-v8a/libLoomMediaSmoke.so > "$stage/libLoomMediaSmoke.so"
unzip -p "$original" lib/arm64-v8a/libloomhost.so > "$stage/libloomhost.so"
"$llvm/llvm-nm" -D --defined-only "$stage/libloomhost.so" > "$stage/exports"
grep -Eq '[[:space:]]loom_bridge_read$' "$stage/exports"
# Swift's independent instrumentation product did not record the renderer as DT_NEEDED.
# Link the real, unchanged renderer into its loader scope, rather than stubbing its symbols.
if ! patchelf --print-needed "$stage/libLoomMediaSmoke.so" | grep -Fxq libloomhost.so; then
  patchelf --add-needed libloomhost.so "$stage/libLoomMediaSmoke.so"
fi
patchelf --print-needed "$stage/libLoomMediaSmoke.so"
python3 - "$original" "$production" "$stage" <<'PY'
from pathlib import Path
import hashlib,sys,zipfile,shutil
old,prod,d=Path(sys.argv[1]),Path(sys.argv[2]),Path(sys.argv[3]); abi='lib/arm64-v8a/'
replace={'classes.dex',abi+'libLoomMediaSmoke.so'}
with zipfile.ZipFile(old) as src, zipfile.ZipFile(d/'probe.apk','w',compression=zipfile.ZIP_DEFLATED,compresslevel=1) as dst:
    for e in src.infolist():
        if e.filename in replace or e.filename.startswith('META-INF/'): continue
        # Preserve aapt2's storage method (resources.arsc must be stored on target API >= 30).
        if e.filename == 'resources.arsc': e.compress_type = zipfile.ZIP_STORED
        with src.open(e) as i,dst.open(e,'w') as o: shutil.copyfileobj(i,o,1<<20)
    dst.write(d/'dex/classes.dex','classes.dex')
    for lib in ('LoomMediaSmoke','ProbeBootstrap'):
        dst.write(d/f'lib{lib}.so',abi+f'lib{lib}.so')
with zipfile.ZipFile(prod) as p,zipfile.ZipFile(d/'probe.apk') as q:
    assert q.getinfo('resources.arsc').compress_type == zipfile.ZIP_STORED
    for lib in ('ImageDecodeService','LottieRenderService','loomhost'):
        name=abi+'lib'+lib+'.so'
        with p.open(name) as a,q.open(name) as b:
            assert hashlib.file_digest(a,'sha256').digest()==hashlib.file_digest(b,'sha256').digest(),name
            print('Exact production helper:',name)
PY
keytool -genkeypair -keystore "$stage/ephemeral.jks" -alias probe -storepass android -keypass android -keyalg RSA -validity 2 -dname 'CN=Disposable Media Instrumentation'
"$tools/zipalign" -f -P 16 4 "$stage/probe.apk" "$stage/aligned.apk"
"$tools/apksigner" sign --ks "$stage/ephemeral.jks" --ks-pass pass:android --out "$output" "$stage/aligned.apk"
"$tools/apksigner" verify --min-sdk-version 28 "$output"
