#!/usr/bin/env python3
"""Validate the actual APK imports and isolated helper process dependencies."""
import json, os, subprocess, sys, tempfile, re
from pathlib import Path
from zipfile import ZipFile
readelf = Path(os.environ["ANDROID_HOME"])/"ndk/28.2.13676358/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-readelf"
with ZipFile(sys.argv[1]) as z, tempfile.TemporaryDirectory() as directory:
    libs={Path(n).name:n for n in z.namelist() if n.startswith("lib/arm64-v8a/") and n.endswith(".so")}
    memo={}
    def info(lib):
        if lib in memo: return memo[lib]
        path=Path(directory)/lib
        path.write_bytes(z.read(libs[lib]))
        needed=re.findall(r"Shared library: \[(.*?)\]",subprocess.check_output([str(readelf),"-d",str(path)],text=True))
        syms=subprocess.check_output([str(readelf),"--wide","--dyn-syms",str(path)],text=True)
        imports=sorted({x.split()[-1].split("@")[0] for x in syms.splitlines() if " UND " in x and x.split()})
        path.unlink()
        memo[lib]=needed,imports
        return memo[lib]
    def closure(lib):
        seen=set()
        stack=[lib]
        while stack:
            name=stack.pop()
            if name in seen: continue
            seen.add(name)
            if name in libs:
                stack.extend(info(name)[0])
        return seen
    result={}
    for lib in ["libTelegram.so","libLottieRenderService.so","libImageDecodeService.so"]:
        deps=closure(lib)
        _,imports=info(lib)
        result[lib]={"needed":info(lib)[0],"all_dependencies":sorted(deps),"native_page_imports":sorted(x for x in imports if x in ["loom_host_page_place","loom_host_page_draw"]),"telegram_imports":sum(x.startswith("telegram_") for x in imports)}
        if lib=="libTelegram.so":
            assert "libloomhost.so" in deps and "libtelegram_rust.so" not in deps, ("main process bridge topology",deps)
        else:
            assert "libtelegram_rust.so" in deps and "libloomhost.so" not in deps, ("isolated helper bridge topology",lib,deps)
    print(json.dumps(result,indent=2))
