import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func scanWatcher() { verifyScanWatcher() }
#else
  @main enum ScanWatcherRunner {
    static func main() {
      verifyScanWatcher()
      print("Scan watcher checks passed")
    }
  }
#endif

func verifyScanWatcher() {
  let start = SuspendingClock().now
  func at(_ seconds: Double) -> SuspendingClock.Instant { start.advanced(by: .seconds(seconds)) }

  // Moving scans are never given up on, however long they take
  var moving = ScanWatcher(limit: .seconds(120))
  for step in 0..<50 {
    precondition(!moving.stalled(done: step, at: at(Double(step) * 100)))
  }

  // Waiting 120 seconds with no progress is a stall, a moment less is not
  var stuck = ScanWatcher(limit: .seconds(120))
  precondition(!stuck.stalled(done: 3, at: at(0)))
  precondition(!stuck.stalled(done: 3, at: at(119.9)))
  precondition(stuck.stalled(done: 3, at: at(120)))

  // Progress starts the count again
  var resumed = ScanWatcher(limit: .seconds(120))
  precondition(!resumed.stalled(done: 1, at: at(0)))
  precondition(!resumed.stalled(done: 1, at: at(100)))
  precondition(!resumed.stalled(done: 2, at: at(110)))
  precondition(!resumed.stalled(done: 2, at: at(200)))
  precondition(resumed.stalled(done: 2, at: at(230)))

  // The first look never stalls, whatever time it is. Sleep does not move the clock the watcher
  // is given, so a Mac that slept for hours between two looks counts only the time it was awake.
  var woken = ScanWatcher(limit: .seconds(120))
  precondition(!woken.stalled(done: 0, at: at(5_000)))
  precondition(!woken.stalled(done: 0, at: at(5_001)))
}
