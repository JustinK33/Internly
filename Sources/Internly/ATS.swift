import Foundation

// The ats service's answer, see services/ats/contract.
struct ATSResult: Decodable, Equatable {
  struct Part: Decodable, Equatable {
    var score: Int
    var max: Int
  }
  var score: Int?  // nil when there is nothing fair to score, and `reason` says why
  var reason = ""
  var keywords: Part?
  var formatting: Part?
  var content: Part?
  var matched = [String]()
  var missing = [String]()
  var evidenced = [String]()
  var fixes = [String]()

  var grade: String {
    guard let score else { return "" }
    return score >= 80 ? "Strong" : score >= 60 ? "Good" : "Needs work"
  }
}

extension ServiceClient {
  func score(filename: String, resume: Data, description: String, experience: String) async throws
    -> ATSResult
  {
    let body = try JSONEncoder().encode([
      "filename": filename, "resume": resume.base64EncodedString(), "description": description,
      "experience": experience,
    ])
    return try decode(ATSResult.self, from: await send("POST", "/v1/score", body: body))
  }
}

extension ServiceClient {
  // The description published on the posting's own page, or why there is none.
  func description(of link: String) async throws -> (text: String, reason: String) {
    struct Reply: Decodable {
      var description: String
      var reason: String
    }
    let body = try JSONEncoder().encode(["url": link])
    let reply = try decode(
      Reply.self, from: await send("POST", "/v1/description", body: body, timeout: 40))
    return (reply.description, reply.reason)
  }
}

struct ScoredResume: Equatable {
  var resume: Document
  var result: ATSResult

  // Best first. A tie goes to your default resume, one that cannot be scored goes last.
  static func ranked(_ list: [ScoredResume], preferred: UUID?) -> [ScoredResume] {
    list.sorted { a, b in
      let first = a.result.score ?? -1
      let second = b.result.score ?? -1
      return first != second ? first > second : a.resume.id == preferred
    }
  }
}

extension Profile {
  // Everything you wrote about your work, as evidence for the skills a posting asks for.
  var experienceText: String {
    (experience.flatMap { [$0.title, $0.summary] } + projects.flatMap { [$0.name, $0.summary] })
      .filter { !$0.isEmpty }.joined(separator: "\n")
  }
}
