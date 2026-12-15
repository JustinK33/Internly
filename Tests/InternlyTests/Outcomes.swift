import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func rejectionHistory() throws { try verifyOutcomes() }
#else
  @main enum OutcomeRunner {
    static func main() throws {
      try verifyOutcomes()
      print("Outcome checks passed")
    }
  }
#endif

func verifyOutcomes() throws {
  try verifyResponseTimes()
  for stage in Stage.priorStages {
    var job = Job(company: "Test", title: "Software Intern", link: "https://example.com/1")
    job.move(.applied)
    job.move(stage)
    let firstResponse = job.response
    job.move(.rejected)
    job.move(.rejected)
    precondition(job.statusLabel == stage.rawValue + " → Rejected")
    precondition(job.reachedInterview == [.interview, .final, .offer].contains(stage))
    if let firstResponse { precondition(job.response == firstResponse) }
    var library = Library()
    _ = library.merge(job)
    _ = library.merge(Job(company: "Test", title: "Software Intern", link: job.link))
    let saved = try JSONDecoder().decode(Library.self, from: JSONEncoder().encode(library))
    precondition(saved.jobs.count == 1 && saved.jobs[0].rejectedAfter == stage)
  }

  var old = Job(company: "Test", title: "Software Intern", stage: .rejected)
  precondition(old.rejectedAfter == nil)
  old.setRejectedAfter(.interview)
  precondition(old.stage == .rejected && old.reachedInterview)
  old.setRejectedAfter(.oa)
  precondition(!old.reachedInterview && old.stage == .rejected)
  old.move(.applied)
  precondition(old.rejectedAfter == nil)

  var library = Library()
  library.jobs = [old]
  let events = [Stage.interview, .rejected].map {
    MailEvent(id: $0.rawValue, subject: "Test Software Intern", date: Date(), stage: $0)
  }
  let undo = library.ingest(events)
  precondition(undo.first?.stage == .applied)
  precondition(library.jobs.first?.statusLabel == "Interview → Rejected")
  precondition(library.jobs.filter(\.reachedInterview).count == 1)
  let imported = try Importer.jobs([
    ["Company", "Role", "Status"], ["Test", "Intern", "Interview → Rejected"],
  ])
  precondition(imported.first?.rejectedAfter == .interview)
}

func verifyResponseTimes() throws {
  let day = Calendar.current.startOfDay(for: Date(timeIntervalSince1970: 1_750_000_000))
  let tomorrow = Calendar.current.date(byAdding: .day, value: 1, to: day)!
  var job = Job(company: "Example", title: "Software Intern", stage: .applied, applied: day)
  job.response = tomorrow
  precondition(job.responseDays == nil && !job.hasReply)
  job.response = nil
  job.move(.rejected)
  precondition(job.response == nil && job.responseDays == nil)
  job.recordMail(MailEvent(id: "1", subject: "Application received", date: day, stage: .applied))
  precondition(job.firstReply == nil)
  job.recordMail(MailEvent(id: "2", subject: "Rejection", date: tomorrow, stage: .rejected))
  precondition(job.responseDays == 1)
  job.recordMail(
    MailEvent(id: "3", subject: "Online assessment", date: day.addingTimeInterval(3600), stage: .oa)
  )
  precondition(job.stage == .rejected && job.responseDays == 0)
  job.recordMail(
    MailEvent(
      id: "4", subject: "Interview", date: day.addingTimeInterval(-86400), stage: .interview))
  precondition(job.responseDays == 0)
  job.move(.applied)
  precondition(job.response == nil)
  let rows = try Importer.jobs([
    ["Company", "Role", "Status", "Date Applied", "First response"],
    ["Example", "Intern", "Ghosted", "2026-01-02", "2026-01-05"],
    ["Example", "Intern", "Applied", "2026-01-02", "2026-01-05"],
    ["Example", "Intern", "Rejected", "2026-01-02", "2026-01-05"],
  ])
  precondition(rows.compactMap(\.responseDays) == [3])
}
