import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func freshness() { verifyFreshness() }
#else
  @main enum FreshnessRunner {
    static func main() {
      verifyFreshness()
      print("Freshness checks passed")
    }
  }
#endif

func verifyFreshness() {
  let now = Date(timeIntervalSince1970: 1_800_000_000)
  func days(_ n: Double) -> Date { now.addingTimeInterval(-n * 86400) }
  func opening(_ name: String, opened: Date? = nil, seen: Date? = nil) -> Job {
    var job = Job(company: "Co", title: name, link: "https://x.example/\(name)")
    job.opened = opened
    job.seen = seen ?? now
    job.checked = now
    return job
  }

  // A week from the posted date, or from first seen when there is no posted date
  precondition(opening("a", opened: days(6.9)).isFresh(now))
  precondition(opening("b", opened: days(7)).isFresh(now))
  precondition(!opening("c", opened: days(7.01)).isFresh(now))
  precondition(opening("d", opened: nil, seen: days(2)).isFresh(now))
  precondition(!opening("e", opened: nil, seen: days(9)).isFresh(now))
  precondition(opening("f", opened: days(1), seen: days(30)).isFresh(now), "posted date wins")

  // The cleanup removes only openings nobody acted on
  var db = Library()
  let old = days(10)
  var applied = opening("applied", opened: old); applied.stage = .applied
  var pending = opening("pending", opened: old); pending.stage = .pending
  var interview = opening("interview", opened: old); interview.stage = .interview
  var dated = opening("dated", opened: old); dated.applied = old
  var pathed = opening("pathed", opened: old); pathed.path = [Step(stage: .applied)]
  var hidden = opening("hidden", opened: old); hidden.hidden = true
  db.jobs = [
    opening("stale", opened: old), hidden, opening("fresh", opened: days(2)),
    opening("undated-old", opened: nil, seen: old), applied, pending, interview, dated, pathed,
  ]
  let removed = db.removeStale(now: now)
  let kept = Set(db.jobs.map(\.title))
  precondition(removed == 3, "removed \(removed)")
  precondition(kept == ["fresh", "applied", "pending", "interview", "dated", "pathed"], "\(kept)")
  precondition(db.lastCleanup == now)

  // Once a day
  precondition(!db.cleanupDue(now: now.addingTimeInterval(86400 - 60)))
  precondition(db.cleanupDue(now: now.addingTimeInterval(86400)))
  precondition(Library().cleanupDue(now: now))

  // A scan cannot bring a deleted opening back, but can still update one that is here
  var scanned = Library()
  precondition(!scanned.take(opening("stale", opened: old), now: now))
  precondition(scanned.jobs.isEmpty)
  precondition(scanned.take(opening("new", opened: days(1)), now: now) && scanned.jobs.count == 1)
  scanned.jobs[0].opened = old  // the same posting, now old, is already known
  var again = opening("new", opened: old)
  again.details = "updated"
  _ = scanned.take(again, now: now)
  precondition(scanned.jobs.count == 1 && scanned.jobs[0].details == "updated")

  // Older files without the new field still load, and the date survives a round trip
  let loaded = try? JSONDecoder().decode(Library.self, from: Data(#"{"jobs":[]}"#.utf8))
  precondition(loaded?.lastCleanup == nil)
  var stamped = Library()
  stamped.lastCleanup = Date(timeIntervalSince1970: 1_700_000_000)
  let again2 = try? JSONDecoder().decode(Library.self, from: JSONEncoder().encode(stamped))
  precondition(again2?.lastCleanup == stamped.lastCleanup)

  // Deleting an entry by hand removes it and its custom column text, and only it
  var mine = Library()
  let keep = opening("keep"), drop = opening("drop")
  mine.jobs = [keep, drop]
  mine.values[drop.id.uuidString] = ["Notes": "x"]
  mine.values[keep.id.uuidString] = ["Notes": "y"]
  precondition(mine.remove(UUID()) == nil && mine.jobs.count == 2)
  precondition(mine.remove(drop.id)?.title == "drop")
  precondition(mine.jobs.map(\.title) == ["keep"] && mine.values[drop.id.uuidString] == nil)
  precondition(mine.values[keep.id.uuidString]?["Notes"] == "y")

  // A posting that does not say how the work is done could be any of the three
  var unknown = opening("u"); unknown.mode = "Unspecified"
  var remote = opening("r"); remote.mode = "Remote"
  var blank = opening("b2"); blank.mode = ""
  precondition(unknown.modeLabel == "Onsite, Hybrid, Remote" && blank.modeLabel == unknown.modeLabel)
  precondition(remote.modeLabel == "Remote")
  precondition(unknown.offers("Hybrid") && unknown.offers("") && blank.offers("Onsite"))
  precondition(remote.offers("Remote") && remote.offers("") && !remote.offers("Hybrid"))

  // Only company boards are checked before opening the apply page
  var board = opening("b"); board.source = "greenhouse:a:A"
  var listed = opening("l"); listed.source = "simplify:summer2027"
  precondition(board.needsCheck && !listed.needsCheck && listed.isFromList && !board.isFromList)
  precondition(!opening("none").needsCheck, "a job added by hand has nothing to check")

  // The service's built in source is not part of the editable board list
  let sources = Data(
    #"{"sources":[{"line":"greenhouse:a:A","jobs":1,"builtIn":false},{"line":"simplify:summer2027","jobs":9,"builtIn":true}]}"#.utf8)
  let decoded = try? JSONDecoder().decode([String: [SourceInfo]].self, from: sources)
  precondition(decoded?["sources"]?.map(\.builtIn) == [false, true])
}
