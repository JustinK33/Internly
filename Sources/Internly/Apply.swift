import Foundation

// The apply service's wire format, see services/apply/contract.
struct ApplyField: Decodable, Equatable {
  var label: String, value: String, state: String
  var required: Bool
  var source: String

  var needsYou: Bool { required && state != "filled" }
}
struct Learned: Codable, Equatable {
  var question: String, answer: String
}
struct ApplyRun: Decodable, Equatable {
  var id: String, status: String
  var site = "", message = ""
  var fields = [ApplyField]()
  var blockers = [String]()
  var submitInSeconds: Int?
  var auto = false
  var learned = [Learned]()
  var canFill = false  // you sign in and open the form, then ask for each page to be filled
  var asksForCode: Bool { message.contains("emailed you a code") }

  static let finished = ["submitted", "failed", "cancelled"]
  var isFinished: Bool { Self.finished.contains(status) }
  var isWorking: Bool { status == "queued" || status == "filling" }
}
struct ApplyRequest: Encodable {
  struct Posting: Encodable {
    var url: String, source: String, company: String, title: String, pay: String
  }
  struct About: Encodable {
    var fields: [String: String]
    var experience: [Experience]
    var education: [Education]
  }
  struct Upload: Encodable {
    var filename: String
    var data: String  // base64
  }
  var job: Posting
  var profile: About
  var answers: [Learned]
  var resume: Upload?
  var coverLetter: Upload?
  var settings: AutofillSettings
  var score: Int?

  init(job: Job, profile: Profile, root: URL, resume: Document?, score: Int?) throws {
    func upload(_ document: Document?) throws -> Upload? {
      guard let document else { return nil }
      let data = try Data(contentsOf: root.appending(path: document.path))
      return Upload(filename: document.name, data: data.base64EncodedString())
    }
    self.job = Posting(
      url: job.link, source: job.source, company: job.company, title: job.title, pay: job.pay)
    self.profile = About(
      fields: profile.fields, experience: profile.experience, education: profile.education)
    answers = profile.answers.map { Learned(question: $0.question, answer: $0.answer) }
    self.resume = try upload(resume)
    coverLetter = try upload(profile.defaultDocument(.coverLetter))
    settings = profile.autofill
    self.score = score
  }
}

enum AutofillSupport {
  // Why Fill this page did not start.
  static func fillFailure(_ error: Error) -> String {
    switch error as? ServiceError {
    case .failed("status 409"), .failed("status 404"):
      "This page can no longer be filled. The tab may have been closed."
    default: "The apply service did not answer."
    }
  }

  // Sites you sign in to, mirrors SIGN_IN in sites.py. None until its blank form has been seen.
  static let signInHosts = [String]()

  // Mirrors services/apply/src/apply/sites.py, so the button only shows where it can work.
  static func supports(link: String, source: String, signIn: [String] = signInHosts) -> Bool {
    guard let url = link.web, let host = url.host else { return false }
    let path = url.path.split(separator: "/")
    let lowered = host.lowercased()
    if signIn.contains(where: {
      lowered.range(of: "^(\($0))$", options: .regularExpression) != nil
    }) {
      return true
    }
    if withoutAccount(url) { return true }
    if host.range(of: #"^(job-)?boards(\.eu)?\.greenhouse\.io$"#, options: .regularExpression)
      != nil
    {
      return (path.count >= 3 && path[1] == "jobs") || url.path.hasPrefix("/embed/job_app")
    }
    if host == "jobs.lever.co" || host == "jobs.ashbyhq.com" { return path.count >= 2 }
    return source.hasPrefix("greenhouse:") && (url.query?.contains("gh_jid=") ?? false)
  }

  // The sites filled for review only, see _without_account in sites.py.
  private static func withoutAccount(_ url: URL) -> Bool {
    let host = url.host?.lowercased() ?? ""
    var path = url.path(percentEncoded: true)
    path = path.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
    let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []

    func matches(_ text: String, _ pattern: String) -> Bool {
      text.range(of: "^(\(pattern))$", options: .regularExpression) != nil
    }
    func on(_ hosts: String, _ paths: String) -> Bool {
      matches(host, hosts) && matches(path, paths)
    }
    func value(_ name: String, _ pattern: String) -> Bool {
      matches(items.first { $0.name == name }?.value ?? "", pattern)
    }

    if on(#"[a-z0-9-]+\.applytojob\.com"#, "apply/[A-Za-z0-9]+(/[^/]+)?") { return true }
    if on(#"jobs\.jobvite\.com"#, "[A-Za-z0-9_-]+/job/[A-Za-z0-9]+(/apply)?") { return true }
    if on(
      #"(www\.)?recruitingbypaycor\.com"#, #"career/(JobIntroduction|SubmitResume)\.action"#)
    {
      return value("clientId", "[A-Za-z0-9]+") && value("id", "[A-Za-z0-9]+")
    }
    if on(#"[a-z0-9-]+\.eightfold\.ai"#, "careers/job/[0-9]+") { return true }
    if on(#"[a-z0-9-]+\.eightfold\.ai"#, "careers/apply") { return value("pid", "[0-9]+") }
    return on(#"apply\.workable\.com"#, "[A-Za-z0-9_-]+/j/[A-Za-z0-9]+(/apply)?")
  }
}

extension ServiceClient {
  func startApplication(_ request: ApplyRequest) async throws -> ApplyRun {
    let body = try JSONEncoder().encode(request)
    return try decode(ApplyRun.self, from: await send("POST", "/v1/applications", body: body))
  }
  func application(_ id: String) async throws -> ApplyRun {
    try decode(ApplyRun.self, from: await send("GET", "/v1/applications/\(id)", timeout: 10))
  }
  func holdApplication(_ id: String) async throws -> ApplyRun {
    try decode(ApplyRun.self, from: await send("POST", "/v1/applications/\(id)/hold"))
  }
  func markApplied(_ id: String) async throws -> ApplyRun {
    try decode(ApplyRun.self, from: await send("POST", "/v1/applications/\(id)/applied"))
  }
  func fillPage(_ id: String) async throws -> ApplyRun {
    try decode(ApplyRun.self, from: await send("POST", "/v1/applications/\(id)/fill"))
  }
  func deleteApplication(_ id: String) async throws {
    _ = try await send("DELETE", "/v1/applications/\(id)")
  }
}

// What was sent, kept on this Mac so you can look back at it.
struct SentRecord: Codable, Equatable {
  struct Sent: Codable, Equatable { var label: String, value: String }
  var date: Date
  var company: String, title: String, link: String
  var automatic: Bool
  var answers: [Sent]

  static func file(in root: URL) -> URL { root.appending(path: "applications-sent.json") }

  static func load(from root: URL) -> [SentRecord] {
    let decoder = JSONDecoder()
    decoder.dateDecodingStrategy = .iso8601
    guard let data = try? Data(contentsOf: file(in: root)) else { return [] }
    return (try? decoder.decode([SentRecord].self, from: data)) ?? []
  }

  // Adds one and drops those older than `keep` days.
  static func add(_ record: SentRecord, keep days: Int, in root: URL, now: Date = Date()) throws {
    let cutoff = now.addingTimeInterval(-Double(days) * 86400)
    let all = (load(from: root) + [record]).filter { $0.date >= cutoff }
    let encoder = JSONEncoder()
    encoder.dateEncodingStrategy = .iso8601
    encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
    try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
    try encoder.encode(all).write(to: file(in: root), options: .atomic)
    try FileManager.default.setAttributes(
      [.posixPermissions: 0o600], ofItemAtPath: file(in: root).path)
  }
}
