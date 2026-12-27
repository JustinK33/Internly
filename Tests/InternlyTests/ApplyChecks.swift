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
  ]
  let no = [
    ("https://acme.wd1.myworkdayjobs.com/careers/job/x", ""),
    ("http://jobs.lever.co/acme/abc", ""),
    ("https://acme.example/careers?gh_jid=9", ""),
    ("https://jobs.lever.co/acme", ""),
  ]
  for (link, source) in yes { precondition(AutofillSupport.supports(link: link, source: source)) }
  for (link, source) in no { precondition(!AutofillSupport.supports(link: link, source: source)) }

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
