import CAndroidProcess
import Foundation
import PlatformServices
import IsolatedProcess
#if CHECK_IMAGE
import ImageDecodeXPC
#else
import LottieRenderCore
#endif

// This library is linked into the private instrumentation APK only, never into Telegram.
#if !CHECK_IMAGE
private func waitFor<T>(_ body: (@escaping (Result<T, IsolatedServiceError>) -> Void) -> Void) -> T? {
    let signal = DispatchSemaphore(value: 0)
    var reply: T?
    body { reply = try? $0.get(); signal.signal() }
    return signal.wait(timeout: .now() + 45) == .success ? reply : nil
}

#endif

@_cdecl("Java_org_telegram_loom_mediasmoke_Checks_run")
public func runMediaSmoke(_ env: UnsafeMutableRawPointer?, _ type: UnsafeMutableRawPointer?) -> Int32 {
    guard telegram_android_install_media() else { return 7 }
    let folder = "/data/user/0/org.telegram.loom.mediasmoke/cache"
    guard FileManager.default.fileExists(atPath: folder) else { return 1 }
    func fixture(_ name: String) -> Data? { try? Data(contentsOf: URL(fileURLWithPath: folder).appendingPathComponent(name)) }
    #if CHECK_IMAGE
    let service = Platform.headless(isolatedHelpers: ProcessIsolatedBackend(helpers: ["ImageDecodeService"])).isolatedService(.imageDecode)
    let client = ImageDecodeClient(cachesResults: false) { service }
    for (name, tolerance): (String, Int) in [("avatar.jpg", 5), ("avatar.webp", 0)] {
        guard let data = fixture(name), case let .success(out) = client.decodeSynchronouslyWithStatus(data, timeout: 30),
              let p = out.raster, p.width == 64, p.height == 32, let rgba = p.pixels?.premultipliedRGBA, rgba.count == 64*32*4 else { return 2 }
        for (x,y,expected) in [(16,8,[255,0,0,255]),(48,8,[0,255,0,255]),(16,24,[0,0,255,255]),(48,24,[255,255,255,255])] {
            let i = rgba.startIndex + 4 * (y*64+x)
            guard (0..<4).allSatisfy({ abs(Int(rgba[i+$0])-expected[$0]) <= tolerance }) else { return 3 }
        }
    }
    #else
    let service = Platform.headless(isolatedHelpers: ProcessIsolatedBackend(helpers: ["LottieRenderService"])).isolatedService(.lottieRender)
    let lottie = LottieIsolatedClient(service: { service })
    guard let tgs = fixture("builtin.tgs"), tgs.starts(with: [0x1f,0x8b]),
          let anim = waitFor({ lottie.open(tgs, completion: $0) }), anim.start == 0, anim.end >= 15, anim.fps == 60 else { return 4 }
    var visible = Set<Data>()
    for (index, reference): (Int32, Int) in [(0, 2064), (7, 2528), (15, 2400)] {
        guard let batch = LottieFrameBatch(frame: index, count: 1, step: 1, width: 96, height: 96, bytesPerRow: 384),
              let frames = waitFor({ lottie.render(anim, batch, completion: $0) }), let pixels = frames.frames.first,
              pixels.count == 96*96*4 else { return 5 }
        let painted = stride(from: 3, to: pixels.count, by: 4).reduce(0) { $0 + (pixels[pixels.startIndex+$1] == 0 ? 0 : 1) }
        // Allow edge-rasterization differences between architectures, not blank/wrong frames.
        guard abs(painted-reference) <= 128 else { return 5 }
        visible.insert(pixels)
    }
    guard visible.count == 3, waitFor({ lottie.close(anim, completion: $0) }) != nil else { return 6 }
    #endif
    return 0
}
