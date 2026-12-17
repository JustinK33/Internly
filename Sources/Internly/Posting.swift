import Foundation

// The scraper service's wire format. See services/scraper/contract/ and
// docs/scraper-service/architecture.md. Field names match the posting half of Job.
// Application data (stage, path, applied) is never part of it.
struct Posting: Codable {
  var company: String, title: String
  var link = "", posting = "", req = "", source = "", location = "", mode = "", session = "",
    pay = "", details = ""
  var seen: Date, opened: Date?, checked: Date?
  var employerID: String?

  // Optional and defaulted keys may be missing from the JSON.
  init(from decoder: Decoder) throws {
    let c = try decoder.container(keyedBy: CodingKeys.self)
    company = try c.decode(String.self, forKey: .company)
    title = try c.decode(String.self, forKey: .title)
    link = try c.decodeIfPresent(String.self, forKey: .link) ?? ""
    posting = try c.decodeIfPresent(String.self, forKey: .posting) ?? ""
    req = try c.decodeIfPresent(String.self, forKey: .req) ?? ""
    source = try c.decodeIfPresent(String.self, forKey: .source) ?? ""
    location = try c.decodeIfPresent(String.self, forKey: .location) ?? ""
    mode = try c.decodeIfPresent(String.self, forKey: .mode) ?? ""
    session = try c.decodeIfPresent(String.self, forKey: .session) ?? ""
    pay = try c.decodeIfPresent(String.self, forKey: .pay) ?? ""
    details = try c.decodeIfPresent(String.self, forKey: .details) ?? ""
    seen = try c.decode(Date.self, forKey: .seen)
    opened = try c.decodeIfPresent(Date.self, forKey: .opened)
    checked = try c.decodeIfPresent(Date.self, forKey: .checked)
    employerID = try c.decodeIfPresent(String.self, forKey: .employerID)
  }

  var job: Job {
    var job = Job(
      company: company, title: title, link: link, posting: posting, req: req, source: source,
      location: location, mode: mode, session: session, pay: pay, details: details)
    job.seen = seen
    job.opened = opened
    job.checked = checked
    job.employerID = employerID
    return job
  }
}
struct ServiceItem: Codable {
  var job: Posting
  var removedAt: Date?
}
struct ServiceJobs: Codable {
  var version: Int
  var jobs: [ServiceItem]

  static func decode(_ data: Data) throws -> Self {
    let decoder = JSONDecoder()
    decoder.dateDecodingStrategy = .iso8601
    return try decoder.decode(Self.self, from: data)
  }
}
