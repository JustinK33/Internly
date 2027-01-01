import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func apply() throws { try verifyApplyWire() }
#else
  @main enum ApplyRunner {
    static func main() throws {
      try verifyApplyWire()
      print("Apply checks passed")
    }
  }
#endif

func verifyApplyWire() throws {
  // The sample the service's own tests validate, so the two sides cannot drift apart.
  let sample = URL(fileURLWithPath: "services/apply/contract/application.sample.json")
  let run = try JSONDecoder().decode(ApplyRun.self, from: Data(contentsOf: sample))
  precondition(run.status == "needs_you" && !run.isFinished && run.site == "lever")
  precondition(run.fields.filter(\.needsYou).map(\.label) == ["Why us?"])
  precondition(run.learned == [Learned(question: "Why us?", answer: "Because.")])

  // The button shows exactly where the service can fill, see tests in services/apply
  let yes = [
    ("https://job-boards.greenhouse.io/acme/jobs/123", ""),
    ("https://jobs.lever.co/acme/abc/apply", ""),
    ("https://jobs.ashbyhq.com/acme/def", ""),
    ("https://acme.example/careers?gh_jid=9", "greenhouse:acme"),
    ("https://acme.applytojob.com/apply/Ab1/Data-Intern?source=x", ""),
    ("https://jobs.jobvite.com/acme/job/oAbc?nl=1&fr=false", ""),
    ("https://recruitingbypaycor.com/career/JobIntroduction.action?clientId=c1&id=j1", ""),
    ("https://Acme.eightfold.ai/careers/job/123", ""),
    ("https://acme.eightfold.ai/careers/apply?pid=123", ""),
    ("https://apply.workable.com/acme/j/ABC123", ""),
  ]
  let no = [
    ("http://jobs.lever.co/acme/abc", ""),
    ("https://acme.example/careers?gh_jid=9", ""),
    ("https://jobs.lever.co/acme", ""),
  ]
  // The same lookalikes the service refuses.
  let lookalikes = [
    "http://acme.applytojob.com/apply/Ab1",
    "https://applytojob.com/apply/Ab1",
    "https://acme.applytojob.com.evil.example/apply/Ab1",
    "https://evilapplytojob.com/apply/Ab1",
    "https://acme.applytojob.com/apply",
    "https://jobs.jobvite.com.evil.example/acme/job/oAbc",
    "https://jobs-jobvite.com/acme/job/oAbc",
    "https://jobs.jobvite.com/acme/jobs",
    "https://recruitingbypaycor.com.evil.example/career/JobIntroduction.action?clientId=c&id=j",
    "https://recruitingbypaycor.com/career/JobIntroduction.action?clientId=c",
    "https://recruitingbypaycor.com/career/JobIntroduction.action?clientId=c%2F..&id=j",
    "https://acme.eightfold.ai.evil.example/careers/job/123",
    "https://eightfold.ai/careers/job/123",
    "https://acme.eightfold.ai/careers/job/abc",
    "https://acme.eightfold.ai/careers/apply",
    "https://apply.workable.com.evil.example/acme/j/ABC123",
    "https://apply.workable.com/acme",
    "https://acme.clearcompany.com/careers/jobs/00000000-0000-0000-0000-000000000000/apply",
  ]
  for (link, source) in yes { precondition(AutofillSupport.supports(link: link, source: source)) }
  for (link, source) in no { precondition(!AutofillSupport.supports(link: link, source: source)) }
  for link in lookalikes {
    precondition(!AutofillSupport.supports(link: link, source: ""), "\(link)")
  }

  // Sites you sign in to: only those whose form has been seen show a button
  precondition(!run.canFill)
  precondition(
    AutofillSupport.supports(
      link: "https://acme.wd1.myworkdayjobs.com/en-US/careers/job/x", source: ""))
  for link in [
    "https://myworkdayjobs.com.evil.example/careers/job/x",
    "https://career4.successfactors.com/careers?job=1",
    "https://acme.fa.oraclecloud.com/hcmUI/CandidateExperience/en/job/1",
    "https://careers.example.test/jobs/1",
  ] { precondition(!AutofillSupport.supports(link: link, source: ""), "\(link)") }
  // How one is matched once it is on, see match in sites.py
  let on = [#"careers\.example\.test"#]
  precondition(
    AutofillSupport.supports(link: "https://Careers.example.test/jobs/1", source: "", signIn: on))
  for link in [
    "http://careers.example.test/jobs/1",
    "https://careers.example.test.evil.example/jobs/1",
    "https://evilcareers.example.test/jobs/1",
  ] { precondition(!AutofillSupport.supports(link: link, source: "", signIn: on), "\(link)") }

  // A refused press says why, not that the service is gone
  precondition(
    AutofillSupport.fillFailure(ServiceError.failed("status 409")).contains("no longer"))
  precondition(
    AutofillSupport.fillFailure(ServiceError.unreachable) == "The apply service did not answer.")

  // A site filled for review only is never unlocked for automatic submission
  var settings = AutofillSettings()
  for site in ["lever", "jazzhr", "jobvite", "paycor", "eightfold", "workable"] {
    settings.unlock(site)
  }
  settings.unlock("lever")
  precondition(settings.unlockedSites == ["lever"])

  // What is sent carries the documents and only the parts of the profile a form asks for
  let fm = FileManager.default
  let root = fm.temporaryDirectory.appending(path: "internly-apply-\(UUID().uuidString)")
  defer { try? fm.removeItem(at: root) }
  try fm.createDirectory(at: root, withIntermediateDirectories: true)
  let file = root.appending(path: "cv.pdf")
  try Data("pdf".utf8).write(to: file)
  var profile = Profile()
  profile.fields = ["firstName": "Sam"]
  profile.skills = "Secret"
  profile.dismissedSkills = ["Other"]
  try profile.addDocument(file, as: .resume, in: root)
  var job = Job(company: "Acme", title: "Intern", link: "https://jobs.lever.co/acme/abc")
  job.pay = "$40/hr"
  let body = try JSONEncoder().encode(
    ApplyRequest(
      job: job, profile: profile, root: root, resume: profile.defaultDocument(.resume), score: 80))
  let json = try JSONSerialization.jsonObject(with: body) as! [String: Any]
  precondition((json["resume"] as? [String: String])?["data"] == "cGRm")
  precondition(json["coverLetter"] == nil && json["score"] as? Int == 80)
  let about = json["profile"] as! [String: Any]
  precondition(Set(about.keys) == ["fields", "experience", "education"])
  precondition((json["settings"] as? [String: Any])?["mode"] as? String == "review")

  // Records are private and old ones are dropped
  let now = Date()
  func record(_ daysAgo: Double) -> SentRecord {
    SentRecord(
      date: now.addingTimeInterval(-daysAgo * 86400), company: "Acme", title: "\(daysAgo)",
      link: "", automatic: false, answers: [.init(label: "Email", value: "sam@example.com")])
  }
  try SentRecord.add(record(100), keep: 365, in: root)
  try SentRecord.add(record(0), keep: 90, in: root)
  precondition(SentRecord.load(from: root).map(\.title) == ["0.0"])
  let mode =
    try fm.attributesOfItem(atPath: SentRecord.file(in: root).path)[.posixPermissions] as! Int
  precondition(mode == 0o600)
}
