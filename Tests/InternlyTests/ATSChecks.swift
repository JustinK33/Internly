import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func ats() throws { try verifyATS() }
#else
  @main enum ATSRunner {
    static func main() throws {
      try verifyATS()
      print("ATS checks passed")
    }
  }
#endif

func verifyATS() throws {
  verifyResumeRanking()
  verifyDescriptionBlocks()
  try verifyPastedDescription()
  verifyReadOnRequest()
  // The sample the service's own tests validate, so the two sides cannot drift apart.
  let sample = URL(fileURLWithPath: "services/ats/contract/result.sample.json")
  let result = try JSONDecoder().decode(ATSResult.self, from: Data(contentsOf: sample))
  precondition(result.score == 72 && result.grade == "Good")
  precondition(result.keywords == ATSResult.Part(score: 36, max: 60))
  precondition(result.missing == ["Docker", "AWS"] && result.evidenced.contains("AWS"))

  // Skills with evidence are added once, a skill you removed stays removed until you add it back
  var profile = Profile()
  profile.experience = [Experience(title: "Intern", summary: "Ran AWS")]
  profile.projects = [Project(name: "Board", summary: "In Swift")]
  precondition(profile.experienceText == "Intern\nRan AWS\nBoard\nIn Swift")
  profile.addEvidencedSkills(["Python", "AWS"])
  precondition(profile.skillList == ["Python", "AWS"])
  profile.removeSkill("AWS")
  profile.addEvidencedSkills(["aws", "SQL"])
  precondition(profile.skillList == ["Python", "SQL"])
  profile.addSkills(["AWS"])
  precondition(profile.skillList == ["Python", "SQL", "AWS"] && profile.dismissedSkills.isEmpty)
}

// What you paste is saved with the opening, and a later scan must not wipe it.
func verifyPastedDescription() throws {
  var library = Library()
  let scanned = Job(company: "IBM", title: "Intern", link: "https://x.example/job/1")
  _ = library.merge(scanned)
  let id = library.jobs[0].id
  library.paste("  Python and SQL  ", for: id)
  var again = scanned
  _ = library.merge(again)
  again.details = "A short feed summary"
  _ = library.merge(again)
  precondition(library.jobs.count == 1 && library.jobs[0].details == "Python and SQL")
  precondition(library.jobs[0].pasted == true)

  let saved = try JSONDecoder().decode(Library.self, from: JSONEncoder().encode(library))
  precondition(saved.jobs[0].details == "Python and SQL" && saved.jobs[0].pasted == true)

  // Removed, the next scan fills it again
  library.paste("", for: id)
  precondition(library.jobs[0].details.isEmpty && library.jobs[0].pasted == nil)
  _ = library.merge(again)
  precondition(library.jobs[0].details == "A short feed summary")
  // A scan without a description keeps the one already there
  _ = library.merge(scanned)
  precondition(library.jobs[0].details == "A short feed summary")
}

// Paycor asks automated tools to stay away, so its page is read only when you ask.
func verifyReadOnRequest() {
  func asks(_ link: String) -> Bool { Job(company: "A", title: "B", link: link).readOnRequest }
  precondition(asks("https://recruitingbypaycor.com/career/JobIntroduction.action?id=1"))
  precondition(asks("https://www.RecruitingByPaycor.com./career/x"))
  precondition(!asks("https://evilrecruitingbypaycor.com/x"))
  precondition(!asks("https://jobs.lever.co/a/b") && !asks(""))
}

func verifyDescriptionBlocks() {
  let blocks = DescriptionText.blocks("## Summary\n\nWe build.\n• Code\n- Test\nRequirements:\n")
  precondition(
    blocks == [
      .heading("Summary"), .paragraph("We build."), .bullet("Code"), .bullet("Test"),
      .heading("Requirements:"),
    ])
}

func verifyResumeRanking() {
  func entry(_ name: String, _ score: Int?) -> ScoredResume {
    ScoredResume(resume: Document(path: name), result: ATSResult(score: score))
  }
  let swe = entry("swe", 70)
  let data = entry("data", 85)
  let unread = entry("scan", nil)
  let order = { ScoredResume.ranked($0, preferred: swe.resume.id).map(\.resume.name) }
  // The highest score wins, one that cannot be scored comes last
  precondition(order([unread, swe, data]) == ["data", "swe", "scan"])
  // A tie, or nothing scorable, goes to your default resume
  precondition(order([entry("other", 70), swe]) == ["swe", "other"])
  let blank = ScoredResume(resume: swe.resume, result: ATSResult())
  precondition(order([unread, blank]).first == "swe")
  precondition(
    ScoredResume.ranked([unread, swe], preferred: unread.resume.id).first?.resume.name == "swe")
}
