#!/usr/bin/env python3
"""Verify the full public Telegram app C ABI in the single Android window host."""
import json, os, subprocess, sys
from pathlib import Path
ndk=Path(os.environ["ANDROID_NDK_HOME"])/"toolchains/llvm/prebuilt/linux-x86_64/bin"
header=Path("packages/TelegramRust/Sources/CTelegramRust/telegram_rust.h")
tree=json.loads(subprocess.check_output([str(ndk/"clang"),"--target=aarch64-linux-android28","-x","c","-fsyntax-only","-Xclang","-ast-dump=json",str(header)]))
required={node["name"] for node in tree["inner"] if node.get("kind")=="FunctionDecl" and (node.get("name","").startswith("telegram_") or node.get("name","") in ["loom_bridge_read","loom_bridge_free"]) and node.get("storageClass")!="static"}
actual={line.split()[-1] for line in subprocess.check_output([str(ndk/"llvm-nm"),"-D","--defined-only",sys.argv[1]],text=True).splitlines() if line.split()}
missing=sorted(required-actual)
print(f"Telegram app native ABI: {len(required)} declared; {len(required)-len(missing)} exported")
if missing: raise SystemExit("Missing production Telegram Rust functions: "+", ".join(missing))
