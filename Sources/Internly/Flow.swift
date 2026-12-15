import Foundation

// Counts how applications moved through their paths, for the Application paths chart.
// Stages sit in fixed columns: Applications, OA, Interview, Interview 2 ..., Final round, Offer.
// A path may skip stages (Applied > Interview skips OA). Every rejection, whatever stage it came
// from, goes to the one Rejected node. An application with no step after Applied has had no
// reply yet and goes to In progress. One that reached a stage and is still going simply ends there.
// A step that does not move right of the one before it (a second OA, an interview after the
// final round) is left out.
struct FlowGraph {
  struct Node: Equatable {
    // Stages use "applications", "oa", "interview1", "final", "offer". Ends are "rejected" and "progress".
    var id: String, label: String, column: Int, stage: Stage?, kind: String
    var isEnd: Bool { kind == "rejected" || kind == "progress" }
  }
  struct Link: Equatable {
    var from: String, to: String, count: Int
  }
  private(set) var nodes = [Node]()
  private(set) var links = [Link]()
  private(set) var total = 0
  // Applications counted before `repliesOnly` leaves out the ones that never got a reply.
  private(set) var all = 0
  var columns: Int { (nodes.map(\.column).max() ?? 0) + 1 }

  init(_ jobs: [Job], repliesOnly: Bool = false) {
    let tracked = jobs.filter { $0.stage != nil && $0.stage != .pending }
    all = tracked.count
    let applications =
      repliesOnly
      ? tracked.filter { $0.steps.contains { $0.stage != .applied && $0.stage != .pending } }
      : tracked
    total = applications.count
    let rounds = applications.map { $0.steps.filter { $0.stage == .interview }.count }.max() ?? 0
    let finalColumn = 2 + max(1, rounds)
    func column(_ id: String) -> Int {
      switch id {
      case "applications": return 0
      case "oa": return 1
      case "final": return finalColumn
      case "offer": return finalColumn + 1
      default: return 1 + (Int(id.dropFirst(9)) ?? 1)
      }
    }
    var counts = [[String]: Int]()
    var used = Set<String>()
    for job in applications {
      var route = ["applications"]
      var interviews = 0
      var rejected = false
      for step in job.steps {
        let id: String
        switch step.stage {
        case .pending, .applied: continue
        case .oa: id = "oa"
        case .interview:
          interviews += 1
          id = "interview\(interviews)"
        case .final: id = "final"
        case .offer: id = "offer"
        case .rejected: rejected = true
          id = ""
        }
        if rejected { break }
        if column(id) > column(route.last!) { route.append(id) }
      }
      if rejected {
        route.append("rejected")
      } else if route.count == 1 {
        route.append("progress")
      }
      for pair in zip(route, route.dropFirst()) { counts[[pair.0, pair.1], default: 0] += 1 }
      used.formUnion(route)
    }
    let lastStage = used.filter { $0 != "rejected" && $0 != "progress" }.map(column).max() ?? 0
    func place(_ id: String) -> Int {
      id == "rejected" || id == "progress" ? lastStage + 1 : column(id)
    }
    links = counts.map { Link(from: $0.key[0], to: $0.key[1], count: $0.value) }.sorted {
      (place($0.from), place($0.to), $0.from, $0.to) < (place($1.from), place($1.to), $1.from, $1.to)
    }
    func node(_ id: String) -> Node {
      switch id {
      case "applications":
        return Node(id: id, label: repliesOnly ? "Replied" : "Applications", column: 0, stage: nil, kind: id)
      case "oa": return Node(id: id, label: Stage.oa.rawValue, column: 1, stage: .oa, kind: id)
      case "final":
        return Node(id: id, label: Stage.final.rawValue, column: finalColumn, stage: .final, kind: id)
      case "offer":
        return Node(id: id, label: Stage.offer.rawValue, column: finalColumn + 1, stage: .offer, kind: id)
      case "rejected":
        return Node(id: id, label: "Rejected", column: lastStage + 1, stage: .rejected, kind: id)
      case "progress":
        return Node(id: id, label: "In progress", column: lastStage + 1, stage: nil, kind: id)
      default:
        let n = Int(id.dropFirst(9)) ?? 1
        return Node(id: id, label: n > 1 ? "Interview \(n)" : "Interview", column: column(id), stage: .interview, kind: "interview")
      }
    }
    nodes = used.map(node).sorted { ($0.column, $0.isEnd ? $0.kind : "", $0.id) < ($1.column, $1.isEnd ? $1.kind : "", $1.id) }
  }

  func flow(through id: String) -> Int {
    max(
      links.filter { $0.to == id }.reduce(0) { $0 + $1.count },
      links.filter { $0.from == id }.reduce(0) { $0 + $1.count })
  }
}
