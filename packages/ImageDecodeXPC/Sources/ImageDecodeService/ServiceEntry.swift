import DocumentIcons
import ImageDecodeTransport
import IsolatedProcess

#if os(Android)
@_cdecl("isolated_helper_main")
#endif
public func runImageDecodeHelper() {
    ProcessIsolatedHelper.run(.imageDecode, prepare: PortableImageDecodeService.prepare, work: PortableImageDecodeService.answer)
}

#if !os(Android)
@main enum ServiceMain { static func main() { runImageDecodeHelper() } }
#endif
