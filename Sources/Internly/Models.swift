import Foundation

extension String {
  var clean: String { trimmingCharacters(in: .whitespacesAndNewlines) }
  var key: String {
    lowercased().components(separatedBy: CharacterSet.alphanumerics.inverted).joined()
  }
  func matches(_ pattern: String) -> [String] {
    guard let re = try? NSRegularExpression(pattern: pattern, options: .caseInsensitive) else {
      return []
    }
    return re.matches(in: self, range: NSRange(startIndex..., in: self)).compactMap {
      Range($0.range, in: self).map { String(self[$0]) }
    }
  }
  func has(_ pattern: String) -> Bool {
    range(of: "(?i)" + pattern, options: .regularExpression) != nil
  }
  var web: URL? {
    guard let u = URL(string: clean), u.scheme == "https", u.host != nil else { return nil }
    return u
  }
  var canonical: String {
    guard let u = web, var c = URLComponents(url: u, resolvingAgainstBaseURL: false) else {
      return ""
    }
    c.fragment = nil
    let kept =
      c.queryItems?.filter {
        !$0.name.has(#"^(utm_.*|source|ref|gh_src|trackingId|src|lever-source)$"#)
      }.sorted { $0.name < $1.name } ?? []
    c.queryItems = kept.isEmpty ? nil : kept
    c.path = c.path.replacingOccurrences(
      of: #"(/application|/apply)?/?$"#, with: "", options: .regularExpression)
    return c.string ?? ""
  }
}
extension Date {
  var short: String { formatted(.dateTime.month(.abbreviated).day().year()) }
}
enum Stage: String, CaseIterable, Codable {
  case pending = "Not applied"
  case applied = "Applied"
  case oa = "OA received"
  case interview = "Interview"
  case final = "Final round"
  case offer = "Offer"
  case rejected = "Rejected"
  static func parse(_ s: String) -> Self? {
    if s.has(
      "reject|not moving forward|other candidates|unfortunately.{0,50}(proceed|move forward|decided)|not selected"
    ) {
      return .rejected
    }
    if s.has("offer letter|pleased to offer|^offer$") { return .offer }
    if s.has("final round|final interview") { return .final }
    if s.has(
      "online assessment|coding (test|challenge|assessment)|hackerrank|codesignal|^oa( received)?$")
    {
      return .oa
    }
    if s.has("interview invitation|schedule.{0,30}interview|^interview") { return .interview }
    if s.has(
      "thank you for (applying|your application)|application (received|confirmation)|^applied$|received your application"
    ) {
      return .applied
    }
    if s.key == "notapplied" { return .pending }
    return nil
  }
  var isReply: Bool {
    switch self {
    case .oa, .interview, .final, .offer, .rejected: true
    case .pending, .applied: false
    }
  }
  static let priorStages: [Stage] = [.applied, .oa, .interview, .final, .offer]
  var countsAsInterview: Bool { self == .interview || self == .final || self == .offer }
  var order: Int { Self.allCases.firstIndex(of: self)! }
}
struct Job: Codable, Identifiable, Hashable {
  var id = UUID()
  var company: String
  var title: String
  var link = "", posting = "", req = "", source = "", location = "", mode = "", session = "",
    pay = "", details = ""
  var seen = Date(), opened: Date?, checked: Date?
  var employerID: String?
  var hidden = false
  var stage: Stage?
  var applied: Date?, response: Date?, changed = Date()
  // Import time is not a recruiting event.
  var statusChangedAt: Date?
  var activityDate: Date? { statusChangedAt ?? applied }
  var hasReply: Bool { stage?.isReply == true }
  var firstReply: Date? {
    guard hasReply, let response, response <= Date() else { return nil }
    if let applied,
      Calendar.current.startOfDay(for: response) < Calendar.current.startOfDay(for: applied)
    {
      return nil
    }
    return response
  }
  var responseDays: Int? {
    guard let applied, let firstReply else { return nil }
    let cal = Calendar.current
    return cal.dateComponents(
      [.day], from: cal.startOfDay(for: applied), to: cal.startOfDay(for: firstReply)
    ).day
  }
  var interviewed = false
  var priorStage: Stage?
  var rejectedAfter: Stage? {
    guard stage == .rejected else { return nil }
    // Older records stored only the interview flag. Absence of that flag
    // doesn't tell us whether there was an assessment.
    return priorStage ?? (interviewed ? .interview : nil)
  }
  var reachedInterview: Bool {
    stage?.countsAsInterview == true || rejectedAfter?.countsAsInterview == true
  }
  var statusLabel: String {
    if let rejectedAfter { return rejectedAfter.rawValue + " → Rejected" }
    return stage?.rawValue ?? ""
  }
  mutating func setRejectedAfter(_ previous: Stage?) {
    guard stage == .rejected else { return }
    priorStage = previous.flatMap { Stage.priorStages.contains($0) ? $0 : nil }
    interviewed = priorStage?.countsAsInterview == true
  }
  var archivedOpening: Bool?
  var dateCaption: String {
    if opened == nil { return "First seen" }
    return archivedOpening == true ? "Open by" : "Opened"
  }
  var dateLabel: String { dateCaption + " " + (opened ?? seen).short }
  var available: Bool {
    stage == nil && !hidden && checked.map { Date().timeIntervalSince($0) < 86400 } == true
  }
  func same(_ b: Self) -> Bool {
    if !link.canonical.isEmpty && link.canonical == b.link.canonical {
      // A shared campus portal can represent distinct applications.
      if link.postingID != nil || !req.isEmpty || !b.req.isEmpty { return true }
      return company.key == b.company.key && title.key == b.title.key
        && (session.isEmpty || b.session.isEmpty || session == b.session)
    }
    guard company.key == b.company.key else { return false }
    if let employerID, employerID == b.employerID && session == b.session { return true }
    if !req.isEmpty && !b.req.isEmpty { return req == b.req }
    return title.key == b.title.key && !session.isEmpty && session == b.session
      && location.key == b.location.key && (link.isEmpty || b.link.isEmpty)
  }
  mutating func move(_ target: Stage, at date: Date = Date()) {
    guard target != stage else { return }
    priorStage =
      target == .rejected ? stage.flatMap { Stage.priorStages.contains($0) ? $0 : nil } : nil
    interviewed = target.countsAsInterview || priorStage?.countsAsInterview == true
    if target == .pending {
      applied = nil
      response = nil
    } else if target == .applied {
      applied = applied ?? date
      response = nil
    }
    stage = target
    changed = date
    statusChangedAt = date
  }
}
extension Job {
  // A board edit records the status, not the time a recruiter replied.
  // Historical email can establish an earlier reply without reopening a closed application.
  mutating func recordMail(_ event: MailEvent) {
    let cal = Calendar.current
    if let applied, cal.startOfDay(for: event.date) < cal.startOfDay(for: applied) { return }
    if stage != .rejected && stage != .offer && event.stage.order > (stage?.order ?? 0) {
      move(event.stage, at: event.date)
    }
    if event.stage.isReply && hasReply && event.date <= Date() {
      response = min(firstReply ?? event.date, event.date)
    }
  }
}
struct MailEvent: Codable, Identifiable {
  var id: String, subject: String, date: Date, stage: Stage
}
struct Library: Codable {
  var jobs = [Job]()
  var review = [MailEvent]()
  var processed = Set<String>()
  var synced: Date?
  var lastScan: Date?
  var boards = Scanner.defaults
  var lastReport = ""
  mutating func upgradeBoards() {
    if boards == Scanner.originalBoards {
      boards = Scanner.defaults
      lastScan = nil
    }
  }
  var customColumns = [String]()
  var values = [String: [String: String]]()
  mutating func merge(_ j: Job) -> Bool {
    if let i = jobs.firstIndex(where: { $0.same(j) }) {
      let old = jobs[i]
      if j.stage != nil {
        if old.stage == nil || old.stage == .pending {
          jobs[i].stage = j.stage
          jobs[i].applied = j.applied
          jobs[i].interviewed = j.interviewed
          jobs[i].priorStage = j.priorStage
        }
        if j.stage != .pending && jobs[i].applied == nil { jobs[i].applied = j.applied }
        jobs[i].opened = old.opened ?? j.opened
      } else {
        var item = j
        item.id = old.id
        item.seen = old.seen
        item.opened = old.opened ?? j.opened
        item.archivedOpening = old.archivedOpening
        item.hidden = old.hidden
        item.stage = old.stage
        item.changed = old.changed
        item.statusChangedAt = old.statusChangedAt
        item.applied = old.applied
        item.interviewed = old.interviewed
        item.priorStage = old.priorStage
        item.response = old.response
        jobs[i] = item
      }
      return false
    }
    jobs.append(j)
    return true
  }
}

// Keep applications and source listings intact. Recompute visibility on edits,
// imports, mail sync, refresh, and undo instead of permanently dismissing a job.
extension Library {
  var openings: [Job] {
    let candidates = jobs.filter(\.available)
    let applications = jobs.filter { $0.stage != nil && $0.stage != .pending }
    let submitted = Set(applications.flatMap(\.listingKeys))
    var excluded = Set<UUID>()
    let byCompany = Dictionary(grouping: candidates, by: { $0.company.key })
    for application in applications {
      guard let group = byCompany[application.company.key],
        application.links.allSatisfy({ $0.postingID == nil }),
        application.req.isEmpty
      else { continue }
      let role = application.roleKey
      let matches = group.filter { listing in
        guard !role.isEmpty, listing.roleKey == role else { return false }
        if !application.session.isEmpty && application.session.key != listing.session.key {
          return false
        }
        if !application.location.isEmpty && !listing.location.isEmpty
          && application.location.key != listing.location.key
        {
          return false
        }
        if let date = application.opened, let opened = listing.opened {
          return Calendar.current.isDate(date, inSameDayAs: opened)
        }
        return !application.session.isEmpty
      }
      if matches.count == 1 { excluded.insert(matches[0].id) }
    }
    return candidates.filter {
      !excluded.contains($0.id) && submitted.isDisjoint(with: $0.listingKeys)
    }
  }
}

extension Job {
  fileprivate var links: [String] { [link, posting].filter { !$0.isEmpty } }
  fileprivate var listingKeys: [String] {
    links.compactMap { url in
      if let id = url.postingID { return id }
      let normalized = url.canonical
      return normalized.isEmpty ? nil : normalized
    }
  }

  fileprivate var roleKey: String {
    title.lowercased()
      .replacingOccurrences(
        of: #"\b(winter|spring|summer|fall|autumn)\s+20\d\d\b"#,
        with: "", options: .regularExpression
      )
      .replacingOccurrences(of: "engineering", with: "engineer")
      .replacingOccurrences(of: "internship", with: "intern").key
  }
}

extension String {
  // Job IDs survive confirmation pages, tracking parameters, and company renames.
  fileprivate var postingID: String? {
    guard let url = web, let host = url.host?.lowercased() else { return nil }
    let parts = url.pathComponents
    switch host {
    case "job-boards.greenhouse.io", "boards.greenhouse.io", "job-boards.eu.greenhouse.io":
      if let i = parts.firstIndex(of: "jobs"), i + 1 < parts.count,
        let id = Int(parts[i + 1])
      {
        return "greenhouse:\(id)"
      }
    case "jobs.ashbyhq.com", "jobs.lever.co", "jobs.eu.lever.co":
      if let id = parts.compactMap({ UUID(uuidString: $0) }).first {
        return host + ":" + id.uuidString
      }
    default: break
    }
    if let query = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems,
      let raw = query.first(where: { $0.name == "gh_jid" })?.value, let id = Int(raw)
    {
      return "greenhouse:\(id)"
    }
    return nil
  }
}

struct ApplicationActivity {
  let days: [Date?]
  let submissions: [Date: [Job]]
  let missingDates: Int
  let total: Int
  let peak: Int

  init(_ jobs: [Job], now: Date = Date(), calendar: Calendar = .current) {
    let today = calendar.startOfDay(for: now)
    let first = calendar.date(byAdding: .day, value: -364, to: today)!
    let offset = (calendar.component(.weekday, from: first) + 5) % 7
    days = (0..<371).map { index -> Date? in
      let delta = index - offset
      guard (0..<365).contains(delta) else { return nil }
      return calendar.date(byAdding: .day, value: delta, to: first)
    }
    var groups: [Date: [Job]] = [:]
    var unknown = 0
    for job in jobs where job.stage != nil && job.stage != .pending {
      guard let applied = job.applied else {
        unknown += 1
        continue
      }
      let day = calendar.startOfDay(for: applied)
      if day >= first && day <= today { groups[day, default: []].append(job) }
    }
    submissions = groups
    missingDates = unknown
    total = groups.values.reduce(0) { $0 + $1.count }
    peak = groups.values.map(\.count).max() ?? 0
  }
}
