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

  var profile = Profile()
  profile.fields = ["firstName": "Sam", "sponsorship": "No"]
  profile.skills = "Swift"
  profile.experience = [Experience(title: "Intern", company: "Acme", summary: "Built things")]
  profile.education = [Education(school: "State", end: "May 2028")]
  try fm.createDirectory(at: root, withIntermediateDirectories: true)
  let original = root.appending(path: "cv.pdf")
  try Data("one".utf8).write(to: original)
  try profile.setResume(original, in: root)
  try profile.save(to: root)

  let loaded = try Profile.load(from: root)
  precondition(loaded == profile)
  let copy = profile.resumeFile(in: root)!
  let modes = [try mode(Profile.file(in: root)), try mode(copy)]
  precondition(modes == [0o600, 0o600])

  // Choosing the copy itself, or a new file, keeps exactly one resume
  try profile.setResume(copy, in: root)
  let kept = try Data(contentsOf: copy)
  precondition(kept == Data("one".utf8))
  let next = root.appending(path: "new.pdf")
  try Data("two".utf8).write(to: next)
  try profile.setResume(next, in: root)
  precondition(profile.resume == "new.pdf" && !fm.fileExists(atPath: copy.path))

  // A broken file is an error, never an empty profile that would be saved over it
  try Data("{".utf8).write(to: Profile.file(in: root))
  precondition((try? Profile.load(from: root)) == nil)
}
