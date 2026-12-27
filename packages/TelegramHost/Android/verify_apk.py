#!/usr/bin/env python3
"""Reject demo, unsigned-by-other-stage, wrong-ABI or data-only outputs before publishing.
Signature verification is separately mandatory in build.sh. Never executes the APK.
"""
import argparse, collections, hashlib, json, os, pathlib, plistlib, re, shutil, subprocess, tarfile, tempfile, zipfile
from pathlib import Path, PurePosixPath

SCREENS = {"auth.root", "chatlist.list", "chat.screen"}
SERVICES = {"ImageDecodeService":":image_decode", "LottieRenderService":":lottie_render"}
ISOLATED = "org.telegram.platform.isolated."
APPLICATION = "org.telegram.loom.android.TelegramApplication"
ACTIVITY = "org.telegram.loom.android.LoomHostActivity"
HOSTS = {"libTelegram.so": {"telegram_android_main", "Java_org_telegram_platform_isolated_IsolatedServiceConnection_attach"},
         "libloomhost.so": {"ANativeActivity_onCreate"},
         **{"lib"+name+".so": {"isolated_helper_main", "Java_org_telegram_platform_isolated_IsolatedHelperService_run"}
            for name in SERVICES}}
def verify_manifest(dump):
    # The SDK decodes binary AXML, including typed boolean attributes.
    nodes = collections.defaultdict(list)
    current = None
    for line in dump.splitlines():
        m = re.match(r"\s*E: ([\w-]+) ", line)
        if m:
            current = {}; nodes[m[1]].append(current); continue
        a = re.match(r'\s*A: (?:http://schemas.android.com/apk/res/android:)?([\w-]+)(?:\(0x[0-9a-f]+\))?=(?:"([^"]*)"|([^ ]+))', line)
        if a and current is not None: current[a[1]] = a[2] if a[2] is not None else a[3]
    require(len(nodes["manifest"]) == 1, "no binary manifest")
    manifest = nodes["manifest"][0]
    require((manifest.get("package"), manifest.get("versionName"), manifest.get("versionCode")) ==
            ("org.telegram.loom.preview", "0.3", "3"), "wrong package or 0.3 version")
    require(len(nodes["application"]) == 1 and nodes["application"][0].get("name") == APPLICATION,
            "missing media application bootstrap")
    require(any(x.get("name")==ACTIVITY for x in nodes["activity"]), "launcher changed")
    expected = {ISOLATED + name: process for name, process in SERVICES.items()}
    actual = {x.get("name"): x for x in nodes["service"]}
    require(set(actual) == set(expected) and len(nodes["service"]) == len(expected), "wrong isolated service set")
    for name, process in expected.items():
        component = actual[name]
        require(component.get("exported") == "false" and component.get("isolatedProcess") == "true" and
                component.get("process") == process and component.get("enabled", "true") == "true",
                "unsafe or disabled Android service: "+name)
def verify_dex(dump):
    binary = {}
    for block in re.split(r"(?m)^Class #\d+\s+-", dump)[1:]:
        desc = re.search(r"(?m)^  Class descriptor\s+: '([^']+)'", block)
        superdesc = re.search(r"(?m)^  Superclass\s+: '([^']+)'", block)
        if desc and superdesc: binary[desc[1]] = (superdesc[1], block)
    def key(name): return "L"+name.replace(".", "/")+";"
    required = {APPLICATION:"android.app.Application", ISOLATED+"IsolatedHelperService":"android.app.Service",
                ISOLATED+"IsolatedServiceConnection":"android.os.Binder",
                **{ISOLATED + name: ISOLATED+"IsolatedHelperService" for name in SERVICES}}
    for name, parent in required.items():
        require(key(name) in binary and binary[key(name)][0] == key(parent), "missing or invalid DEX class: "+name)
    for cls, name, sig in [(APPLICATION, "installMediaServices", "()V"),
                           (ISOLATED+"IsolatedHelperService", "run", "(I)V"),
                           (ISOLATED+"IsolatedServiceConnection", "attach", "()V")]:
        block = binary[key(cls)][1]
        pattern = r"name\s+: '"+name+r"'\s+type\s+: '"+re.escape(sig)+"'"
        if cls != APPLICATION: pattern += r"\s+access\s+: [^\n]*\bNATIVE\b"
        require(re.search(pattern, block), "missing DEX method "+cls+"."+name)

ABI="lib/arm64-v8a/"
class Invalid(ValueError): pass
def require(ok,msg):
    if not ok: raise Invalid(msg)
def readelf(lib, options, tool):
    return subprocess.check_output([os.fspath(tool), *options, os.fspath(lib)],text=True)
def read_resources(data):
    screens=set(); bundles=set(); info=None; names=set(); sizes=collections.Counter()
    with tarfile.open(fileobj=data,mode='r|') as archive:
        for entry in archive:
            name=PurePosixPath(entry.name); require(not name.is_absolute() and ".." not in name.parts,"invalid asset path")
            require(entry.isfile() or entry.isdir(),"unexpected entry in app.tar")
            if not entry.isfile(): continue
            require(str(name) not in names,f"duplicate payload member {name}");names.add(str(name))
            if name.suffix in ('.loom','.loomb') and name.stem in SCREENS: screens.add(name.stem)
            if name.parts[0].endswith(('.bundle','.resources')): bundles.add(name.parts[0])
            sizes[name.parts[0]]+=entry.size
            if str(name)=='Info.plist':
                require(entry.size < 1024*1024,"oversized metadata")
                info=plistlib.loads(archive.extractfile(entry).read())
    require(info and info.get("CFBundleIdentifier")=="org.telegram.loom.preview","wrong or missing Telegram Info.plist")
    require(bundles,"no Swift resource bundles")
    require(screens==SCREENS, "missing real Telegram screens: "+", ".join(sorted(SCREENS-screens)))
    return {"screen_resources":sorted(screens),"bundle_count":len(bundles),"largest_asset_groups":[{"group":n,"bytes":b} for n,b in sizes.most_common(10)]}
def check(apk, tools, system, report, build_tools=None):
    build_tools = build_tools or Path(shutil.which("aapt2") or "aapt2").parent
    system_libs={p.name for p in system.glob("*.so")}
    require("libc.so" in system_libs, "need NDK Android API 28 sysroot stubs")
    with zipfile.ZipFile(apk) as z, tempfile.TemporaryDirectory() as tmp:
        inf=z.infolist(); names=[v.filename for v in inf]
        require(len(set(names))==len(names),"duplicate APK members")
        for required in ["AndroidManifest.xml","classes.dex","assets/app.tar", *(ABI+k for k in HOSTS)]:
            require(required in names,f"missing {required}")
        dex = Path(tmp)/"classes.dex"
        with z.open("classes.dex") as src, dex.open("wb") as out: shutil.copyfileobj(src,out)
        verify_manifest(subprocess.check_output([build_tools/"aapt2", "dump", "xmltree", "--file", "AndroidManifest.xml", apk], text=True))
        verify_dex(subprocess.check_output([build_tools/"dexdump", dex], text=True))
        libs={i.filename[len(ABI):]:i for i in inf if i.filename.startswith(ABI) and i.filename.endswith(".so")}
        require(all(not n.startswith("lib/") or n.startswith(ABI) for n in names),"unexpected ABI")
        require(z.getinfo("assets/app.tar").compress_type==zipfile.ZIP_DEFLATED,"app.tar must use ZIP deflate")
        with z.open("assets/app.tar") as data: summary=read_resources(data)
        rel={}
        for lib,entry in libs.items():
            require('/' not in lib and lib not in ('.','..'),"invalid library name")
            p=Path(tmp)/lib
            with z.open(entry) as src,p.open('wb') as dest:
                shutil.copyfileobj(src,dest)
            with p.open('rb') as f: hdr=f.read(20)
            require(hdr.startswith(b'\x7fELF\x02\x01\x01') and hdr[16:20]==b'\x03\x00\xb7\x00',lib+" is not little-endian ARM64 ELF DYN")
            dynamic=readelf(p,['-d','--wide'],tools/'llvm-readelf')
            needed=re.findall(r'\(NEEDED\)\s+Shared library: \[(.*?)\]',dynamic);rel[lib]=sorted(needed)
            missing=set(needed)-libs.keys()-system_libs
            require(not missing,lib+" needs missing libraries: "+", ".join(sorted(missing)))
            if lib in HOSTS:
                syms=readelf(p,['-D','--defined-only'],tools/'llvm-nm')
                exported = {row.split()[-1].split("@")[0] for row in syms.splitlines() if row.split()}
                missing = HOSTS[lib] - exported
                require(not missing, lib+" lacks exported "+", ".join(sorted(missing)))
                if lib == "libTelegram.so":
                    require("isolated_helper_main" not in exported and not any("lib"+s+".so" in needed for s in SERVICES),
                            "helper linked into the application process")
        require("libloomhost.so" in rel["libTelegram.so"],"Swift client is not linked to the real Android Loom host")
        with apk.open("rb") as stream: digest = hashlib.file_digest(stream, "sha256").hexdigest()
        summary.update({"apk_bytes":apk.stat().st_size,"apk_sha256":digest,
                     "isolated_services":sorted(SERVICES),"native_count":len(libs),"native_needed":rel,"largest_zip_members":[{"path":i.filename,"download_bytes":i.compress_size,"installed_bytes":i.file_size} for i in sorted(inf,key=lambda i:-i.compress_size)[:20]]})
    report.write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
    print(f'Verified ARM64 native entry, renderer, DT_NEEDED closure, DEX and Telegram screens; {len(libs)} libraries. {apk.stat().st_size:,} bytes.')
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("apk",type=Path);p.add_argument("--tools",required=True,type=Path);p.add_argument("--system",required=True,type=Path);p.add_argument("--report",required=True,type=Path);p.add_argument("--build-tools",type=Path)
    try: check(**vars(p.parse_args()))
    except (Invalid,zipfile.BadZipFile,tarfile.TarError,OSError,subprocess.CalledProcessError) as e: raise SystemExit(str(e))
