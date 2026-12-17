import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func serviceContract() throws { try verifyServiceContract() }
#else
  @main enum ServiceContractRunner {
    static func main() throws {
      try verifyServiceContract()
      print("Service contract checks passed")
    }
  }
#endif

// Decodes the sample the Python service's tests also check, into the real Job.
func verifyServiceContract() throws {
  let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
    .deletingLastPathComponent().deletingLastPathComponent()
  let sample = root.appending(path: "services/scraper/contract/jobs.sample.json")
  let items = try ServiceJobs.decode(Data(contentsOf: sample)).jobs
  let iso = ISO8601DateFormatter()
  precondition(items.count == 2)

  let job = items[0].job.job
  precondition(job.company == "Figma" && job.title == "Software Engineer Intern")
  precondition(job.session == "Summer 2027" && job.pay == "$55/hr" && job.mode == "Hybrid")
  precondition(job.source == "greenhouse:figma:Figma" && job.req == "5551234")
  precondition(job.employerID == "greenhouse-5551234")
  precondition(job.opened == iso.date(from: "2026-12-01T09:00:00Z"))
  precondition(job.seen == iso.date(from: "2026-12-16T18:30:00Z"))
  precondition(items[0].removedAt == nil)

  // Posting data never carries application state.
  precondition(job.stage == nil && job.applied == nil && job.path == nil && !job.hidden)

  // Missing optional and defaulted keys decode to Job's own defaults.
  let bare = items[1].job.job
  precondition(bare.company == "Zoox" && bare.link.isEmpty && bare.pay.isEmpty)
  precondition(bare.opened == nil && bare.employerID == nil)
  precondition(items[1].removedAt == iso.date(from: "2026-12-15T08:00:00Z"))
}
