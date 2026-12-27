import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func profile() throws { try verifyProfile() }
#else
  @main enum ProfileRunner {
    static func main() throws {
      try verifyProfile()
      print("Profile checks passed")
    }
  }
#endif

// The shape the first version of the Profile tab saved, with made up values.
private let firstVersion = """
  {"fields":{"firstName":"Sam"},"skills":"","resume":"cv.pdf","education":[],
   "experience":[{"id":"11111111-1111-1111-1111-111111111111","title":"Intern","company":"Acme",
   "location":"","start":"","end":"","kind":"","summary":""}]}
  """

func verifyProfile() throws {
  let fm = FileManager.default
  let root = fm.temporaryDirectory.appending(path: "internly-profile-\(UUID().uuidString)")
  defer { try? fm.removeItem(at: root) }
  func mode(_ url: URL) throws -> Int {
    try fm.attributesOfItem(atPath: url.path)[.posixPermissions] as! Int
  }

  // No file yet is an empty profile
  let empty = try Profile.load(from: root)
  precondition(empty == Profile())

  // An older file loads with nothing lost, and its resume is the default without moving
  try fm.createDirectory(at: root, withIntermediateDirectories: true)
  try Data(firstVersion.utf8).write(to: Profile.file(in: root))
  let old = try Profile.load(from: root)
  precondition(old.fields["firstName"] == "Sam" && old.experience.first?.company == "Acme")
  precondition(old.defaultDocument(.resume)?.path == "resume/cv.pdf")
  precondition(old.autofill == AutofillSettings())
  precondition(old.autofill.mode == "review" && old.autofill.submitSites.isEmpty)

  // A setting missing from a newer field list keeps its default
  let partial = try JSONDecoder().decode(
    AutofillSettings.self, from: Data(#"{"mode":"submit","dailyLimit":2}"#.utf8))
  precondition(partial.mode == "submit" && partial.dailyLimit == 2 && partial.countdown == 10)

  // Documents are copied, private, and the newest is the default for its kind
  var profile = old
  let one = root.appending(path: "a.pdf")
  try Data("one".utf8).write(to: one)
  try profile.addDocument(one, as: .resume, in: root)
  try profile.addDocument(one, as: .coverLetter, in: root)
  let resume = profile.defaultDocument(.resume)!
  precondition(resume.name == "a.pdf" && profile.documents.count == 3)
  precondition(profile.defaultDocument(.coverLetter)?.name == "a.pdf")
  let copy = root.appending(path: resume.path)
  try profile.save(to: root)
  let modes = [try mode(Profile.file(in: root)), try mode(copy)]
  precondition(modes == [0o600, 0o600])
  let loaded = try Profile.load(from: root)
  precondition(loaded == profile)

  // Removing the default deletes its file and promotes the other one of that kind
  profile.removeDocument(resume.id, in: root)
  precondition(!fm.fileExists(atPath: copy.path))
  precondition(profile.defaultDocument(.resume)?.path == "resume/cv.pdf")
  precondition(profile.defaultDocument(.resume)?.isDefault == true)

  // Skills: no duplicates by capitals, one can be removed
  profile.skills = "Swift, python"
  profile.addSkills(["Python", " SQL", " ", " swift"])
  precondition(profile.skillList == ["Swift", "python", "SQL"])
  profile.removeSkill("python")
  precondition(profile.skills == "Swift, SQL")

  // Strength: nothing is 0, everything asked for is 100, demographics do not count
  precondition(Profile().strength.percent == 0 && Profile().strength.missing.count == 8)
  var full = profile
  for key in [
    "firstName", "lastName", "email", "phone", "authorizedUS", "sponsorship", "location", "github",
  ] { full.fields[key] = "x" }
  full.education = [Education(school: "State")]
  precondition(full.strength.percent == 100 && full.strength.missing.isEmpty)

  // A broken file is an error, never an empty profile that would be saved over it
  try Data("{".utf8).write(to: Profile.file(in: root))
  precondition((try? Profile.load(from: root)) == nil)
}
