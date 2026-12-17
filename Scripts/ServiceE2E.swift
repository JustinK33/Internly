import Foundation

// Runs the app's service client against a running service and checks that the library it builds
// matches what the built-in scanner finds on the same boards. Reads the network.
// Usage: Scripts/service-e2e.sh
@main enum ServiceE2E {
  static func fail(_ message: String) -> Never {
    print("FAIL: \(message)")
    exit(1)
  }

  static func main() async throws {
    let args = CommandLine.arguments
    guard args.count == 3, let url = URL(string: args[1]) else {
      fatalError("usage: ServiceE2E <service url> <boards.txt>")
    }
    let boards = try String(contentsOf: URL(fileURLWithPath: args[2]), encoding: .utf8)
    let lines = boards.components(separatedBy: .newlines).map(\.clean).filter { !$0.isEmpty }
    let client = ServiceClient(baseURL: url)

    // The service answers, takes a board list, and refuses a bad one without changing it.
    print("service version", try await client.health())
    try await client.setSources(lines)
    do {
      try await client.setSources(["workday:x:X"])
      fail("a bad board list was accepted")
    } catch ServiceError.invalid(let bad) {
      guard bad == ["workday:x:X"] else { fail("wrong lines refused: \(bad)") }
    }
    guard try await client.sources().filter({ $0.builtIn != true }).count == lines.count else { fail("the list changed") }

    // First scan into an empty library.
    var library = Library()
    guard case .done(let scan) = try await client.scan(progress: { done, total in
      if done % 40 == 0 { print("  \(done)/\(total) boards") }
    }) else { fail("the first scan did not finish") }
    let fresh = library.apply(service: scan.jobs, readOK: scan.readOK)
    print("service: \(scan.jobs.count) postings, \(scan.readOK.count) boards read, \(scan.run.failed.count) failed")
    // The library may hold fewer jobs than postings: merge folds duplicates, like two boards of
    // one company listing the same internship. Every posting must end up in it, as new or merged.
    guard fresh.count == library.jobs.count, library.jobs.count <= scan.jobs.count else {
      fail("library has \(library.jobs.count) jobs for \(scan.jobs.count) postings")
    }

    // Same boards through the built-in scanner.
    let builtin = await Scanner.run(boards)
    var reference = Library()
    for job in builtin.jobs { _ = reference.merge(job) }
    print("built-in: \(builtin.jobs.count) postings, \(builtin.success.count) boards read")
    print("libraries: service \(library.jobs.count) jobs, built-in \(reference.jobs.count) jobs")
    let both = scan.readOK.intersection(builtin.success).count
    print("boards read by both: \(both) of \(lines.count)" + (both < lines.count ? " (comparison is partial)" : ""))
    let ours = Dictionary(library.jobs.map { ($0.link.canonical, $0) }, uniquingKeysWith: { a, _ in a })
    let theirs = Dictionary(
      reference.jobs.map { ($0.link.canonical, $0) }, uniquingKeysWith: { a, _ in a })
    var problems = [String]()
    for key in Set(ours.keys).symmetricDifference(theirs.keys).sorted() {
      let onlyOurs = ours[key] != nil
      // A board that failed on one side is not a mismatch of the code.
      let board = (ours[key] ?? theirs[key])!.source
      let readBoth = scan.readOK.contains(board) && builtin.success.contains(board)
      guard readBoth else { continue }
      if onlyOurs {
        // The built-in scanner skips a posting for good when one request for it fails once, while
        // the service retries. Extra postings in the service are fine if they are real.
        print("  note: only the service found \(key)")
      } else {
        // The service keeps only the last week. Older postings are left out on purpose.
        if theirs[key]!.isFresh() { problems.append("built-in only: \(key)") }
      }
    }
    for (key, a) in ours {
      guard let b = theirs[key] else { continue }
      for (name, x, y) in [
        ("company", a.company, b.company), ("title", a.title, b.title), ("req", a.req, b.req),
        ("session", a.session, b.session), ("pay", a.pay, b.pay), ("mode", a.mode, b.mode),
        ("location", a.location, b.location), ("details", a.details, b.details),
        ("source", a.source, b.source),
      ] where x != y { problems.append("\(key) \(name): \(x.prefix(40)) != \(y.prefix(40))") }
      if a.employerID != b.employerID { problems.append("\(key) employerID") }
    }
    guard problems.isEmpty else {
      problems.forEach { print("  " + $0) }
      fail("\(problems.count) differences from the built-in scanner")
    }

    // Scanning again changes nothing the app keeps: same jobs, same ids, same first seen.
    let before = library.jobs
    guard case .done(let again) = try await client.scan(progress: { _, _ in }) else {
      fail("the second scan did not finish")
    }
    let freshAgain = library.apply(service: again.jobs, readOK: again.readOK)
    // Employers post new openings between two scans, so new postings are fine. A posting that the
    // first scan already had must not come back as new.
    let known = Set(scan.jobs.map(\.link.canonical))
    let surprise = freshAgain.filter { known.contains($0.link.canonical) }
    guard surprise.isEmpty else { fail("\(surprise.count) known postings were new on a second scan") }
    guard
      before.allSatisfy({ job in
        library.jobs.first { $0.id == job.id }.map { $0.seen == job.seen } ?? false
      })
    else { fail("a second scan changed ids or first-seen dates, or lost a job") }
    guard !again.run.firstScan else { fail("second scan reported firstScan") }
    guard scan.run.firstScan else { fail("first scan did not report firstScan") }
    print("ok: \(library.jobs.count) postings match the built-in scanner, second scan is stable")
  }
}
