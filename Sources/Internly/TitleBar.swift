import SwiftUI

private struct HeaderControls: PreferenceKey {
  static let defaultValue: [Anchor<CGRect>] = []
  static func reduce(value: inout [Anchor<CGRect>], nextValue: () -> [Anchor<CGRect>]) {
    value += nextValue()
  }
}

extension View {
  func headerControl() -> some View {
    anchorPreference(key: HeaderControls.self, value: .bounds) { [$0] }
  }

  func fullScreenTitleBar() -> some View {
    overlayPreferenceValue(HeaderControls.self) { controls in
      GeometryReader { geo in
        HeaderMonitor(exclusions: controls.map { geo[$0] })
          .allowsHitTesting(false)
          .accessibilityHidden(true)
      }
    }
  }
}

private struct HeaderMonitor: NSViewRepresentable {
  let exclusions: [CGRect]

  func makeNSView(context: Context) -> HeaderView { HeaderView() }
  func updateNSView(_ view: HeaderView, context: Context) { view.exclusions = exclusions }

  final class HeaderView: NSView {
    var exclusions: [CGRect] = []
    private var monitor: Any?
    override var isFlipped: Bool { true }

    override func viewDidMoveToWindow() {
      super.viewDidMoveToWindow()
      if let monitor {
        NSEvent.removeMonitor(monitor)
        self.monitor = nil
      }
      guard window != nil else { return }
      // Observe only the second click. AppKit keeps its normal single-click drag behavior.
      monitor = NSEvent.addLocalMonitorForEvents(matching: .leftMouseDown) { [weak self] event in
        guard event.clickCount == 2, let self, let window = self.window,
          event.window === window, window.attachedSheet == nil
        else { return event }
        let point = self.convert(event.locationInWindow, from: nil)
        guard self.bounds.contains(point), point.x >= 80,
          !self.exclusions.contains(where: { $0.insetBy(dx: -3, dy: -2).contains(point) })
        else { return event }
        window.toggleFullScreen(nil)
        return nil
      }
    }
  }
}
