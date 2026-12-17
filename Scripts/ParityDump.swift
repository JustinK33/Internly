import Foundation

// Runs the Swift scanner once over a list of boards and prints what it found as JSON, so the
// Python service can be compared against it. Reads the network, writes only the output file.
// Usage: Scripts/parity.sh
@main enum ParityDump {
  static func main() async throws {
    let args = CommandLine.arguments
    guard args.count == 3 else { fatalError("usage: ParityDump <boards.txt> <out.json>") }
    let boards = try String(contentsOf: URL(fileURLWithPath: args[1]), encoding: .utf8)
    let scan = await Scanner.run(boards)
    let iso = ISO8601DateFormatter()
    let jobs: [[String: Any]] = scan.jobs.map { job in
      [
        "canonical": job.link.canonical, "company": job.company, "title": job.title,
        "link": job.link, "posting": job.posting, "req": job.req, "source": job.source,
        "location": job.location, "mode": job.mode, "session": job.session, "pay": job.pay,
        "details": job.details, "employerID": job.employerID ?? NSNull(),
        "opened": job.opened.map { iso.string(from: $0) } ?? NSNull(),
      ]
    }
    let out: [String: Any] = [
      "jobs": jobs, "failed": scan.failed.sorted(), "checked": scan.checked,
      "success": scan.success.count,
    ]
    let data = try JSONSerialization.data(
      withJSONObject: out, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
    try data.write(to: URL(fileURLWithPath: args[2]))
    print("swift: \(jobs.count) jobs, \(scan.failed.count) failed, \(scan.checked) checked")
  }
}
