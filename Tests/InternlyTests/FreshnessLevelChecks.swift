import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func freshnessLevel() { verifyFreshnessLevel() }
#else
  @main enum FreshnessLevelRunner {
    static func main() {
      verifyFreshnessLevel()
      print("Freshness level checks passed")
    }
  }
#endif

func verifyFreshnessLevel() {
  let now = Date(timeIntervalSince1970: 1_800_000_000)
  func ago(_ hours: Double, _ minutes: Double = 0) -> Date { now.addingTimeInterval(-(hours * 3600 + minutes * 60)) }
  func level(boards: Date?, simplify: Date?, woke: Date? = nil) -> Freshness.Level? {
    Freshness(boards: boards, simplify: simplify).level(now: now, wokeAt: woke)
  }

  // Nothing read yet: nothing to judge
  precondition(level(boards: nil, simplify: nil) == nil)
  precondition(Freshness().label(now: now) == nil)

  // Boards: amber after 3 hours, red after 8
  precondition(level(boards: ago(2, 59), simplify: nil) == .fine)
  precondition(level(boards: ago(3, 1), simplify: nil) == .amber)
  precondition(level(boards: ago(7, 59), simplify: nil) == .amber)
  precondition(level(boards: ago(8, 1), simplify: nil) == .red)

  // Simplify is read less often: amber after 8 hours, red after 16
  precondition(level(boards: nil, simplify: ago(7, 59)) == .fine)
  precondition(level(boards: nil, simplify: ago(8, 1)) == .amber)
  precondition(level(boards: nil, simplify: ago(16, 1)) == .red)

  // The worse of the two decides, so a fresh board scan cannot hide a stale Simplify list
  precondition(level(boards: ago(0, 5), simplify: ago(9)) == .amber)
  precondition(level(boards: ago(9), simplify: ago(1)) == .red)

  // Just after a wake nothing is flagged, two minutes later it is
  precondition(level(boards: ago(9), simplify: nil, woke: now.addingTimeInterval(-60)) == .fine)
  precondition(level(boards: ago(9), simplify: nil, woke: now.addingTimeInterval(-121)) == .red)

  // The header shows the newest read, the tooltip both
  let both = Freshness(boards: ago(0, 30), simplify: ago(3))
  precondition(both.label(now: now) == "Updated 30 min ago", both.label(now: now) ?? "")
  precondition(both.detail(now: now) == "Boards 30 min ago · Simplify 3 h ago", both.detail(now: now))
  precondition(Freshness(boards: now, simplify: nil).label(now: now) == "Updated just now")
  precondition(Freshness(boards: ago(60), simplify: nil).label(now: now) == "Updated 2 d ago")
  precondition(Freshness(boards: ago(1), simplify: nil, serviceDown: true).detail(now: now).hasSuffix("scraper service not answering"))
  precondition(Freshness(boards: ago(1), simplify: nil).detail(now: now).contains("Simplify not read yet"))
}
