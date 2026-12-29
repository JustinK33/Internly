import SwiftUI
import UserNotifications

enum Tab: String, CaseIterable {
  case overview = "Overview"
  case discover = "Discover"
  case applications = "Applications"
  case analytics = "Analytics"
  case profile = "Profile"
}
enum Panel: Identifiable {
  case settings, review
  case edit(Job)
  var id: String {
    switch self {
    case .settings: "settings"
    case .review: "review"
    case .edit(let j): j.id.uuidString
    }
  }
}
@MainActor @Observable final class Store {
  var db = Library()
  var profile = Profile()
  var profilePage = ProfilePage.profile
  var filters = JobPreferences()  // the Discover menus
  private var canWriteProfile = true
  var tab = Tab.overview
  var search = ""
  var message = ""
  var error = ""
  var panel: Panel?
  var selected: UUID?
  var scanning = false
  var syncing = false
  var progress = ""
  var started = false
  var undoJobs = [Job]()
  var importEvent: String?
  let service = ServiceProcess.scraper()
  let ats = ServiceProcess.bundled("ats")  // started the first time a score is wanted
  let applying = Store.applyService()  // started the first time you auto fill
  var appliedRuns = Set<UUID>()  // marked applied while auto fill was still open
  var runs = [UUID: ApplyRun]()  // auto fill, by opening
  var descriptions = [UUID: String]()  // fetched from the posting's page, or pasted
  var missingDescriptions = [UUID: String]()  // why one could not be fetched
  var readingDescriptions = Set<UUID>()
  var serviceNote = ""
  var scanNote = ""  // how the scanning is going, shown on the openings line
  var freshness = Freshness()  // how old the openings are, shown next to the count
  var wokeAt: Date?  // the Mac woke from sleep at this time
  var importedRun: String?  // the last service run whose postings were taken in
  var boardsSynced = false
  let sweeper = LogoSweeper()
  private let file: URL
  private var canWrite = true
  init() {
    // The service leaves by itself when this process ends, this only makes it quicker.
    NotificationCenter.default.addObserver(
      forName: NSApplication.willTerminateNotification, object: nil, queue: .main
    ) { [service, ats, applying] _ in
      MainActor.assumeIsolated {
        service.shutdownNow()
        ats.shutdownNow()
        applying.shutdownNow()
      }
    }
    file = DataFolder.root.appending(path: "state.json")
    NSWorkspace.shared.notificationCenter.addObserver(
      forName: NSWorkspace.didWakeNotification, object: nil, queue: .main
    ) { [weak self] _ in Task { @MainActor in await self?.afterWake() } }
    do { profile = try Profile.load(from: DataFolder.root) } catch {
      self.error = "Unable to load your profile. Saving it is disabled to protect existing data."
      canWriteProfile = false
    }
    if FileManager.default.fileExists(atPath: file.path) {
      do {
        db = try JSONDecoder().decode(Library.self, from: Data(contentsOf: file))
        db.upgradeBoards()
      } catch {
        self.error = "Unable to load \(file.path). Saving disabled to protect existing data."
        canWrite = false
      }
    }
  }
  func saveProfile() {
    guard canWriteProfile else { return }
    do { try profile.save(to: DataFolder.root) } catch { self.error = error.localizedDescription }
  }
  // The cookies auto fill keeps between runs, in the browser profile the apply service uses.
  func clearBrowserData() async {
    await applying.stop()  // Chrome holds the files while it runs
    let folder = DataFolder.root.appending(path: "apply-browser")
    do {
      if FileManager.default.fileExists(atPath: folder.path) {
        try FileManager.default.removeItem(at: folder)
      }
      message = "Cookies cleared"
    } catch { self.error = error.localizedDescription }
  }
  func save(_ msg: String = "") {
    guard canWrite else { return }
    do {
      try FileManager.default.createDirectory(
        at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
      try JSONEncoder().encode(db).write(to: file, options: .atomic)
      if !msg.isEmpty { message = msg }
    } catch { self.error = error.localizedDescription }
  }
  func filter(_ job: Job) -> Bool {
    search.clean.isEmpty
      || [job.title, job.company, job.location, job.session, job.req].joined(separator: " ")
        .localizedCaseInsensitiveContains(search.clean)
  }
  func go(_ destination: Tab) {
    search = ""
    tab = destination
  }
  func put(_ job: Job) {
    if let i = db.jobs.firstIndex(where: { $0.id == job.id }) {
      db.jobs[i] = job
    } else {
      _ = db.merge(job)
    }
    save()
    sweepLogos()
  }
  func move(_ id: UUID, _ stage: Stage) {
    guard let i = db.jobs.firstIndex(where: { $0.id == id }), db.jobs[i].stage != stage else {
      return
    }
    undoJobs = [db.jobs[i]]
    db.jobs[i].move(stage)
    save("\(db.jobs[i].company) moved to \(stage.rawValue)")
    if stage == .applied { sweepLogos() }
  }
  func delete(_ id: UUID) {
    guard let job = db.remove(id) else { return }
    if selected == id { selected = nil }
    undoJobs = []
    save("Deleted \(job.company) · \(job.title)")
  }
  func addRound(_ id: UUID) {
    guard let i = db.jobs.firstIndex(where: { $0.id == id }) else { return }
    undoJobs = [db.jobs[i]]
    db.jobs[i].addRound()
    save("\(db.jobs[i].company) · \(db.jobs[i].statusLabel)")
  }
  func undo() {
    for j in undoJobs { if let i = db.jobs.firstIndex(where: { $0.id == j.id }) { db.jobs[i] = j } }
    undoJobs = []
    message = ""
    save()
  }
  func scan() async {
    guard !scanning else { return }
    scanning = true
    progress = "Starting…"
    defer {
      scanning = false
      progress = ""
    }
    var note = ""
    if ServiceSettings.enabled {
      if await scanWithService() { return }
      let why = serviceNote.isEmpty ? "It is not running." : serviceNote
      note = "The built-in scanner was used. " + why + " "
      scanNote = "Scraper service not answering. Simplify is not updating."
    }
    let boards = db.boards
    let dated = Set(db.jobs.filter { $0.opened != nil && !$0.source.isEmpty }.map(\.posting))
    let result = await Scanner.run(boards, dated: dated) { done, count in
      await MainActor.run { self.progress = "\(done)/\(count) boards" }
    }
    var fresh = [Job]()
    let initial = db.lastScan == nil
    for i in db.jobs.indices where result.success.contains(db.jobs[i].source) {
      db.jobs[i].checked = nil
    }
    for job in result.jobs where db.take(job) { fresh.append(job) }
    db.lastScan = Date()
    freshness.boards = db.lastScan
    let visible = db.openings
    let matched = visible.filter { result.success.contains($0.source) }.count
    db.lastReport =
      note + "\(result.checked) postings checked across \(result.success.count) boards. \(matched) unique matches."
    if !result.failed.isEmpty {
      db.lastReport += " Unavailable: " + result.failed.sorted().joined(separator: ", ")
    }
    save()
    sweepLogos()
    if !initial { await notify(fresh, visible: visible) }
  }
  func sync(history: Bool = false) async {
    let account = UserDefaults.standard.string(forKey: "account") ?? ""
    guard !syncing, !account.isEmpty else { return }
    syncing = true
    defer { syncing = false }
    let start = Date()
    let since = history ? Date.distantPast : db.synced ?? start.addingTimeInterval(-86400)
    do {
      let events = try await Task.detached {
        try MailReader.events(account: account, since: max(since, Date(timeIntervalSince1970: 0)))
      }.value
      let previous = db.ingest(events)
      if !previous.isEmpty { undoJobs = previous }
      db.synced = start
      save("\(previous.count) applications updated · \(db.review.count) to review")
    } catch { self.error = error.localizedDescription }
  }
  func load(_ url: URL) async {
    do {
      let jobs = try await Task.detached {
        let rows =
          try url.pathExtension.lowercased() == "xlsx"
          ? Importer.xlsx(url) : Importer.csv(String(contentsOf: url, encoding: .utf8))
        return try Importer.jobs(rows)
      }.value
      let before = db.jobs.count
      for job in jobs { _ = db.merge(job) }
      save(
        "Imported \(db.jobs.count-before) applications · \(jobs.filter{$0.applied==nil}.count) without full application dates"
      )
      sweepLogos()
    } catch {
      self.error =
        "Import failed. Use a CSV or XLSX with Company and Role/Team columns on the first sheet. "
        + error.localizedDescription
    }
  }
  func apply(_ job: Job) async {
    if job.needsCheck {
      guard await Scanner.verify(job) else {
        error = "The application could not be verified. Refresh to check availability."
        return
      }
    }
    if let url = job.link.web { NSWorkspace.shared.open(url) }
  }
}
