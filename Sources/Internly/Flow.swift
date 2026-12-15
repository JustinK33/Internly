import Foundation

// Counts how applications moved through their paths, for the Application paths chart.
// Columns run left to right: Applications, OA, Interview, Interview 2 ..., Final round, then the
// ways a path can end. A path may skip columns, so Applied > Interview goes straight past OA.
// A step that does not move right of the one before it (a second OA, an interview after the final
// round) is left out of the chart.
struct FlowGraph {
  struct Node: Equatable {
    var id: String, label: String, column: Int, stage: Stage?
  }
  struct Link: Equatable {
    var from: String, to: String, count: Int
  }
  private(set) var nodes = [Node]()
  private(set) var links = [Link]()
  private(set) var total = 0
  var columns: Int { (nodes.map(\.column).max() ?? 0) + 1 }

  static let ends = ["offer", "progress", "noAnswer", "rejected"]
  private static let endLabels = [
    "offer": "Offer", "progress": "In progress", "noAnswer": "No answer", "rejected": "Rejected",
  ]

  init(_ jobs: [Job]) {
    let applications = jobs.filter { $0.stage != nil && $0.stage != .pending }
    total = applications.count
    let rounds = applications.map { $0.steps.filter { $0.stage == .interview }.count }.max() ?? 0
    let finalColumn = 2 + max(1, rounds)
    let endColumn = finalColumn + 1
    func column(_ id: String) -> Int {
      switch id {
      case "applications": return 0
      case "oa": return 1
      case "final": return finalColumn
      default: return Self.ends.contains(id) ? endColumn : 1 + (Int(id.dropFirst(9)) ?? 1)
      }
    }
    var counts = [[String]: Int]()
    var used = Set<String>()
    for job in applications {
      var route = ["applications"]
      var interviews = 0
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
        case .rejected: id = "rejected"
        }
        if column(id) > column(route.last!) { route.append(id) }
      }
      if !Self.ends.contains(route.last!) {
        route.append(route.count == 1 ? "noAnswer" : "progress")
      }
      for pair in zip(route, route.dropFirst()) { counts[[pair.0, pair.1], default: 0] += 1 }
      used.formUnion(route)
    }
    links = counts.map { Link(from: $0.key[0], to: $0.key[1], count: $0.value) }.sorted {
      (column($0.from), column($0.to), $0.from, $0.to) < (column($1.from), column($1.to), $1.from, $1.to)
    }
    func label(_ id: String) -> String {
      if let end = Self.endLabels[id] { return end }
      if id == "applications" { return "Applications" }
      if id == "oa" { return Stage.oa.rawValue }
      if id == "final" { return Stage.final.rawValue }
      let n = Int(id.dropFirst(9)) ?? 1
      return n > 1 ? "Interview \(n)" : "Interview"
    }
    func stage(_ id: String) -> Stage? {
      switch id {
      case "oa": return .oa
      case "final": return .final
      case "offer": return .offer
      case "rejected": return .rejected
      case "applications", "progress", "noAnswer": return nil
      default: return .interview
      }
    }
    nodes = used.map { Node(id: $0, label: label($0), column: column($0), stage: stage($0)) }
      .sorted {
        ($0.column, Self.ends.firstIndex(of: $0.id) ?? 0, $0.id)
          < ($1.column, Self.ends.firstIndex(of: $1.id) ?? 0, $1.id)
      }
  }

  func flow(through id: String) -> Int {
    max(
      links.filter { $0.to == id }.reduce(0) { $0 + $1.count },
      links.filter { $0.from == id }.reduce(0) { $0 + $1.count })
  }
}
