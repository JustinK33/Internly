import Foundation

// Where Internly keeps its files. INTERNLY_DATA names another folder, so the app can run against
// test data without touching your own.
enum DataFolder {
  static var root: URL {
    if let value = getenv("INTERNLY_DATA"), !String(cString: value).isEmpty {
      return URL(fileURLWithPath: String(cString: value), isDirectory: true)
    }
    return URL.applicationSupportDirectory.appending(path: "Internly")
  }
}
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
    if s.has("interview invitation|schedule.{0,30}interview|^interview|^round \\d") {
      return .interview
    }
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
// One step of an application's path. Applied is dated by Job.applied, not here.
struct Step: Codable, Hashable {
  var stage: Stage
  var date: Date?
}
struct Job: Codable, Identifiable, Hashable {
  var id = UUID()
  var company: String
  var title: String
  var link = "", posting = "", req = "", source = "", location = "", mode = "", session = "",
    pay = "", details = ""
  var pasted: Bool?  // `details` is what you pasted, which no scan replaces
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
  // Records saved before paths existed only have these two. They are read to build
  // `steps` and are not written any more.
  var interviewed = false
  var priorStage: Stage?
  var path: [Step]?
  // The path the application took. An old record gets only the steps it really knew about:
  // a rejection with an unknown prior stage is just [Rejected].
  var steps: [Step] {
    if let path { return path }
    guard let stage else { return [] }
    switch stage {
    case .pending: return []
    case .applied: return [Step(stage: .applied)]
    case .oa, .interview, .final, .offer: return [Step(stage: .applied), Step(stage: stage)]
    case .rejected:
      // Older records stored only the interview flag. Absence of that flag
      // doesn't tell us whether there was an assessment.
      switch priorStage ?? (interviewed ? .interview : nil) {
      case nil: return [Step(stage: .rejected)]
      case .applied?: return [Step(stage: .applied), Step(stage: .rejected)]
      case let prior?: return [Step(stage: .applied), Step(stage: prior), Step(stage: .rejected)]
      }
    }
  }
  var rejectedAfter: Stage? {
    guard stage == .rejected else { return nil }
    let all = steps
    return all.count >= 2 ? all[all.count - 2].stage : nil
  }
  var reachedInterview: Bool { steps.contains { $0.stage.countsAsInterview } }
  // The first interview is plain "Interview", then "Interview 2" and so on.
  func label(at index: Int) -> String {
    let all = steps
    guard all[index].stage == .interview else { return all[index].stage.rawValue }
    let round = all[...index].filter { $0.stage == .interview }.count
    return round > 1 ? "Interview \(round)" : "Interview"
  }
  var statusLabel: String {
    guard let stage else { return "" }
    guard let last = steps.indices.last else { return stage.rawValue }
    if stage == .rejected && last > 0 { return label(at: last - 1) + " → Rejected" }
    return label(at: last)
  }
  // Shown as a tag on board cards from the second round on.
  var round: Int? {
    guard stage == .interview, let last = steps.indices.last else { return nil }
    return steps[...last].filter { $0.stage == .interview }.count
  }
  mutating func setPath(_ steps: [Step]) {
    path = steps
    stage = steps.last?.stage ?? .pending
  }
  // Go to a stage: cut the path back if it was already there, otherwise add it.
  private static func advance(_ steps: inout [Step], to target: Stage, at date: Date?) {
    if let i = steps.lastIndex(where: { $0.stage == target }) {
      steps.removeSubrange((i + 1)...)
      return
    }
    if steps.isEmpty && target != .applied && target != .rejected {
      steps.append(Step(stage: .applied))
    }
    steps.append(Step(stage: target, date: target == .applied ? nil : date))
  }
  mutating func setRejectedAfter(_ previous: Stage?) {
    guard stage == .rejected else { return }
    var all = steps
    let rejection = all.last?.stage == .rejected ? all.removeLast() : Step(stage: .rejected)
    if let previous, Stage.priorStages.contains(previous) {
      // Replace the step before the rejection.
      if all.last.map({ $0.stage != .applied }) == true { all.removeLast() }
      if all.isEmpty { all = [Step(stage: .applied)] }
      if previous != .applied { all.append(Step(stage: previous)) }
    } else {
      all = []
    }
    setPath(all + [rejection])
  }
  // Steps after Applied, for the editor.
  var followUps: [Step] {
    let all = steps
    return all.first?.stage == .applied ? Array(all.dropFirst()) : all
  }
  // Offer and Rejected end a path, so only the last one is kept and it goes last.
  mutating func setFollowUps(_ rows: [Step]) {
    guard let stage, stage != .pending else { return }
    let isEnd = { (step: Step) in step.stage == .offer || step.stage == .rejected }
    let middle = rows.filter { !isEnd($0) && $0.stage != .applied && $0.stage != .pending }
    setPath([Step(stage: .applied)] + middle + (rows.last(where: isEnd).map { [$0] } ?? []))
  }
  var canAddRound: Bool { [.applied, .oa, .interview, .final].contains(stage) }
  mutating func addRound(at date: Date = Date()) {
    guard let stage, stage != .pending else { return }
    var rows = followUps
    let end = rows.last.map { $0.stage == .offer || $0.stage == .rejected } == true
    let finish = end ? [rows.removeLast()] : []
    setFollowUps(rows + [Step(stage: .interview, date: date)] + finish)
    if !end {
      changed = date
      statusChangedAt = date
    }
  }
  var archivedOpening: Bool?
  var dateCaption: String {
    if opened == nil { return "First seen" }
    return archivedOpening == true ? "Open by" : "Opened"
  }
  var dateLabel: String { dateCaption + " " + (opened ?? seen).short }
  // Only the last week is kept. An opening counts from the day it was posted, or first seen.
  static let freshFor: TimeInterval = 7 * 86400
  // Postings from the Simplify list link to any employer site, so the page check that works for
  // Greenhouse, Lever and Ashby cannot pass for them. The list's own `active` flag is their check.
  // Many postings do not say how the work is done. Then it could be any of the three.
  var modeKnown: Bool { ["Remote", "Hybrid", "Onsite"].contains(mode) }
  var modeLabel: String { modeKnown ? mode : "Onsite, Hybrid, Remote" }
  func offers(_ work: String) -> Bool { work.isEmpty || !modeKnown || mode == work }
  // Paycor asks automated tools to stay away, so its page is read only when you ask.
  var readOnRequest: Bool {
    var host = link.web?.host()?.lowercased() ?? ""
    if host.hasSuffix(".") { host.removeLast() }
    return host == "recruitingbypaycor.com" || host.hasSuffix(".recruitingbypaycor.com")
  }
  var isFromList: Bool { source.hasPrefix("simplify:") }
  var needsCheck: Bool { !source.isEmpty && !isFromList }
  var postedAt: Date { opened ?? seen }
  func isFresh(_ now: Date = Date()) -> Bool { now.timeIntervalSince(postedAt) <= Self.freshFor }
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
    var all = steps
    if all.last?.stage == .rejected { all.removeLast() }
    if target == .pending {
      all = []
      applied = nil
      response = nil
    } else {
      if target == .applied {
        applied = applied ?? date
        response = nil
      }
      Self.advance(&all, to: target, at: date)
    }
    path = all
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
// One record per company name, so the app knows which logos it still has to find.
struct Company: Codable, Equatable {
  enum Status: String, Codable { case pending, found, notFound }
  var name: String
  var logo = Status.pending
  var tried: Date?
}

struct Library: Codable {
  var companies = [String: Company]()  // keyed by the company name's key
  var lastCleanup: Date?
  var jobs = [Job]()
  var review = [MailEvent]()
  var processed = Set<String>()
  var synced: Date?
  var lastScan: Date?
  var boards = Scanner.defaults
  var lastReport = ""
  mutating func upgradeBoards() {
    // A list nobody changed moves to the current default. One the user edited is left alone.
    if BoardSync.lines(boards) == BoardSync.lines(Scanner.originalBoards)
      || BoardSync.lines(boards) == BoardSync.lines(Scanner.formerDefaults)
    {
      boards = Scanner.defaults
      lastScan = nil
    }
  }
  var customColumns = [String]()
  var values = [String: [String: String]]()

  // Make sure every company on the board has a record. One whose logo is already saved is found.
  mutating func syncCompanies(
    hasFile: (String) -> Bool = { FileManager.default.fileExists(atPath: Logos.file($0).path) }
  ) {
    for job in jobs {
      let name = job.company.clean
      if !name.key.isEmpty, companies[name.key] == nil { companies[name.key] = Company(name: name) }
    }
    for (key, company) in companies where company.logo != .found && hasFile(company.name) {
      companies[key]?.logo = .found
    }
  }
  // An opening nobody acted on, from before the last week, is deleted. Anything with a status, a
  // path or an application date is the user's and is never touched.
  mutating func removeStale(now: Date = Date()) -> Int {
    let before = jobs.count
    jobs.removeAll { $0.stage == nil && $0.applied == nil && $0.path == nil && !$0.isFresh(now) }
    lastCleanup = now
    return before - jobs.count
  }
  func cleanupDue(now: Date = Date()) -> Bool {
    lastCleanup.map { now.timeIntervalSince($0) >= 86400 } ?? true
  }
  // Deletes one entry by hand, with the text typed into its custom columns.
  mutating func remove(_ id: UUID) -> Job? {
    guard let i = jobs.firstIndex(where: { $0.id == id }) else { return nil }
    values[id.uuidString] = nil
    return jobs.remove(at: i)
  }
  // Your own copy of a description, for a site that cannot be read. An empty one removes it.
  mutating func paste(_ text: String, for id: UUID) {
    guard let i = jobs.firstIndex(where: { $0.id == id }) else { return }
    jobs[i].details = text.clean
    jobs[i].pasted = jobs[i].details.isEmpty ? nil : true
  }
  // Adds a posting from a scan. An old one that is not already here is left out, so deleted
  // openings do not come back.
  mutating func take(_ job: Job, now: Date = Date()) -> Bool {
    guard job.isFresh(now) || jobs.contains(where: { $0.same(job) }) else { return false }
    return merge(job)
  }
  // Never tried: failed ones wait for the Retry button.
  var pendingLogos: [String] {
    companies.values.filter { $0.logo == .pending }.map(\.name).sorted()
  }
  mutating func merge(_ j: Job) -> Bool {
    if let i = jobs.firstIndex(where: { $0.same(j) }) {
      let old = jobs[i]
      if j.stage != nil {
        if old.stage == nil || old.stage == .pending {
          jobs[i].stage = j.stage
          jobs[i].applied = j.applied
          jobs[i].interviewed = j.interviewed
          jobs[i].priorStage = j.priorStage
          jobs[i].path = j.path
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
        item.path = old.path
        item.response = old.response
        if j.details.isEmpty || old.pasted == true {
          item.details = old.details
          item.pasted = old.pasted
        }
        jobs[i] = item
      }
      return false
    }
    jobs.append(j)
    return true
  }
}

// Old files lack newer fields, and one missing field must never stop the whole file loading.
extension Library {
  init(from decoder: Decoder) throws {
    self.init()
    let c = try decoder.container(keyedBy: CodingKeys.self)
    companies = try c.decodeIfPresent([String: Company].self, forKey: .companies) ?? companies
    lastCleanup = try c.decodeIfPresent(Date.self, forKey: .lastCleanup)
    jobs = try c.decodeIfPresent([Job].self, forKey: .jobs) ?? jobs
    review = try c.decodeIfPresent([MailEvent].self, forKey: .review) ?? review
    processed = try c.decodeIfPresent(Set<String>.self, forKey: .processed) ?? processed
    synced = try c.decodeIfPresent(Date.self, forKey: .synced)
    lastScan = try c.decodeIfPresent(Date.self, forKey: .lastScan)
    boards = try c.decodeIfPresent(String.self, forKey: .boards) ?? boards
    lastReport = try c.decodeIfPresent(String.self, forKey: .lastReport) ?? lastReport
    customColumns = try c.decodeIfPresent([String].self, forKey: .customColumns) ?? customColumns
    values = try c.decodeIfPresent([String: [String: String]].self, forKey: .values) ?? values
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
