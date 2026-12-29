#!/usr/bin/env bash
set -euo pipefail
# QA-only: both variants receive the exact same DEX and ephemeral test signature.
# Native Swift/Rust libraries and bundled resources are never rebuilt or changed.
root="$PWD"
test $# -eq 3
base="$(realpath "$1")"; candidate="$(realpath "$2")"; dest="$(realpath -m "$3")"
mkdir -p "$dest"
tools/android/prepare-host.sh
export PATH="$ANDROID_HOME/build-tools/36.0.0:$PATH"
platform="$ANDROID_HOME/platforms/android-36/android.jar"
test -f "$platform"
test -x "$ANDROID_HOME/build-tools/36.0.0/d8"
work="$RUNNER_TEMP/swift-qa-dex"
mkdir -p "$work/classes" "$work/dex"
source=packages/TelegramHost/Android/java/org/telegram/loom/android/TelegramApplication.java
python3 - "$source" <<'PY'
import sys
from pathlib import Path
p=Path(sys.argv[1])
s=p.read_text()
at='public final class TelegramApplication extends Application {'
assert s.count(at)==1
code='''
    // Test-only and only in the main debug process. The normal APK is not edited.
    @Override public void onCreate() {
        super.onCreate();
        if (!getPackageName().equals(Application.getProcessName())) return;
        if ((getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) return;
        if (!new java.io.File(getFilesDir(), ".loom-perf-qa").isFile()) return;
        try {
            android.system.Os.setenv("TG_OFFLINE_SEED_CHATS", "200", true);
            android.system.Os.setenv("TG_OFFLINE_SEED_ONLINE", "1", true);
            android.system.Os.setenv("TG_OFFLINE_SEED_MESSAGES", "1", true);
            if (!"200".equals(android.system.Os.getenv("TG_OFFLINE_SEED_CHATS")) ||
                !"1".equals(android.system.Os.getenv("TG_OFFLINE_SEED_ONLINE")) ||
                !"1".equals(android.system.Os.getenv("TG_OFFLINE_SEED_MESSAGES"))) {
                throw new IllegalStateException("QA sample environment did not take effect");
            }
            android.util.Log.i("LoomPerfQa", "verified 200 chats / 1000 history / message lab sample environment");
        } catch (android.system.ErrnoException e) {
            throw new IllegalStateException("QA sample setup failed", e);
        }
    }
'''
p.write_text(s.replace(at,at+code))
PY
find packages/Loom/Devkit/android/java packages/TelegramHost/Android/java packages/PlatformIsolation/Android/java -name '*.java' -print0 | xargs -0 javac --release 11 -Xlint:-options -classpath "$platform" -d "$work/classes"
find "$work/classes" -name '*.class' -print0 | xargs -0 d8 --min-api 28 --lib "$platform" --output "$work/dex"
test -s "$work/dex/classes.dex"
keytool -genkeypair -keystore "$work/qa.jks" -storepass android -keypass android -alias androiddebugkey -keyalg RSA -validity 2 -dname 'CN=Ephemeral Android Benchmark'
python3 - "$base" "$candidate" <<'PY'
import hashlib,io,plistlib,sys,tarfile,zipfile
def snapshot(path):
    with zipfile.ZipFile(path) as z:
        payload={n:hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist() if not n.startswith("META-INF/")}
        files={}
        with z.open("assets/app.tar") as f,tarfile.open(fileobj=f,mode="r|") as t:
            for e in t:
                if e.isfile(): files[e.name]=t.extractfile(e).read()
    return payload,files
a,ar=snapshot(sys.argv[1]);b,br=snapshot(sys.argv[2])
assert a.keys()==b.keys() and ar.keys()==br.keys()
changes={n for n in a if a[n]!=b[n]}
allowed={"assets/app.tar","assets/app.sha256","lib/arm64-v8a/libTelegram.so","lib/arm64-v8a/libImageDecodeService.so","lib/arm64-v8a/libLottieRenderService.so"}
assert changes<=allowed,changes
rc={n for n in ar if ar[n]!=br[n]}
assert rc<={"en.lproj/Localizable.strings"},rc
if rc:
    assert plistlib.loads(ar["en.lproj/Localizable.strings"])==plistlib.loads(br["en.lproj/Localizable.strings"]), "Localization semantics differ"
print("Original APK differences:",sorted(changes))
print("Resource dictionaries identical including semantic localization; retain identical baseline archive bytes for QA only")
assert a["lib/arm64-v8a/libloomhost.so"]==b["lib/arm64-v8a/libloomhost.so"]
PY
for variant in baseline candidate; do
  file="$base"
  [[ "$variant" == baseline ]] || file="$candidate"
  python3 - "$file" "$base" "$work/dex/classes.dex" "$work/$variant.unsigned.apk" <<'PY'
import sys,zipfile
original,baseline,dex,out=sys.argv[1:]
with zipfile.ZipFile(original) as a,zipfile.ZipFile(baseline) as common,zipfile.ZipFile(out,'w') as b:
    for info in a.infolist():
        name=info.filename
        if name=='classes.dex' or name.startswith('META-INF/'):continue
        data=common.read(name) if name in {"assets/app.tar","assets/app.sha256"} else a.read(name)
        b.writestr(info,data)
    b.write(dex,'classes.dex',compress_type=zipfile.ZIP_STORED)
PY
  zipalign -f -P 16 4 "$work/$variant.unsigned.apk" "$work/$variant.aligned.apk"
  apksigner sign --ks "$work/qa.jks" --ks-pass pass:android --out "$dest/$variant.apk" "$work/$variant.aligned.apk"
  apksigner verify --verbose --min-sdk-version 28 "$dest/$variant.apk"
  python3 - "$file" "$base" "$dest/$variant.apk" <<'PY'
import hashlib,sys,zipfile
def payload(path):
  with zipfile.ZipFile(path) as z:
    return {n:hashlib.sha256(z.read(n)).hexdigest() for n in z.namelist() if n!='classes.dex' and not n.startswith('META-INF/')}
original,common,qa=map(payload,sys.argv[1:])
for n in ("assets/app.tar","assets/app.sha256"):
    original[n]=common[n]
assert original==qa, "Unexpected QA repack change"
print("Native and all other payload SHA256s preserved; common original resources verified:",sys.argv[3])
PY
  sha256sum "$dest/$variant.apk"
done
