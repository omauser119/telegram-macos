import IsolatedProcess
import LottieRenderCore
import LottieRenderHelper
import LottieRenderPortable

#if os(Android)
@_cdecl("isolated_helper_main")
#endif
public func runLottieRenderHelper() {
    let gate = LottieMemoryGate()
    ProcessIsolatedHelper.run(.lottieRender) { request, isCancelled in gate.answer(request, isCancelled: isCancelled) }
}

#if !os(Android)
@main enum ServiceMain { static func main() { runLottieRenderHelper() } }
#endif
