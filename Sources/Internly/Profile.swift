import Foundation

// What auto fill types into application forms. It is kept in profile.json in the data folder,
// apart from state.json, and is readable only by you.
struct Experience: Codable, Equatable, Identifiable {
  var id = UUID()
  var title = "", company = "", location = "", start = "", end = "", kind = "", summary = ""
}
struct Education: Codable, Equatable, Identifiable {
  var id = UUID()
  var school = "", degree = "", major = "", start = "", end = "", gpa = ""
}
struct ProfileField: Identifiable {
  var id: String  // the key in profile.json
  var label: String
  var choices: [String] = []  // empty means free text

  init(_ id: String, _ label: String, _ choices: [String] = []) {
    self.id = id
    self.label = label
    self.choices = choices
  }

  private static let yesNo = ["Yes", "No"]
  static let personal = [
    ProfileField("firstName", "First name"), ProfileField("lastName", "Last name"),
    ProfileField("preferredName", "Preferred name"), ProfileField("suffix", "Suffix"),
    ProfileField("email", "Email"), ProfileField("phone", "Phone"),
    ProfileField("birthday", "Birthday"), ProfileField("location", "Location"),
    ProfileField("address", "Address"), ProfileField("address2", "Address 2"),
    ProfileField("postalCode", "Postal code"), ProfileField("linkedin", "LinkedIn URL"),
    ProfileField("github", "GitHub URL"), ProfileField("website", "Website"),
  ]
  // Never guessed: a blank answer here is left blank on the form too.
  static let eligibility = [
    ProfileField("authorizedUS", "Authorized to work in the US", yesNo),
    ProfileField("authorizedCanada", "Authorized to work in Canada", yesNo),
    ProfileField("authorizedUK", "Authorized to work in the United Kingdom", yesNo),
    ProfileField("sponsorship", "Need visa sponsorship, now or later", yesNo),
    ProfileField("gender", "Gender", ["Male", "Female", "Non-binary", "Decline to answer"]),
    ProfileField("ethnicity", "Ethnicity"),
    ProfileField("lgbtq", "Identify as LGBTQ+", yesNo + ["Decline to answer"]),
    ProfileField("disability", "Have a disability", yesNo + ["Decline to answer"]),
    ProfileField("veteran", "Veteran", yesNo + ["Decline to answer"]),
  ]
  static let pay = [
    ProfileField("hourlyPay", "Hourly rate ($)"), ProfileField("yearlySalary", "Yearly salary ($)"),
  ]
}
struct Profile: Codable, Equatable {
  var fields = [String: String]()  // by ProfileField.id, so a new field needs no migration
  var skills = ""
  var experience = [Experience]()
  var education = [Education]()
  var resume = ""  // file name inside the resume folder

  static func file(in root: URL) -> URL { root.appending(path: "profile.json") }
  func resumeFile(in root: URL) -> URL? {
    resume.isEmpty ? nil : root.appending(path: "resume").appending(path: resume)
  }

  // A missing file is an empty profile. A broken one throws, so it is never saved over.
  static func load(from root: URL) throws -> Profile {
    let file = file(in: root)
    guard FileManager.default.fileExists(atPath: file.path) else { return Profile() }
    return try JSONDecoder().decode(Profile.self, from: Data(contentsOf: file))
  }

  func save(to root: URL) throws {
    let fm = FileManager.default
    try fm.createDirectory(at: root, withIntermediateDirectories: true)
    let file = Self.file(in: root)
    try JSONEncoder().encode(self).write(to: file, options: .atomic)
    try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
  }

  // Copies the chosen file in, so moving or editing the original changes nothing.
  mutating func setResume(_ source: URL, in root: URL) throws {
    let fm = FileManager.default
    let data = try Data(contentsOf: source)
    let folder = root.appending(path: "resume")
    try? fm.removeItem(at: folder)
    try fm.createDirectory(
      at: folder, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
    let copy = folder.appending(path: source.lastPathComponent)
    try data.write(to: copy)
    try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: copy.path)
    resume = source.lastPathComponent
  }
}
