#!/usr/bin/env bash
# Build a standalone probe, not an activity, permission or instrumentation in the delivered app.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; host="$(cd "$here/.." && pwd)"
root="$(cd "$host/../../.." && pwd)"
production="${1:?production APK}"; probe="${2:?test-only Swift DSO}"; key="${3:?existing test keystore}"; output="${4:?test APK}"
sdk="${ANDROID_HOME:?}"; platform="$sdk/platforms/android-36/android.jar"
ndks=("${ANDROID_NDK_HOME:?}"/toolchains/llvm/prebuilt/*); llvm="${ndks[0]}/bin"
stage="$(mktemp -d)"; trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/assets" "$stage/classes" "$stage/dex"
python3 -B "$here/fixtures.py" "$production" "$stage/assets"
python3 - "$host/AndroidManifest.xml" "$stage/AndroidManifest.xml" <<'PY'
from xml.etree import ElementTree as ET
import sys
ns="http://schemas.android.com/apk/res/android"; ET.register_namespace("android",ns)
def attr(**kw): return {"{"+ns+"}"+k:v for k,v in kw.items()}
name="org.telegram.loom.mediasmoke"
source=ET.parse(sys.argv[1]).getroot()
manifest=ET.Element("manifest",{"package":name})
manifest.append(source.find("uses-sdk"))
for permission in source.findall("uses-permission"): manifest.append(permission)
app=ET.SubElement(manifest,"application",attr(allowBackup="false",extractNativeLibs="true",debuggable="true",label="Media probes"))
for service in source.findall("application/service"): app.append(service)
ET.SubElement(manifest,"instrumentation",attr(name=name+".Checks",targetPackage=name))
ET.ElementTree(manifest).write(sys.argv[2],encoding="utf-8",xml_declaration=True)
PY
find "$here/java" "$host/java/org/telegram/platform/isolated" "$root/packages/PlatformIsolation/Android/java" -name '*.java' -print0 | xargs -0 javac --release 11 -classpath "$platform" -d "$stage/classes"
find "$stage/classes" -name '*.class' -print0 | xargs -0 d8 --min-api 28 --lib "$platform" --output "$stage/dex"
aapt2 link --manifest "$stage/AndroidManifest.xml" -I "$platform" -A "$stage/assets" -o "$stage/probe.apk"
"$llvm/llvm-strip" --strip-unneeded "$probe" -o "$stage/libLoomMediaSmoke.so"
for sym in Java_org_telegram_loom_mediasmoke_Checks_run Java_org_telegram_platform_isolated_IsolatedServiceConnection_attach; do
    "$llvm/llvm-nm" -D --defined-only "$stage/libLoomMediaSmoke.so" > "$stage/symbols"
    grep -Eq "[[:space:]]$sym$" "$stage/symbols"
done
python3 - "$production" "$stage" <<'PY'
from pathlib import Path
import hashlib,shutil,sys,zipfile
prod, d=Path(sys.argv[1]),Path(sys.argv[2]); abi="lib/arm64-v8a/"
with zipfile.ZipFile(prod) as src, zipfile.ZipFile(d/"probe.apk","a",compression=zipfile.ZIP_DEFLATED,compresslevel=1) as dst:
    assert abi+"libLoomMediaSmoke.so" not in src.namelist(), "probe included in production"
    for e in src.infolist():
        if e.filename.startswith(abi) and e.filename.endswith(".so") and e.filename != abi+"libTelegram.so":
            with src.open(e) as inp, dst.open(e.filename,"w") as out: shutil.copyfileobj(inp,out,1<<20)
    dst.write(d/"libLoomMediaSmoke.so",abi+"libLoomMediaSmoke.so")
    dst.write(d/"dex/classes.dex","classes.dex")
with zipfile.ZipFile(prod) as p,zipfile.ZipFile(d/"probe.apk") as q:
    for lib in ("ImageDecodeService","LottieRenderService","loomhost"):
        name=abi+"lib"+lib+".so"
        with p.open(name) as a,q.open(name) as b: assert hashlib.file_digest(a,"sha256").digest()==hashlib.file_digest(b,"sha256").digest()
PY
zipalign -f -P 16 4 "$stage/probe.apk" "$stage/aligned.apk"
apksigner sign --ks "$key" --ks-pass pass:android --out "$output" "$stage/aligned.apk"
apksigner verify --min-sdk-version 28 "$output"
