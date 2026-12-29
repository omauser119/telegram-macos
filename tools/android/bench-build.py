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
# Linux SwiftPM evaluates the manifest on the host, not Android: don't link Linux desktop/X11 helpers.
m="packages/TelegramHost/Package.swift"
change(m, 'let services: [Target.Dependency] = [.product(name: "PlatformLinux", package: "PlatformServices")]', 'let services: [Target.Dependency] = androidLibrary == nil ? [.product(name: "PlatformLinux", package: "PlatformServices")] : []')
change(m, 'let linuxStart: [Target.Dependency] = [.product(name: "LinuxServices", package: "LinuxServices")]', 'let linuxStart: [Target.Dependency] = androidLibrary == nil ? [.product(name: "LinuxServices", package: "LinuxServices")] : []')
change(m, 'let platformPackages: [Package.Dependency] = [.package(name: "LinuxServices", path: "../LinuxServices")]', 'let platformPackages: [Package.Dependency] = androidLibrary == nil ? [.package(name: "LinuxServices", path: "../LinuxServices")] : []')
change(host, '    "${build[@]}" --product Telegram --jobs "$jobs"', '    CARGO_BUILD_JOBS="$jobs" bash "$root/rust/app/build.sh"\n    "${build[@]}" --product Telegram --jobs "$jobs"')
p="packages/TelegramHost/Sources/TelegramAndroid/TelegramAndroid.swift"
change(p,'    let isSample =', '''    let isMediaBench = arguments.contains("--sample") && arguments.contains("--stress-media")
    arguments.removeAll { $0 == "--stress-media" }
    if isMediaBench {
        setenv("TG_OFFLINE_SEED_STRESS", "300", 1)
        setenv("TG_OFFLINE_SEED_STRESS_RATE", "0", 1)
        setenv("TG_OFFLINE_SEED_STRESS_PEER", "8597704992", 1)
        setenv("TG_OFFLINE_SEED_ONLINE", "1", 1)
    }
    let isSample =''')
change(p,'start.start(sample: isSample ?', 'start.start(first: isMediaBench ? "chat.screen" : nil, state: isMediaBench ? ["peerId": .int(8597704992)] : [:], sample: isSample ?')

# A/B Swift patch: exact 2dd1aaf356947fd8fcc6e077672eb33f7552da44 delta,
# identical renderer, engine input, credentials-free sample account across builds.
history = "packages/ChatCore/Sources/ChatCore/ChatLoomHistoryModel.swift"
if os.environ.get("BENCH_SWIFT") == "swift":
    change(history, """        let structural = !deleted.isEmpty || !transition.inserted.isEmpty
        if structural {""", """        let structural = !deleted.isEmpty || !transition.inserted.isEmpty
        if !deleted.isEmpty {""")
    change(history, """        if structural {
            reindexRows()
        }
        if list.isEmpty""", """        if !deleted.isEmpty {
            reindexRows()
        }
        if list.isEmpty""")
    change(history, """        if structural {
            reindexRows()
        }
        invalidateGeometry()""", """        if !transition.inserted.isEmpty {
            reindexRows()
        }
        invalidateGeometry()""")
# Instrument exactly the changed structural merge segment in both versions;
# this is independent evidence from the real UI, not a claim about scrolling FPS.
change(history, "        let structural = !deleted.isEmpty || !transition.inserted.isEmpty", """        let benchStarted = DispatchTime.now().uptimeNanoseconds
        let structural = !deleted.isEmpty || !transition.inserted.isEmpty""")
anchor = """
        var morphable = Set<AnyHashable>()
"""
change(history, anchor, '''
        let benchElapsed = DispatchTime.now().uptimeNanoseconds - benchStarted
        if structural {
            NSLog("LOOM_QA_MERGE ns=\\(benchElapsed) removed=\\(deleted.count) inserted=\\(transition.inserted.count) rows=\\(list.count)")
        }
''' + anchor)

# Android Swift Foundation does not reexport POSIX read/write/close.
# Import the SDK's existing Android libc module and preserve the exact syscall,
# parameters, flags, errno/EINTR/retry semantics. No workaround on other OSes.
zipfile = "packages/BoundedInflate/Sources/ZipArchive/ZipFile.swift"
exportfile = "packages/ChatExportUI/Sources/ExportArchive/ExportFiles.swift"
for p in [zipfile, exportfile]:
    change(p, "import Foundation\n", "import Foundation\n#if canImport(Android)\nimport Android\n#endif\n")
for p, line, function in [
    (zipfile, "            let count = Foundation.read(descriptor, &buffer, buffer.count)", "read"),
    (zipfile, "        Foundation.close(descriptor) == 0", "close"),
    (exportfile, "                let result = Foundation.write(handle.fileDescriptor, pending, pending.count)", "write"),
]:
    indent=line[:len(line)-len(line.lstrip())]
    android=line.replace("Foundation."+function, "Android."+function)
    change(p,line,indent+"#if canImport(Android)\n"+android+"\n"+indent+"#else\n"+line+"\n"+indent+"#endif")

# Pin-to-pin API compatibility already applied in fresh upstream tg-macos loom:
# LoomHeadlessPage.open returns LoomRustSession and delegate signatures use it.
# Only the six remaining production type references change, no plugin behavior.
import re
for p,count in [
  ("packages/LoomPlugins/Sources/LoomPluginsCore/PluginReview.swift",2),
  ("packages/LoomPlugins/Sources/LoomPlugins/PluginRuntime.swift",4),
]:
    p=Path(p)
    s,n=re.subn(r"\bLoomRuntime\b","LoomRustSession",p.read_text())
    assert n==count,(p,n)
    p.write_text(s)

# Compatibility guards in the existing Swift-renderer Android path.
# Screen.hostedPage and its entire RustHostedPage implementation are excluded
# by upstream on Android; Screen.drawsRustPage is a constant false there.
# Only native-hosted operations are guarded. Keep Swift fallback behavior,
# images/transitions/input/3D driver and capture protections.
r = "packages/Loom/Sources/LoomUI/Renderer/"
def guard(path, block):
    # Preserve original source for all targets that compile hostedPage.
    indent=block[:len(block)-len(block.lstrip())]
    change(path,block,indent+"#if LOOM_PORTABLE && !os(Android)\n"+block+"\n"+indent+"#endif")
p=r+"DesktopStage.swift"
change(p, """        guard let root = runtime.root, drawsRustPage, hostedPage?.handle != nil else { return .failed }
        return leavingOutProtected { picture(of: root, in: CGRect(origin: .zero, size: size), over: nil, scale: 1) }""",
"""        #if LOOM_PORTABLE && !os(Android)
        guard let root = runtime.root, drawsRustPage, hostedPage?.handle != nil else { return .failed }
        return leavingOutProtected { picture(of: root, in: CGRect(origin: .zero, size: size), over: nil, scale: 1) }
        #else
        // Native presentation capture is only used by desktop proof;
        // upstream's drawsRustPage=false makes the preceding guard fail on Android.
        return .failed
        #endif""")
change(p, "        let redacted = painter.leavesOutProtected && element === runtime.root && drawsRustPage ? hostedPage?.handle : nil",
"""        #if LOOM_PORTABLE && !os(Android)
        let redacted = painter.leavesOutProtected && element === runtime.root && drawsRustPage ? hostedPage?.handle : nil
        #else
        let redacted: UInt64? = nil
        #endif""")
guard(p, """            if let redacted = redacted ?? (element === runtime.root && drawsRustPage ? hostedPage?.handle : nil) {
                shown = loom_host_page_public_picture(redacted, Float(size.width), Float(size.height), Float(scale), -Float(frame.minX), -Float(frame.minY))
                return
            }""")
guard(p,"        for view in order where view.followsScroll && (view.surface as? Screen)?.hostedPage?.advanceSlots(at: time) == true { view.mountMedia() }")
p=r+"Flights.swift"
guard(p,"        if source != nil && !screen.top.drawing { _ = screen.hostedPage?.conceal(in: screen, flights: self, onLaunch: true) }")
guard(p,"        for screen in documents where screen.drawsRustPage && screen.hostedPage?.hasLeavingViews != true { screen.wakeHostedPage() }")
p=r+"OpeningPress.swift"
guard(p,"        _ = hostedPage?.readMotion()")
p=r+"Scenes.swift"
change(p, '    var isRunning: Bool { screen.drawsRustPage || screen.runtime.pageSession != nil ? screen.hostedPage?.observe([.string("sceneMotion")])?.firstFlag == true : shown.contains { $0.cancelFrames != nil } }',
'''    var isRunning: Bool {
        #if LOOM_PORTABLE && !os(Android)
        if screen.drawsRustPage || screen.runtime.pageSession != nil { return screen.hostedPage?.observe([.string("sceneMotion")])?.firstFlag == true }
        #endif
        return shown.contains { $0.cancelFrames != nil }
    }''')
change(p, """                if turn != nil { scene?.driver.advance(dt) }
                else if let screen, !screen.drawing { _ = screen.hostedPage?.advanceSlots(at: screen.clock.advanced) }""",
"""                #if LOOM_PORTABLE && !os(Android)
                if turn != nil { scene?.driver.advance(dt) }
                else if let screen, !screen.drawing { _ = screen.hostedPage?.advanceSlots(at: screen.clock.advanced) }
                #else
                // Existing Swift-driver clock from the earlier Android host.
                scene?.driver.advance(dt)
                #endif""")
guard(p,"        if screen.drawsRustPage { return screen.hostedPage?.physicsPointer(0, point, scene: hit.scene.element) == true }")
guard(p, """        if screen.drawsRustPage {
            if screen.hostedPage?.physicsPointer(1, point, scene: scene.element) == true { loom_host_redraw() }
            return
        }""")
change(p, """        if screen.drawsRustPage, let scene = pressed {
            pressed = nil
            _ = screen.hostedPage?.physicsPointer(point == nil ? 8 : 2, point ?? .zero, scene: scene.element)
        } else if let scene = pressed {""",
"""        #if LOOM_PORTABLE && !os(Android)
        if screen.drawsRustPage, let scene = pressed {
            pressed = nil
            _ = screen.hostedPage?.physicsPointer(point == nil ? 8 : 2, point ?? .zero, scene: scene.element)
        }
        #endif
        if let scene = pressed {""")
guard(p, """            if screen.drawsRustPage {
                let point = scene === over?.scene ? pointer : nil
                if screen.hostedPage?.physicsPointer(3, point ?? CGPoint(x: -1, y: -1), scene: scene.element) == true { changed = true }
                continue
            }""")
p=r+"Screen.swift"
guard(p,"                hostedPage?.remove(id, through: hosted.generation)")
guard(p, """            if e.isPager { hostedPage?.holdPager(e, at: CGFloat(step.newOffset)) }
            hostedPage?.isAwake = true""")
