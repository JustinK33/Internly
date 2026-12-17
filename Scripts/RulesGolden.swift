import Foundation

// Records what the Swift Rules and string and date helpers return for a list of inputs.
// The Python service's tests assert the same outputs, which pins the port to the real behavior.
// Usage: Scripts/rules-golden.sh
@main enum RulesGolden {
  static func main() throws {
    let args = CommandLine.arguments
    guard args.count == 3 else { fatalError("usage: RulesGolden <inputs.json> <golden.json>") }
    let cases =
      try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: args[1])))
      as! [String: [Any]]
    let now = Date(timeIntervalSince1970: 1_797_292_800)
    func text(_ name: String, _ run: (String) -> Any?) -> [[String: Any]] {
      (cases[name] as! [String]).map { ["in": $0, "out": run($0) ?? NSNull()] }
    }
    // A date-only value is a calendar day, so record the local day. Instants record UTC.
    let day = DateFormatter()
    day.locale = Locale(identifier: "en_US_POSIX")
    day.dateFormat = "yyyy-MM-dd"
    let utc = ISO8601DateFormatter()
    let dates: [[String: Any]] = (cases["posting_date"] as! [[String: Any]]).map { item in
      let found = Scanner.postingDate(
        in: item["page"] as! String, title: item["title"] as! String, now: now)
      let out: Any =
        found.map { ["day": day.string(from: $0), "instant": utc.string(from: $0)] } ?? NSNull()
      return ["in": item, "out": out]
    }
    let golden: [String: Any] = [
      "category": text("category") { Rules.category($0) },
      "term": text("term") { Rules.term($0, now: now) },
      "salary": text("salary") { Rules.salary($0) },
      "undergraduate": text("undergraduate") { Rules.undergraduate($0) },
      "us": text("us") { Rules.us($0) },
      "plain": text("plain") { $0.plain },
      "key": text("key") { $0.key },
      "web": text("web") { $0.web?.absoluteString },
      "canonical": text("canonical") { $0.canonical },
      "posting_date": dates,
    ]
    let data = try JSONSerialization.data(
      withJSONObject: golden, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
    try data.write(to: URL(fileURLWithPath: args[2]))
    print("wrote \(cases.values.map(\.count).reduce(0, +)) cases to \(args[2])")
  }
}
