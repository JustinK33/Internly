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
struct Project: Codable, Equatable, Identifiable {
  var id = UUID()
  var name = "", link = "", start = "", end = "", summary = ""
}
struct Language: Codable, Equatable, Identifiable {
  var id = UUID()
  var name = "", level = ""
}
struct ProfileLink: Codable, Equatable, Identifiable {
  var id = UUID()
  var label = "", url = ""
}
// An answer to a question a form asked, reused the next time it is asked.
struct Answer: Codable, Equatable, Identifiable {
  var id = UUID()
  var question = "", answer = ""
}
struct Document: Codable, Equatable, Identifiable {
  enum Kind: String, Codable { case resume, coverLetter }
  var id = UUID()
  var kind = Kind.resume
  var path = ""  // inside the data folder
  var added = Date()
  var isDefault = false
  var name: String { (path as NSString).lastPathComponent }
}
// What you are looking for. Each one is a Discover filter, empty meaning any.
struct JobPreferences: Codable, Equatable {
  var role = "", session = "", workType = "", location = ""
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
  private static let declinable = ["Yes", "No", "Decline to answer"]
  static let contact = [
    ProfileField("firstName", "First name"), ProfileField("middleName", "Middle name"),
    ProfileField("lastName", "Last name"), ProfileField("preferredName", "Preferred name"),
    ProfileField("suffix", "Suffix"), ProfileField("email", "Email"),
    ProfileField("phone", "Phone"), ProfileField("birthday", "Birthday"),
  ]
  static let address = [
    ProfileField("location", "Location"), ProfileField("address", "Address"),
    ProfileField("address2", "Address 2"), ProfileField("address3", "Address 3"),
    ProfileField("postalCode", "Postal code"), ProfileField("county", "County"),
  ]
  // Never guessed: a blank answer here is left blank on the form too.
  static let authorization = [
    ProfileField("authorizedUS", "Authorized to work in the US", yesNo),
    ProfileField("authorizedCanada", "Authorized to work in Canada", yesNo),
    ProfileField("authorizedUK", "Authorized to work in the United Kingdom", yesNo),
    ProfileField("sponsorship", "Need visa sponsorship, now or later", yesNo),
    ProfileField("usStatus", "US work status", ["Citizen or permanent resident", "Visa"]),
    ProfileField("embargoedCountry", "Citizen or resident of Cuba, Iran, North Korea or Syria", yesNo),
    ProfileField("governmentWork", "Worked for the US government or military", yesNo),
  ]
  static let demographics = [
    ProfileField("ethnicity", "Ethnicity"),
    ProfileField("hispanic", "Hispanic or Latino", declinable),
    ProfileField("gender", "Gender", ["Male", "Female", "Non-binary", "Decline to answer"]),
    ProfileField("lgbtq", "Identify as LGBTQ+", declinable),
    ProfileField("disability", "Have a disability", declinable),
    ProfileField("veteran", "Veteran", declinable),
  ]
  static let links = [
    ProfileField("linkedin", "LinkedIn URL"), ProfileField("github", "GitHub URL"),
    ProfileField("website", "Website"),
  ]
  static let pay = [
    ProfileField("hourlyPay", "Target hourly rate ($)"),
    ProfileField("minHourly", "Lowest hourly rate ($)"),
    ProfileField("yearlySalary", "Target yearly salary ($)"),
    ProfileField("minYearly", "Lowest yearly salary ($)"),
  ]
  static let availability = [
    ProfileField("startDate", "Earliest start date"), ProfileField("endDate", "Latest end date"),
    ProfileField("relocate", "Willing to relocate", yesNo),
    ProfileField("commute", "Within commuting distance of the office", yesNo),
    ProfileField("inOffice", "Comfortable working in the office", yesNo),
    ProfileField("otherRoles", "Consider me for other jobs at the company", yesNo),
  ]
}
// The pages of the profile, in sidebar order.
enum ProfilePage: String, CaseIterable {
  case profile = "Profile"
  case personal = "Personal info"
  case preferences = "Job preferences"
  case autofill = "Autofill"
}
struct Profile: Codable, Equatable {
  var fields = [String: String]()  // by ProfileField.id, so a new field needs no migration
  var skills = ""
  var experience = [Experience]()
  var education = [Education]()
  var projects = [Project]()
  var languages = [Language]()
  var links = [ProfileLink]()
  var answers = [Answer]()
  var documents = [Document]()
  var preferences = JobPreferences()
  var autofill = AutofillSettings()
  var dismissedSkills = [String]()  // keywords you said you do not have

  init() {}

  private enum Legacy: String, CodingKey { case resume }

  // Missing keys are empty, so an older profile loads. The first version kept one resume by
  // file name, which becomes the default document without the file moving.
  init(from decoder: Decoder) throws {
    let c = try decoder.container(keyedBy: CodingKeys.self)
    fields = try c.value(.fields, fields)
    skills = try c.value(.skills, skills)
    experience = try c.value(.experience, experience)
    education = try c.value(.education, education)
    projects = try c.value(.projects, projects)
    languages = try c.value(.languages, languages)
    links = try c.value(.links, links)
    answers = try c.value(.answers, answers)
    documents = try c.value(.documents, documents)
    preferences = try c.value(.preferences, preferences)
    autofill = try c.value(.autofill, autofill)
    dismissedSkills = try c.value(.dismissedSkills, dismissedSkills)
    let old = try decoder.container(keyedBy: Legacy.self).value(.resume, "")
    if documents.isEmpty && !old.isEmpty {
      documents = [Document(path: "resume/" + old, isDefault: true)]
    }
  }

  static func file(in root: URL) -> URL { root.appending(path: "profile.json") }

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

  // MARK: Documents

  func defaultDocument(_ kind: Document.Kind) -> Document? {
    let all = documents.filter { $0.kind == kind }
    return all.first(where: \.isDefault) ?? all.first
  }

  // Copies the chosen file in, so moving or editing the original changes nothing.
  mutating func addDocument(_ source: URL, as kind: Document.Kind, in root: URL) throws {
    let fm = FileManager.default
    let data = try Data(contentsOf: source)
    var document = Document(kind: kind)
    document.path = "documents/\(document.id.uuidString)/\(source.lastPathComponent)"
    let copy = root.appending(path: document.path)
    try fm.createDirectory(
      at: copy.deletingLastPathComponent(), withIntermediateDirectories: true,
      attributes: [.posixPermissions: 0o700])
    try data.write(to: copy)
    try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: copy.path)
    documents.append(document)
    setDefault(document.id)  // the newest upload is the one you mean to use
  }

  mutating func setDefault(_ id: UUID) {
    guard let kind = documents.first(where: { $0.id == id })?.kind else { return }
    for i in documents.indices where documents[i].kind == kind {
      documents[i].isDefault = documents[i].id == id
    }
  }

  mutating func removeDocument(_ id: UUID, in root: URL) {
    guard let i = documents.firstIndex(where: { $0.id == id }) else { return }
    let gone = documents.remove(at: i)
    try? FileManager.default.removeItem(at: root.appending(path: gone.path))
    if gone.isDefault, let next = documents.last(where: { $0.kind == gone.kind }) {
      setDefault(next.id)
    }
  }

  // MARK: Skills

  var skillList: [String] {
    skills.split(whereSeparator: { $0 == "," || $0.isNewline })
      .map { String($0).trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
  }

  // Adds the ones you do not have yet, whatever their capitals. Adding one by hand also takes
  // back an earlier "I do not have this".
  mutating func addSkills(_ new: [String]) {
    var all = skillList
    var seen = Set(all.map { $0.lowercased() })
    for skill in new.map(\.clean) where !skill.isEmpty {
      dismissedSkills.removeAll { $0.lowercased() == skill.lowercased() }
      if seen.insert(skill.lowercased()).inserted { all.append(skill) }
    }
    skills = all.joined(separator: ", ")
  }

  // Skills a resume or your experience shows, except the ones you removed or said no to.
  mutating func addEvidencedSkills(_ found: [String]) {
    let no = Set(dismissedSkills.map { $0.lowercased() })
    addSkills(found.filter { !no.contains($0.lowercased()) })
  }

  mutating func dismissSkill(_ skill: String) {
    if !dismissedSkills.contains(skill) { dismissedSkills.append(skill) }
  }

  mutating func removeSkill(_ skill: String) {
    skills = skillList.filter { $0 != skill }.joined(separator: ", ")
    dismissSkill(skill)
  }

  // MARK: Strength

  struct Gap: Equatable {
    var label: String
    var page: ProfilePage
  }

  // How much of what forms usually ask for is filled in. Demographics never count.
  var strength: (percent: Int, missing: [Gap]) {
    func has(_ keys: String...) -> Bool { keys.allSatisfy { !(fields[$0] ?? "").isEmpty } }
    let parts: [(Int, Bool, String, ProfilePage)] = [
      (20, defaultDocument(.resume) != nil, "Add a resume", .profile),
      (20, has("firstName", "lastName", "email", "phone"), "Add contact details", .personal),
      (15, has("authorizedUS", "sponsorship"), "Answer work authorization", .personal),
      (15, !education.isEmpty, "Add education", .profile),
      (10, !experience.isEmpty, "Add work experience", .profile),
      (10, !skillList.isEmpty, "Add skills", .profile),
      (5, has("location"), "Add your location", .personal),
      (5, has("linkedin") || has("github"), "Add LinkedIn or GitHub", .profile),
    ]
    return (
      parts.filter(\.1).map(\.0).reduce(0, +),
      parts.filter { !$0.1 }.map { Gap(label: $0.2, page: $0.3) }
    )
  }
}
