#!/usr/bin/env python3
"""Reject demo, unsigned-by-other-stage, wrong-ABI or data-only outputs before publishing.
Signature verification is separately mandatory in build.sh. Never executes the APK.
"""
import argparse, collections, hashlib, json, os, pathlib, plistlib, re, subprocess, tarfile, tempfile, zipfile
from pathlib import Path, PurePosixPath

SCREENS = {"auth.root", "chatlist.list", "chat.screen"}
HOSTS = {"libTelegram.so":"telegram_android_main", "libloomhost.so":"ANativeActivity_onCreate"}
ABI="lib/arm64-v8a/"
class Invalid(ValueError): pass
def require(ok,msg):
    if not ok: raise Invalid(msg)
def readelf(lib, options, tool):
    return subprocess.check_output([os.fspath(tool), *options, os.fspath(lib)],text=True)
def read_resources(data):
    screens=set(); registered=set(); bundles=set(); info=None; names=set(); sizes=collections.Counter()
    with tarfile.open(fileobj=data,mode='r|') as archive:
        for entry in archive:
            name=PurePosixPath(entry.name); require(not name.is_absolute() and ".." not in name.parts,"invalid asset path")
            require(entry.isfile() or entry.isdir(),"unexpected entry in app.tar")
            if not entry.isfile(): continue
            require(str(name) not in names,f"duplicate payload member {name}");names.add(str(name))
            in_bundle=name.parts[0].endswith(('.bundle','.resources'))
            if in_bundle: bundles.add(name.parts[0])
            if in_bundle and name.suffix=='.loomb' and name.stem in SCREENS:
                header=archive.extractfile(entry).read(6)
                require(len(header)==6 and header[:4]==b'LOOM' and int.from_bytes(header[4:],'little')>0,
                        f'invalid compiled Loom header: {name}')
                screens.add((name.parent,name.stem))
            if in_bundle and name.name=='screens.json':
                require(entry.size<8*1024*1024,f'oversized screen manifest: {name}')
                try: headers=json.loads(archive.extractfile(entry).read())
                except (ValueError,UnicodeError): headers=None
                if isinstance(headers,list):
                    registered.update((name.parent,h['id']) for h in headers
                                      if isinstance(h,dict) and isinstance(h.get('id'),str) and h['id'] in SCREENS)
            sizes[name.parts[0]]+=entry.size
            if str(name)=='Info.plist':
                require(entry.size < 1024*1024,"oversized metadata")
                info=plistlib.loads(archive.extractfile(entry).read())
    require(info and info.get("CFBundleIdentifier")=="org.telegram.loom.preview","wrong or missing Telegram Info.plist")
    require(bundles,"no Swift resource bundles")
    ids={screen for _,screen in screens}
    require(ids==SCREENS, "missing real Telegram screens: "+", ".join(sorted(SCREENS-ids)))
    require({screen for _,screen in screens&registered}==SCREENS,"compiled Telegram screen absent from its own package manifest")
    return {"screen_resources":sorted(ids),"bundle_count":len(bundles),"largest_asset_groups":[{"group":n,"bytes":b} for n,b in sizes.most_common(10)]}
def check(apk, tools, system, report):
    system_libs={p.name for p in system.glob("*.so")}
    require("libc.so" in system_libs, "need NDK Android API 28 sysroot stubs")
    with zipfile.ZipFile(apk) as z, tempfile.TemporaryDirectory() as tmp:
        inf=z.infolist(); names=[v.filename for v in inf]
        require(len(set(names))==len(names),"duplicate APK members")
        for required in ["AndroidManifest.xml","classes.dex","assets/app.tar", *(ABI+k for k in HOSTS)]:
            require(required in names,f"missing {required}")
        require(z.read("classes.dex")[:4]==b"dex\n","invalid classes.dex")
        libs={i.filename[len(ABI):]:i for i in inf if i.filename.startswith(ABI) and i.filename.endswith(".so")}
        require(all(not n.startswith("lib/") or n.startswith(ABI) for n in names),"unexpected ABI")
        with z.open("assets/app.tar") as data: summary=read_resources(data)
        rel={}
        for lib,entry in libs.items():
            require('/' not in lib and lib not in ('.','..'),"invalid library name")
            p=Path(tmp)/lib
            with z.open(entry) as src,p.open('wb') as dest:
                import shutil
                shutil.copyfileobj(src,dest)
            with p.open('rb') as f: hdr=f.read(20)
            require(hdr.startswith(b'\x7fELF\x02\x01\x01') and hdr[16:20]==b'\x03\x00\xb7\x00',lib+" is not little-endian ARM64 ELF DYN")
            dynamic=readelf(p,['-d','--wide'],tools/'llvm-readelf')
            needed=re.findall(r'\(NEEDED\)\s+Shared library: \[(.*?)\]',dynamic);rel[lib]=sorted(needed)
            missing=set(needed)-libs.keys()-system_libs
            require(not missing,lib+" needs missing libraries: "+", ".join(sorted(missing)))
            if lib in HOSTS:
                syms=readelf(p,['-D','--defined-only'],tools/'llvm-nm')
                require(any(row.split() and row.split()[-1].split('@')[0]==HOSTS[lib] for row in syms.splitlines()),lib+" lacks exported "+HOSTS[lib])
        require("libloomhost.so" in rel["libTelegram.so"],"Swift client is not linked to the real Android Loom host")
        with apk.open("rb") as stream: digest = hashlib.file_digest(stream, "sha256").hexdigest()
        summary.update({"apk_bytes":apk.stat().st_size,"apk_sha256":digest,
                     "native_count":len(libs),"native_needed":rel,"largest_zip_members":[{"path":i.filename,"download_bytes":i.compress_size,"installed_bytes":i.file_size} for i in sorted(inf,key=lambda i:-i.compress_size)[:20]]})
    report.write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
    print(f'Verified ARM64 native entry, renderer, DT_NEEDED closure, DEX and Telegram screens; {len(libs)} libraries. {apk.stat().st_size:,} bytes.')
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("apk",type=Path);p.add_argument("--tools",required=True,type=Path);p.add_argument("--system",required=True,type=Path);p.add_argument("--report",required=True,type=Path)
    try: check(**vars(p.parse_args()))
    except (Invalid,zipfile.BadZipFile,tarfile.TarError,OSError,subprocess.CalledProcessError) as e: raise SystemExit(str(e))
