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
  verifyDescriptionBlocks()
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

func verifyDescriptionBlocks() {
  let blocks = DescriptionText.blocks("## Summary\n\nWe build.\n• Code\n- Test\nRequirements:\n")
  precondition(
    blocks == [
      .heading("Summary"), .paragraph("We build."), .bullet("Code"), .bullet("Test"),
      .heading("Requirements:"),
    ])
}
