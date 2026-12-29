#!/usr/bin/env python3
import json, sys, subprocess
from pathlib import Path
p=json.load(sys.stdin)
for name in ["loom-bridge","loom-runtime","telegram-rust","loomhost"]:
    m=[pkg for pkg in p["packages"] if pkg["name"]==name]
    if len(m)!=1: raise SystemExit(f"expected one {name} package, found {len(m)}")
    print(name,m[0]["version"],m[0]["manifest_path"])
app=next(pkg for pkg in p["packages"] if pkg["name"]=="telegram-rust")
assert Path(app["manifest_path"]).resolve()==Path("rust/app/Cargo.toml").resolve()
