import Foundation
import Observation

// Views watch this to draw a logo as soon as it has been found.
@MainActor @Observable final class LogoBoard {
  static let shared = LogoBoard()
  var version = 0
}

// Looks up the logos of companies that have none, a few at a time. Asking while a sweep runs
// does not start a second one, it makes the running one go around once more.
@MainActor final class LogoSweeper {
  private var running = false
  private var again = false

  // Returns how many companies were looked up. Zero if a sweep was already running.
  func sweep(
    pending: @MainActor () -> [String],
    lookup: @escaping @Sendable (String) async -> LogoResult,
    record: @MainActor (String, LogoResult) -> Void,
    limit: Int = 3
  ) async -> Int {
    guard !running else {
      again = true
      return 0
    }
    running = true
    defer { running = false }
    var looked = 0
    repeat {
      again = false
      let names = pending()
      await withTaskGroup(of: (String, LogoResult).self) { group in
        var active = 0
        for name in names {
          if active == limit, let (done, result) = await group.next() {
            record(done, result)
            looked += 1
            active -= 1
          }
          group.addTask { (name, await lookup(name)) }
          active += 1
        }
        while let (done, result) = await group.next() {
          record(done, result)
          looked += 1
        }
      }
    } while again && !Task.isCancelled
    return looked
  }
}
