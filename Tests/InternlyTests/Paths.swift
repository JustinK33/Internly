import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func applicationPaths() throws { try verifyPaths() }
#else
  @main enum PathRunner {
    static func main() throws {
      try verifyPaths()
      print("Path checks passed")
    }
  }
#endif

func labels(_ job: Job) -> [String] { job.steps.indices.map { job.label(at: $0) } }

func verifyPaths() throws {
  // Records saved before paths existed decode, and only get the steps they knew about.
  // JSON as an older version wrote it: every field except the path.
  var oldJob = Job(company: "Old", title: "Intern", stage: .rejected)
  oldJob.priorStage = .oa
  var fields = try JSONSerialization.jsonObject(with: JSONEncoder().encode(oldJob)) as! [String: Any]
  fields["path"] = nil
  var legacy = try JSONDecoder().decode(Job.self, from: JSONSerialization.data(withJSONObject: fields))
  precondition(legacy.path == nil && labels(legacy) == ["Applied", "OA received", "Rejected"])
  precondition(legacy.statusLabel == "OA received → Rejected" && !legacy.reachedInterview)
  precondition(Job(company: "A", title: "B", stage: .rejected).steps.map(\.stage) == [.rejected])
  precondition(Job(company: "A", title: "B", stage: .interview).steps.map(\.stage) == [.applied, .interview])
  precondition(Job(company: "A", title: "B").steps.isEmpty)
  let saved = try JSONDecoder().decode(Job.self, from: JSONEncoder().encode(legacy))
  precondition(saved == legacy)

  // Moving adds a step, going back cuts the path, leaving Rejected reopens it.
  var job = Job(company: "A", title: "B")
  job.move(.applied)
  job.move(.oa)
  job.move(.interview)
  job.addRound()
  job.addRound()
  precondition(labels(job) == ["Applied", "OA received", "Interview", "Interview 2", "Interview 3"])
  precondition(job.stage == .interview && job.round == 3 && job.statusLabel == "Interview 3")
  job.move(.final)
  job.move(.rejected)
  precondition(job.statusLabel == "Final round → Rejected" && job.reachedInterview)
  job.addRound()
  precondition(job.stage == .rejected && job.steps.last?.stage == .rejected)
  precondition(job.steps.filter { $0.stage == .interview }.count == 4)
  job.move(.oa)
  precondition(labels(job) == ["Applied", "OA received"] && job.stage == .oa)
  job.move(.applied)
  precondition(job.steps.map(\.stage) == [.applied])
  job.move(.pending)
  precondition(job.steps.isEmpty && job.stage == .pending && job.applied == nil)

  // Applied straight to interview has no OA, and the path is hand-editable.
  var direct = Job(company: "A", title: "B")
  direct.move(.applied)
  direct.move(.interview)
  precondition(direct.steps.map(\.stage) == [.applied, .interview])
  direct.setFollowUps([Step(stage: .rejected), Step(stage: .oa), Step(stage: .offer), Step(stage: .interview)])
  precondition(direct.steps.map(\.stage) == [.applied, .oa, .interview, .offer])
  precondition(direct.stage == .offer)
  direct.setFollowUps([Step(stage: .interview), Step(stage: .interview), Step(stage: .final)])
  precondition(labels(direct) == ["Applied", "Interview", "Interview 2", "Final round"])
  legacy.setFollowUps([Step(stage: .interview), Step(stage: .rejected)])
  precondition(legacy.statusLabel == "Interview → Rejected" && legacy.reachedInterview)

  // A pasted chain becomes a path, and a plain status still works.
  let rows = try Importer.jobs([
    ["Company", "Role", "Status"],
    ["A", "Intern", "Applied → OA → Interview → Interview 2 → Rejected"],
    ["B", "Intern", "Interview → Offer"],
    ["C", "Intern", "Interview"],
  ])
  precondition(labels(rows[0]) == ["Applied", "OA received", "Interview", "Interview 2", "Rejected"])
  precondition(rows[0].stage == .rejected && rows[0].statusLabel == "Interview 2 → Rejected")
  precondition(labels(rows[1]) == ["Applied", "Interview", "Offer"] && rows[1].stage == .offer)
  precondition(labels(rows[2]) == ["Applied", "Interview"])
  precondition(Stage.parse("Round 2") == .interview)

  // The scanner refreshing a listing must not drop the path.
  var library = Library()
  var tracked = rows[0]
  tracked.link = "https://example.com/jobs/1"
  _ = library.merge(tracked)
  let listing = Job(company: "A", title: "Intern", link: tracked.link, req: "1")
  _ = library.merge(listing)
  precondition(library.jobs.count == 1 && library.jobs[0].steps.count == 5)

  // The chart: one app of each kind, and a skipped column.
  func made(_ stages: [Stage]) -> Job {
    var j = Job(company: "A", title: "B")
    j.move(.applied)
    for s in stages { j.move(s) }
    return j
  }
  let graph = FlowGraph([
    made([]), made([.rejected]), made([.interview, .final, .offer]), made([.oa, .interview, .rejected]),
    made([.oa]), Job(company: "Not", title: "Applied"),
  ])
  precondition(graph.total == 5 && graph.columns == 6)
  func count(_ from: String, _ to: String) -> Int {
    graph.links.first { $0.from == from && $0.to == to }?.count ?? 0
  }
  // Every rejection, from any stage, goes to the one Rejected node.
  precondition(graph.nodes.filter { $0.kind == "rejected" }.count == 1)
  precondition(count("applications", "rejected") == 1 && count("interview", "rejected") == 1)
  precondition(graph.flow(through: "rejected") == 2)
  // No reply is In progress, never Rejected. A stage that is still going just ends there.
  precondition(count("applications", "progress") == 1 && graph.flow(through: "progress") == 1)
  precondition(graph.links.allSatisfy { $0.to != "progress" || $0.from == "applications" })
  precondition(count("applications", "interview") == 1 && count("applications", "oa") == 2)
  precondition(count("oa", "interview") == 1 && count("interview", "final") == 1)
  precondition(count("final", "offer") == 1)
  precondition(graph.flow(through: "oa") == 2 && graph.links.filter { $0.from == "oa" }.map(\.count) == [1])
  precondition(graph.nodes.filter { $0.isEnd }.map(\.column) == [5, 5])
  // Each application adds exactly one rejection link, so nothing is counted twice.
  let rejects = graph.links.filter { $0.to == "rejected" }.reduce(0) { $0 + $1.count }
  precondition(rejects == [made([.rejected]), made([.oa, .interview, .rejected])].count)
  // Every interview round is one Interview node, counted once per application.
  let rounds = FlowGraph([made([.interview, .interview, .interview, .final])])
  precondition(rounds.nodes.map(\.id) == ["applications", "interview", "final"])
  precondition(rounds.links.map(\.count) == [1, 1])
  let replied = FlowGraph(
    [made([]), made([.rejected]), made([.interview, .final, .offer]), made([.oa])],
    repliesOnly: true)
  precondition(replied.total == 3 && replied.all == 4)
  precondition(!replied.nodes.contains { $0.kind == "progress" })
  precondition(replied.nodes.first { $0.id == "applications" }?.label == "Replied")
  precondition(replied.flow(through: "applications") == 3)
}
