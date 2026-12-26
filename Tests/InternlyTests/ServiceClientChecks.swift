import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func serviceClient() async throws { try await verifyServiceClient() }
#else
  @main enum ServiceClientRunner {
    static func main() async throws {
      try await verifyServiceClient()
      print("Service client checks passed")
    }
  }
#endif

// Answers requests from a script instead of the network.
final class Stub: URLProtocol {
  struct Seen { var method: String, path: String, body: String, authorization: String }
  nonisolated(unsafe) static var script: [String: [(Int, String)]] = [:]
  nonisolated(unsafe) static var failure: URLError.Code?
  nonisolated(unsafe) static var seen = [Seen]()

  static func reset(_ script: [String: [(Int, String)]] = [:], failure: URLError.Code? = nil) {
    self.script = script
    self.failure = failure
    seen = []
  }
  override class func canInit(with request: URLRequest) -> Bool { true }
  override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
  override func stopLoading() {}
  override func startLoading() {
    let path = request.url!.path + (request.url!.query.map { "?" + $0 } ?? "")
    var body = ""
    if let stream = request.httpBodyStream {
      stream.open()
      var data = Data()
      var buffer = [UInt8](repeating: 0, count: 4096)
      while stream.hasBytesAvailable {
        let n = stream.read(&buffer, maxLength: buffer.count)
        if n <= 0 { break }
        data.append(buffer, count: n)
      }
      body = String(decoding: data, as: UTF8.self)
    }
    let method = request.httpMethod ?? "GET"
    Stub.seen.append(
      Seen(
        method: method, path: path, body: body,
        authorization: request.value(forHTTPHeaderField: "authorization") ?? "<none>"))
    if let code = Stub.failure {
      client?.urlProtocol(self, didFailWithError: URLError(code))
      return
    }
    let key = method + " " + path
    guard var replies = Stub.script[key], !replies.isEmpty else {
      respond(404, "no stub for \(key)")
      return
    }
    // The last reply repeats, so a poll can see "running" several times.
    let (status, text) = replies.count > 1 ? replies.removeFirst() : replies[0]
    Stub.script[key] = replies
    respond(status, text)
  }
  private func respond(_ status: Int, _ text: String) {
    let response = HTTPURLResponse(
      url: request.url!, statusCode: status, httpVersion: nil,
      headerFields: ["content-type": "application/json"])!
    client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
    client?.urlProtocol(self, didLoad: Data(text.utf8))
    client?.urlProtocolDidFinishLoading(self)
  }
}

final class Box: @unchecked Sendable { var items = [String]() }

func run(_ id: String, _ status: String, done: Int = 0, error: String? = nil) -> String {
  """
  {"id":"\(id)","status":"\(status)","done":\(done),"total":3,"checked":120,"jobs":2,
   "failed":["Gone"],"new":1,"removed":0,"firstScan":false,
   "error":\(error.map { "\"\($0)\"" } ?? "null"),
   "startedAt":"2026-12-17T10:00:00Z","finishedAt":null}
  """
}

func verifyServiceClient() async throws {
  let configuration = URLSessionConfiguration.ephemeral
  configuration.protocolClasses = [Stub.self]
  let client = ServiceClient(
    baseURL: URL(string: "http://127.0.0.1:8765")!, session: URLSession(configuration: configuration)
  )
  let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
    .deletingLastPathComponent().deletingLastPathComponent()
  let sample = try String(
    contentsOf: root.appending(path: "services/scraper/contract/jobs.sample.json"), encoding: .utf8)

  func fails(_ expected: ServiceError, _ call: () async throws -> Void) async {
    do {
      try await call()
      preconditionFailure("expected \(expected)")
    } catch let error as ServiceError { precondition(error == expected, "\(error) != \(expected)") }
    catch { preconditionFailure("wrong error \(error)") }
  }

  // Reading
  Stub.reset(["GET /v1/health": [(200, #"{"status":"ok","version":"0.1.0"}"#)]])
  let version = try await client.health()
  precondition(version == "0.1.0")

  Stub.reset(["GET /v1/jobs": [(200, sample)]])
  let jobs = try await client.jobs()
  precondition(jobs.count == 1, "removed postings are not returned")
  precondition(jobs[0].company == "Figma" && jobs[0].session == "Summer 2027")
  precondition(jobs[0].stage == nil && jobs[0].applied == nil, "posting data only")

  Stub.reset([
    "GET /v1/sources": [
      (
        200,
        """
        {"version":1,"sources":[
          {"line":"ashby:a:A","jobs":2,"lastOk":"2026-12-17T10:00:05Z","lastError":null,"lastErrorAt":null},
          {"line":"ashby:b:B","jobs":0,"lastOk":null,"lastError":"could not be read","lastErrorAt":"2026-12-17T10:00:06Z"}]}
        """
      )
    ]
  ])
  let sources = try await client.sources()
  precondition(sources.map(\.line) == ["ashby:a:A", "ashby:b:B"] && sources[0].jobs == 2)
  precondition(sources[0].lastOk != nil && sources[1].lastOk == nil && sources[1].lastError != nil)

  // The token goes in a header and nowhere else.
  let secured = ServiceClient(baseURL: client.baseURL, session: client.session, token: "s3cret-token")
  Stub.reset(["GET /v1/health": [(200, #"{"status":"ok","version":"0.1.0"}"#)]])
  _ = try await secured.health()
  precondition(Stub.seen[0].authorization == "Bearer s3cret-token", Stub.seen[0].authorization)
  precondition(!Stub.seen[0].path.contains("s3cret") && !Stub.seen[0].body.contains("s3cret"))
  Stub.reset(["GET /v1/health": [(200, #"{"status":"ok","version":"0.1.0"}"#)]])
  _ = try await client.health()
  precondition(Stub.seen[0].authorization == "<none>", "no token, no header")
  Stub.reset(["GET /v1/health": [(401, #"{"detail":"unauthorized"}"#)]])
  await fails(.failed("status 401")) { _ = try await client.health() }

  // The board list says whether it is still the built-in one.
  Stub.reset(["GET /v1/sources": [(200, #"{"version":1,"isDefault":true,"sources":[{"line":"ashby:a:A","jobs":0,"lastOk":null,"lastError":null}]}"#)]])
  let list = try await client.boardList()
  precondition(list.isDefault && list.sources.map(\.line) == ["ashby:a:A"])
  Stub.reset(["GET /v1/sources": [(200, #"{"version":1,"sources":[]}"#)]])
  let older = try await client.boardList()
  precondition(!older.isDefault, "a service that does not say is treated as customized")

  // Writing the board list
  Stub.reset(["PUT /v1/sources": [(200, #"{"version":1,"sources":[]}"#)]])
  _ = try await client.setSources(["ashby:a:A", "lever:z:Z"])
  let put = Stub.seen[0]
  precondition(put.method == "PUT" && put.path == "/v1/sources")
  precondition(put.body == #"{"boards":["ashby:a:A","lever:z:Z"]}"#, put.body)

  Stub.reset(["PUT /v1/sources": [(422, #"{"detail":{"invalid":["workday:x:X"]}}"#)]])
  await fails(.invalid(["workday:x:X"])) { _ = try await client.setSources(["workday:x:X"]) }

  // Failures
  for code in [URLError.Code.cannotConnectToHost, .timedOut, .notConnectedToInternet] {
    Stub.reset(failure: code)
    await fails(.unreachable) { _ = try await client.health() }
  }
  Stub.reset(["GET /v1/jobs": [(500, "boom")]])
  await fails(.failed("status 500")) { _ = try await client.jobs() }
  Stub.reset(["GET /v1/jobs": [(200, "not json")]])
  do {
    _ = try await client.jobs()
    preconditionFailure("bad json must throw")
  } catch let error as ServiceError {
    if case .failed = error {} else { preconditionFailure("\(error)") }
  }

  // A whole scan: start, poll until done, read the jobs and which boards were read
  Stub.reset([
    "POST /v1/runs": [(202, run("r1", "running"))],
    "GET /v1/runs/r1": [(200, run("r1", "running", done: 1)), (200, run("r1", "done", done: 3))],
    "GET /v1/jobs": [(200, sample)],
    "GET /v1/sources": [
      (
        200,
        """
        {"version":1,"sources":[
          {"line":"ashby:a:A","jobs":1,"lastOk":"2026-12-17T10:00:05Z","lastError":null,"lastErrorAt":null},
          {"line":"ashby:old:Old","jobs":4,"lastOk":"2026-12-17T09:00:00Z","lastError":null,"lastErrorAt":null},
          {"line":"ashby:b:B","jobs":0,"lastOk":null,"lastError":"x","lastErrorAt":null}]}
        """
      )
    ],
  ])
  let progress = Box()
  guard case .done(let scan) = try await client.scan(pollEvery: .milliseconds(1), progress: { done, total in
    progress.items.append("\(done)/\(total)")
  }) else { preconditionFailure("the scan should be done") }
  precondition(progress.items == ["0/3", "1/3"], "\(progress.items)")
  precondition(scan.run.status == "done" && scan.run.checked == 120 && scan.run.failed == ["Gone"])
  precondition(scan.jobs.count == 1)
  // Only boards read during this run count. "Old" was read an hour before it started.
  precondition(scan.readOK == ["ashby:a:A"], "\(scan.readOK)")
  precondition(Stub.seen.filter { $0.method == "POST" }.count == 1)

  Stub.reset([
    "POST /v1/runs": [(202, run("r2", "running"))],
    "GET /v1/runs/r2": [(200, run("r2", "failed", error: "disk full"))],
  ])
  await fails(.failed("disk full")) { _ = try await client.scan(pollEvery: .milliseconds(1)) { _, _ in } }

  Stub.reset([
    "POST /v1/runs": [(202, run("r3", "running"))],
    "GET /v1/runs/r3": [(200, run("r3", "running"))],
  ])
  // A scan that stops moving is given up on quietly: no error, and the service carries on
  let stalled = try await client.scan(pollEvery: .milliseconds(1), stall: .milliseconds(30)) { _, _ in }
  guard case .stalled = stalled else { preconditionFailure("a stuck scan should stall") }

  // No network: the service made no run
  Stub.reset([
    "POST /v1/runs": [(202, run("r4", "offline"))],
  ])
  let offline = try await client.scan(pollEvery: .milliseconds(1)) { _, _ in }
  guard case .offline = offline else { preconditionFailure("offline should be reported") }

  // The status route
  Stub.reset([
    "GET /v1/status": [
      (
        200,
        """
        {"running":true,"done":2,"total":9,"offline":false,"lastSuccessAt":"2026-12-17T10:00:00Z","simplifyLastOk":"2026-12-17T09:00:00Z",
         "lastRun":\(run("r5", "done"))}
        """
      )
    ]
  ])
  let status = try await client.status()
  precondition(status.running && status.done == 2 && status.total == 9 && status.offline == false)
  precondition(status.lastRun?.id == "r5" && status.lastSuccessAt != nil && status.simplifyLastOk != nil)
  Stub.reset(["GET /v1/status": [(200, #"{"running":false,"done":0,"total":0}"#)]])
  let idle = try await client.status()
  precondition(!idle.running && idle.offline == nil && idle.lastRun == nil && idle.simplifyLastOk == nil)
  Stub.reset(failure: .cannotConnectToHost)
  await fails(.unreachable) { _ = try await client.scan(pollEvery: .milliseconds(1)) { _, _ in } }

  verifyApply()
}

// Putting the service's postings into the library, as the built-in scan does.
func verifyApply() {
  let old = Date(timeIntervalSince1970: 1_700_000_000)
  let first = Date(timeIntervalSince1970: 1_600_000_000)
  let now = Date()  // the 7-day rule runs on the real clock, so a fixed date goes stale
  func posting(_ req: String, board: String = "ashby:a:A") -> Job {
    var job = Job(
      company: "Acme", title: "Intern \(req)", link: "https://x.test/\(req)", req: req,
      source: board, session: "Summer 2027")
    job.seen = now
    job.checked = now
    return job
  }
  var library = Library()

  // A posting the app already tracks keeps the app's own data.
  var tracked = posting("1")
  tracked.seen = first
  tracked.opened = first
  tracked.checked = old
  tracked.stage = .applied
  tracked.hidden = true
  library.jobs = [tracked]
  var changed = posting("1")
  changed.opened = now
  let trackedID = tracked.id

  // Others on the same board: one that left, and boards that were not read.
  var gone = posting("2")
  gone.checked = old
  var unread = posting("3", board: "ashby:b:B")
  unread.checked = old
  var imported = Job(company: "Acme", title: "Imported", source: "")
  imported.checked = old
  library.jobs += [gone, unread, imported]

  let fresh = library.apply(service: [changed, posting("4")], readOK: ["ashby:a:A"])

  precondition(fresh.map(\.req) == ["4"], "only the new posting is fresh")
  precondition(library.jobs.count == 5, "merged, not duplicated")
  let kept = library.jobs.first { $0.id == trackedID }!
  precondition(kept.stage == .applied && kept.hidden, "the app's data stays")
  precondition(kept.seen == first && kept.opened == first, "first sighting and opened date stay")
  precondition(kept.checked == now, "confirmed live by this scan")
  precondition(library.jobs.first { $0.req == "2" }!.checked == nil, "left a board that was read")
  precondition(library.jobs.first { $0.req == "3" }!.checked == old, "board was not read")
  precondition(library.jobs.first { $0.title == "Imported" }!.checked == old, "imports untouched")
  precondition(library.jobs.first { $0.req == "4" }!.seen == now, "new posting keeps the service's seen")

  // Reading the same boards again changes nothing.
  precondition(library.apply(service: [changed, posting("4")], readOK: ["ashby:a:A"]).isEmpty)
  precondition(library.jobs.count == 5)
}
