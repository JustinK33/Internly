import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func discovery() { verifyDiscovery() }
#else
  @main enum TestRunner {
    static func main() {
      verifyDiscovery()
      print("Discovery checks passed")
    }
  }
#endif

func verifyDiscovery() {
  verifyActivity()
  verifyApplicationVisibility()
  let now = Date(timeIntervalSince1970: 1_797_292_800)
  precondition(Rules.category("Airframe Engineering Intern") == nil)
  precondition(Rules.category("AI Engineering Intern") != nil)
  precondition(Rules.category("AI Product Manager MBA Intern") == nil)
  precondition(Rules.category("Software Engineering Intern, Android") == nil)
  precondition(
    Rules.term("Software Intern - 2027 Summer Term\nGraduating Winter 2028", now: now)
      == "Summer 2027")
  precondition(Rules.term("Software Intern\nGraduating Spring 2028", now: now) == nil)
  precondition(Rules.salary("USA hourly base pay: $60.58") == "$60.58/hr")
  precondition(Rules.salary("Hourly Pay Range\n$55 &mdash; $65 USD".plain) == "$55 – $65/hr")
  precondition(Rules.salary("Salary range: $8,000 - $10,000 USD per month") != nil)
  precondition(Rules.salary("Monthly Salary of $16,500 plus bonus") == "$16,500/month")
  precondition(Rules.salary("$14-$17/hr") != nil)
  precondition(Rules.salary("Hourly rate $12 - $16 USD") == nil)
  precondition(Rules.salary("This is an unpaid internship") == nil)
  precondition(Rules.salary("Paid internship") != nil)
  precondition(Rules.undergraduate("Bachelor’s degree, graduating December 2027 or later"))
  precondition(!Rules.undergraduate("PhD only"))
  let page =
    #"<script type="application/ld+json">{"@type":"JobPosting","title":"Software Intern","datePosted":"2026-08-14","dateModified":"2026-12-01"}</script>"#
  let posted = Scanner.postingDate(in: page, title: "Software Intern", now: now)
  precondition(posted == Calendar.current.date(from: DateComponents(year: 2026, month: 8, day: 14)))
  precondition(Scanner.postingDate(in: page, title: "Data Intern", now: now) == nil)
  precondition(
    Scanner.postingDate(
      in: page.replacingOccurrences(of: "datePosted", with: "updatedAt"), title: "Software Intern",
      now: now) == nil)
  var db = Library()
  db.boards = Scanner.originalBoards
  db.upgradeBoards()
  precondition(db.boards == Scanner.defaults)
  db.boards = "ashby:example:Example"
  db.upgradeBoards()
  precondition(db.boards == "ashby:example:Example")
  // The list before it was pruned moves to the new one, and the next scan runs at once
  let former = BoardSync.lines(Scanner.formerDefaults), current = BoardSync.lines(Scanner.defaults)
  precondition(former.count == 174 && current.count < 60 && Set(current).isSubset(of: Set(former)))
  db.boards = Scanner.formerDefaults
  db.lastScan = Date()
  db.upgradeBoards()
  precondition(db.boards == Scanner.defaults && db.lastScan == nil)
  // One the user edited, even by one line, is theirs
  db.boards = Scanner.formerDefaults + "\nashby:mine:Mine"
  db.upgradeBoards()
  precondition(db.boards.hasSuffix("ashby:mine:Mine") && BoardSync.lines(db.boards).count == 175)
  db.boards = BoardSync.lines(Scanner.formerDefaults).dropLast().joined(separator: "\n")
  db.upgradeBoards()
  precondition(BoardSync.lines(db.boards).count == 173)
  // The app and the service start from the same list
  db.boards = Scanner.defaults
  db.upgradeBoards()
  precondition(db.boards == Scanner.defaults)
  var job = Job(
    company: "Test", title: "Software Intern", req: "1", session: "Summer 2027", employerID: "same")
  job.opened = posted
  precondition(db.merge(job))
  job.opened = now
  job.req = "2"
  job.id = UUID()
  precondition(!db.merge(job))
  precondition(db.jobs.first?.opened == posted)
  job.employerID = "different"
  job.req = "3"
  precondition(db.merge(job))
}

func verifyApplicationVisibility() {
  var db = Library()
  let title = "Software Engineering Intern (Summer 2027)"
  let date = Date()
  let job = Job(
    company: "Acme", title: title,
    link: "https://job-boards.greenhouse.io/acme/jobs/321#app",
    session: "Summer 2027", opened: date, checked: date)
  var other = job
  other.id = UUID()
  other.link = "https://job-boards.greenhouse.io/acme/jobs/322#app"
  other.title = "Frontend Software Engineering Intern (Summer 2027)"
  var submitted = Job(
    company: "Acme", title: "Software Engineer Intern",
    link: "https://boards.greenhouse.io/acme/jobs/321/confirmation?ref=source",
    opened: date, stage: .applied)
  db.jobs = [job, other, submitted]
  for stage in Stage.allCases where stage != .pending {
    db.jobs[2].move(stage)
    precondition(db.openings.map(\.id) == [other.id])
  }
  db.jobs[2].move(.pending)
  precondition(db.openings.count == 2)
  submitted.link = "https://example.com/careers"
  db.jobs[2] = submitted
  precondition(db.openings.map(\.id) == [other.id])
  db.jobs[1].title = title
  precondition(db.openings.count == 2)
  db.jobs[2].link = "https://example.com/careers?gh_jid=322"
  precondition(db.openings.map(\.id) == [job.id])
  db.jobs[2].link = "https://boards.greenhouse.io/acme/jobs/333"
  precondition(db.openings.count == 2)

  for host in ["jobs.ashbyhq.com", "jobs.lever.co"] {
    let url = "https://" + host + "/acme/" + UUID().uuidString
    db.jobs[0].link = url + "/application"
    db.jobs[2].link = url + "/thanks"
    precondition(db.openings.map(\.id) == [other.id])
    _ = db.merge(db.jobs[0])
    precondition(db.openings.map(\.id) == [other.id])
  }
}

func verifyActivity() {
  var calendar = Calendar(identifier: .gregorian)
  calendar.timeZone = TimeZone(identifier: "America/New_York")!
  let today = calendar.date(from: DateComponents(year: 2026, month: 12, day: 14))!
  let date = calendar.date(from: DateComponents(year: 2026, month: 8, day: 3))!
  let first = calendar.date(byAdding: .day, value: -364, to: today)!
  var library = Library()
  let a = Job(
    company: "A", title: "Intern", link: "https://example.com/students", stage: .rejected,
    applied: date)
  let b = Job(company: "B", title: "Intern", link: a.link, stage: .oa, applied: date)
  precondition(library.merge(a) && library.merge(b))
  precondition(!library.merge(b))
  precondition(a.activityDate == date)
  library.jobs.append(Job(company: "C", title: "Intern", stage: .applied))
  library.jobs.append(Job(company: "D", title: "Intern", stage: .pending, applied: date))
  library.jobs.append(Job(company: "E", title: "Intern", stage: .interview, applied: first))
  library.jobs.append(
    Job(company: "F", title: "Intern", stage: .applied, applied: first.addingTimeInterval(-1)))
  let activity = ApplicationActivity(library.jobs, now: today, calendar: calendar)
  precondition(activity.days.compactMap { $0 }.count == 365)
  precondition(activity.days.compactMap { $0 }.last == today)
  precondition(activity.submissions[date]?.count == 2 && activity.total == 3)
  precondition(activity.missingDates == 1 && activity.peak == 2)
  for (index, day) in activity.days.enumerated() {
    if let day { precondition(index % 7 == (calendar.component(.weekday, from: day) + 5) % 7) }
  }
}
