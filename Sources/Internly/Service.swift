import Foundation

// Talks to the scraper service. See docs/scraper-service/architecture.md.
enum ServiceError: Error, Equatable {
  case unreachable  // nothing answered: not running, wrong address or timed out
  case invalid([String])  // the service refused these board lines
  case failed(String)  // it answered, but the answer is an error or makes no sense
}

struct RunInfo: Decodable {
  var id: String, status: String
  var done: Int, total: Int, checked: Int, jobs: Int
  var failed: [String]
  var new: Int, removed: Int
  var firstScan: Bool
  var error: String?
  var startedAt: Date
}

struct SourceInfo: Decodable {
  var line: String
  var jobs: Int
  var lastOk: Date?
  var lastError: String?
  var builtIn: Bool?  // part of the service, not on the editable board list
}

// The result of one scan: the live postings, and which boards were read during it.
struct ServiceScan {
  var run: RunInfo
  var jobs: [Job]
  var readOK: Set<String>
  var boardsRead: Int  // company boards read, not counting the built-in Simplify list
}

struct ServiceStatus: Decodable {
  var running: Bool
  var done: Int, total: Int
  var offline: Bool?
  var lastRun: RunInfo?
  var lastSuccessAt: Date?
  var simplifyLastOk: Date?
}

// How old the openings are, and whether that is a problem. The boards are scanned every hour and the
// Simplify list is read every 4 hours, so each has its own limits. The newest of the two is what the
// header shows, the worse of the two decides the color.
struct Freshness: Equatable {
  enum Level: Int, Comparable {
    case fine, amber, red
    static func < (a: Level, b: Level) -> Bool { a.rawValue < b.rawValue }
  }
  var boards: Date?
  var simplify: Date?
  var serviceDown = false

  // Nil when nothing has been read yet (first launch), so there is nothing to judge.
  // ponytail: the first 2 minutes after a wake are never flagged, the refresh needs that long;
  // a smarter check would wait for the refresh itself.
  func level(now: Date, wokeAt: Date? = nil) -> Level? {
    guard boards != nil || simplify != nil else { return nil }
    if let wokeAt, now.timeIntervalSince(wokeAt) < 120 { return .fine }
    func grade(_ date: Date?, amber: Double, red: Double) -> Level {
      guard let date else { return .fine }
      let age = now.timeIntervalSince(date)
      return age > red ? .red : age > amber ? .amber : .fine
    }
    return max(grade(boards, amber: 3 * 3600, red: 8 * 3600), grade(simplify, amber: 8 * 3600, red: 16 * 3600))
  }

  func label(now: Date) -> String? {
    guard let newest = [boards, simplify].compactMap({ $0 }).max() else { return nil }
    return "Updated " + Self.age(of: newest, now: now)
  }

  func detail(now: Date) -> String {
    var parts = [
      "Boards " + (boards.map { Self.age(of: $0, now: now) } ?? "not read yet"),
      "Simplify " + (simplify.map { Self.age(of: $0, now: now) } ?? "not read yet"),
    ]
    if serviceDown { parts.append("scraper service not answering") }
    return parts.joined(separator: " · ")
  }

  static func age(of date: Date, now: Date) -> String {
    let minutes = Int(max(0, now.timeIntervalSince(date)) / 60)
    if minutes < 1 { return "just now" }
    if minutes < 60 { return "\(minutes) min ago" }
    if minutes < 48 * 60 { return "\(minutes / 60) h ago" }
    return "\(minutes / 1440) d ago"
  }
}

enum ScanOutcome {
  case done(ServiceScan)
  case stalled  // stopped moving: it goes on in the service and is picked up later
  case offline  // no network, so nothing was scanned
}

// Decides when to stop waiting for a scan that is not moving. The caller hands it the time from a
// clock that stops while the Mac sleeps, so sleeping can never look like a stall.
struct ScanWatcher {
  var limit: Duration
  private var done = -1
  private var moved: SuspendingClock.Instant?
  init(limit: Duration = .seconds(120)) { self.limit = limit }
  mutating func stalled(done now: Int, at instant: SuspendingClock.Instant) -> Bool {
    guard let moved, now == done else {
      done = now
      moved = instant
      return false
    }
    return moved.duration(to: instant) >= limit
  }
}

struct BoardList {
  var sources: [SourceInfo]
  var isDefault: Bool  // still the list the service started with
}

// Which board list wins when the app meets a service. A service that still has its starting list
// takes the app's, if the app has its own. A service whose list someone changed keeps it.
enum BoardSync {
  case send, adopt, keep

  static func decide(serviceIsDefault: Bool, local: String, defaults: String) -> BoardSync {
    guard serviceIsDefault else { return .adopt }
    return lines(local) == lines(defaults) ? .keep : .send
  }
  static func lines(_ text: String) -> [String] {
    text.components(separatedBy: .newlines).map(\.clean).filter { !$0.isEmpty }
  }
}

struct ServiceClient {
  var baseURL: URL
  var session = URLSession.shared
  var token: String?  // the service started by the app wants it, one started by hand does not

  func health() async throws -> String {
    struct Health: Decodable { var version: String }
    return try decode(Health.self, from: await send("GET", "/v1/health", timeout: 3)).version
  }

  func jobs() async throws -> [Job] {
    let items = try decode(ServiceJobs.self, from: await send("GET", "/v1/jobs")).jobs
    return items.filter { $0.removedAt == nil }.map(\.job.job)
  }

  func sources() async throws -> [SourceInfo] {
    struct Sources: Decodable { var sources: [SourceInfo] }
    return try decode(Sources.self, from: await send("GET", "/v1/sources")).sources
  }

  func boardList() async throws -> BoardList {
    struct Reply: Decodable {
      var sources: [SourceInfo]
      var isDefault: Bool?
    }
    let reply = try decode(Reply.self, from: await send("GET", "/v1/sources"))
    return BoardList(
      sources: reply.sources.filter { $0.builtIn != true }, isDefault: reply.isDefault ?? false)
  }

  @discardableResult
  func setSources(_ lines: [String]) async throws -> [SourceInfo] {
    struct Sources: Decodable { var sources: [SourceInfo] }
    let body = try JSONEncoder().encode(["boards": lines])
    return try decode(Sources.self, from: await send("PUT", "/v1/sources", body: body)).sources
  }

  func startRun() async throws -> RunInfo {
    try decode(RunInfo.self, from: await send("POST", "/v1/runs"))
  }

  func run(_ id: String) async throws -> RunInfo {
    try decode(RunInfo.self, from: await send("GET", "/v1/runs/\(id)"))
  }

  func status() async throws -> ServiceStatus {
    try decode(ServiceStatus.self, from: await send("GET", "/v1/status", timeout: 5))
  }

  // What a finished run left behind: its postings, and which boards it read.
  func collect(_ run: RunInfo) async throws -> ServiceScan {
    let live = try await jobs()
    // A board counts only if it was read during this scan. Older reads say nothing about it now.
    // The Simplify list is read on its own, slower schedule, so a read in the last 5 hours counts.
    let read = try await sources().filter {
      let ok = $0.lastOk ?? .distantPast
      return ok >= run.startedAt || ($0.builtIn == true && Date().timeIntervalSince(ok) < 5 * 3600)
    }
    return ServiceScan(
      run: run, jobs: live, readOK: Set(read.map(\.line)),
      boardsRead: read.filter { $0.builtIn != true }.count)
  }

  // Start a scan, or join the one running, and wait for it. `progress` gets boards done and total.
  // It gives up waiting only when the scan stops moving, judged on a clock that stands still while
  // the Mac sleeps, so a sleep in the middle of a scan is not a stall. The scan carries on in the
  // service either way.
  func scan(
    pollEvery: Duration = .seconds(1), stall: Duration = .seconds(120),
    clock: SuspendingClock = SuspendingClock(),
    progress: @Sendable (Int, Int) async -> Void
  ) async throws -> ScanOutcome {
    var run = try await startRun()
    var watcher = ScanWatcher(limit: stall)
    while run.status == "running" {
      await progress(run.done, run.total)
      if watcher.stalled(done: run.done, at: clock.now) { return .stalled }
      try await Task.sleep(for: pollEvery)
      run = try await self.run(run.id)
    }
    if run.status == "offline" { return .offline }
    guard run.status == "done" else { throw ServiceError.failed(run.error ?? "the scan failed") }
    return .done(try await collect(run))
  }

  private func send(_ method: String, _ path: String, body: Data? = nil, timeout: Double = 20)
    async throws -> Data
  {
    var request = URLRequest(url: baseURL.appending(path: path), timeoutInterval: timeout)
    request.httpMethod = method
    if let token { request.setValue("Bearer \(token)", forHTTPHeaderField: "authorization") }
    if let body {
      request.httpBody = body
      request.setValue("application/json", forHTTPHeaderField: "content-type")
    }
    let data: Data, response: URLResponse
    do { (data, response) = try await session.data(for: request) } catch is URLError {
      throw ServiceError.unreachable
    }
    guard let http = response as? HTTPURLResponse else { throw ServiceError.failed("no response") }
    if http.statusCode == 422 {
      struct Refused: Decodable {
        struct Detail: Decodable { var invalid: [String] }
        var detail: Detail
      }
      if let refused = try? JSONDecoder().decode(Refused.self, from: data) {
        throw ServiceError.invalid(refused.detail.invalid)
      }
    }
    guard (200..<300).contains(http.statusCode) else {
      throw ServiceError.failed("status \(http.statusCode)")
    }
    return data
  }

  private func decode<T: Decodable>(_ type: T.Type, from data: Data) throws -> T {
    let decoder = JSONDecoder()
    decoder.dateDecodingStrategy = .iso8601
    do { return try decoder.decode(type, from: data) } catch {
      throw ServiceError.failed("unexpected response from the service")
    }
  }
}

extension Library {
  // Takes the service's postings the way a built-in scan takes its own: postings of boards that
  // were read lose `checked` unless they are listed again, then each listed one is merged.
  // Applications imported by hand have no source and are never touched.
  mutating func apply(service live: [Job], readOK: Set<String>) -> [Job] {
    for i in jobs.indices where !jobs[i].source.isEmpty && readOK.contains(jobs[i].source) {
      jobs[i].checked = nil
    }
    return live.filter { take($0) }
  }
}
