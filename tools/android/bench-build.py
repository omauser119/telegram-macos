#!/usr/bin/env python3
"""Fork-only glue to the pinned host. Do not publish as a speed optimization."""
from pathlib import Path
import os
def change(path, old, new):
    p=Path(path); s=p.read_text()
    if s.count(old)!=1: raise SystemExit(f"unexpected upstream change: {p}: {old[:50]}")
    p.write_text(s.replace(old,new))
host="packages/TelegramHost/Android/build.sh"
change(host, ' --swift-sdk ', ' --swift-sdks-path "$LOCAL_SWIFT_SDKS" -Xswiftc -DSAMPLE_ACCOUNT --swift-sdk ')
change(host,'    (cd "$TELEGRAM_ENGINE/native" && cargo ndk -t arm64-v8a --platform 28 build --release --lib -j "$jobs")','    test -s "$CLIENT_NATIVE_LIBRARY/libclient_native.a"')
change(host,'    (cd "$loom" && cargo ndk -t arm64-v8a --platform 28 build --release --locked -p loomhost -j "$jobs")','    test -s "$LOOM_ANDROID_HOST/libloomhost.so"')
change(host,'sips -Z "${density#*:}" "$icon" --out "$apk/icons/mipmap-${density%:*}/icon.png"', """python3 -c 'import sys; from PIL import Image; i=Image.open(sys.argv[1]); i.thumbnail((int(sys.argv[2]),)*2,Image.Resampling.LANCZOS); i.save(sys.argv[3])' "$icon" "${density#*:}" "$apk/icons/mipmap-${density%:*}/icon.png" """)
p="packages/TelegramHost/Sources/TelegramAndroid/TelegramAndroid.swift"
change(p,'    let isSample =', '''    if arguments.contains("--sample") {
        // Only the two public, offline fixture settings used by Loom's upstream measurement script.
        for (name, value) in [("TG_OFFLINE_SEED_CHATS", "200"), ("TG_OFFLINE_SEED_ONLINE","1")] {
            if arguments.contains(name + "=" + value) {
                setenv(name, value, 1)
                arguments.removeAll { $0 == name + "=" + value }
            }
        }
    }
    let isSample =''')
