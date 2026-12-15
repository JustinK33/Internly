import CoreGraphics
import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func flowLayout() { verifyFlowLayout() }
#else
  @main enum FlowLayoutRunner {
    static func main() {
      verifyFlowLayout()
      print("Flow layout checks passed")
    }
  }
#endif

private func made(_ stages: [Stage]) -> Job {
  var job = Job(company: "A", title: "B")
  job.move(.applied)
  for stage in stages { job.move(stage) }
  return job
}

private func check(_ jobs: [Job], _ size: CGSize, _ note: String) {
  let graph = FlowGraph(jobs)
  let layout = FlowLayout(graph, size: size)
  func fail(_ what: String) -> Never { fatalError("\(what) (\(note), \(Int(size.width))x\(Int(size.height)))") }
  if !layout.valid { fail("layout is not valid") }
  let canvas = CGRect(origin: .zero, size: size)
  let stages = graph.nodes.filter { !$0.isEnd }
  // Nodes stay in the canvas and never touch.
  for (id, f) in layout.frames where !canvas.contains(f) { fail("node \(id) leaves the canvas") }
  let nodes = Array(layout.frames)
  for i in nodes.indices { for j in nodes.indices where j > i && nodes[i].value.intersects(nodes[j].value) {
    fail("nodes \(nodes[i].key) and \(nodes[j].key) overlap")
  } }
  // Labels stay in the canvas and never touch each other or a node.
  let labels = Array(layout.labels)
  for (id, r) in labels {
    if !canvas.contains(r) { fail("label \(id) leaves the canvas") }
    if layout.frames.values.contains(where: { $0.intersects(r) }) { fail("label \(id) touches a node") }
  }
  for i in labels.indices { for j in labels.indices where j > i && labels[i].value.intersects(labels[j].value) {
    fail("labels \(labels[i].key) and \(labels[j].key) overlap")
  } }
  // One Rejected node, top right. Stages step down and to the right.
  if let rejected = layout.frames["rejected"] {
    for node in stages {
      let f = layout.frames[node.id]!
      if f.maxX > rejected.minX { fail("\(node.id) is not left of Rejected") }
      if f.minY < rejected.minY { fail("\(node.id) is above Rejected") }
    }
    // Rejection ribbons arrive in the order of where they start, so none cross.
    let into = layout.ribbons.filter { $0.link.to == "rejected" }
    let byStart = into.sorted { layout.frames[$0.link.from]!.midY < layout.frames[$1.link.from]!.midY }
    for (a, b) in zip(byStart, byStart.dropFirst()) where a.y1 > b.y1 { fail("rejection ribbons cross") }
    for r in into where r.y1 < rejected.minY - 0.5 || r.y1 + r.thickness > rejected.maxY + 0.5 {
      fail("a rejection ribbon misses the Rejected node")
    }
  }
  let steps = stages.dropFirst().map { layout.frames[$0.id]! }
  for (a, b) in zip(steps, steps.dropFirst()) where !(b.minX > a.minX && b.minY > a.minY) {
    fail("stages do not step down and right")
  }
  // A ribbon that jumps over a stage passes below it.
  let order = Dictionary(uniqueKeysWithValues: stages.enumerated().map { ($1.id, $0) })
  for r in layout.ribbons {
    guard let a = order[r.link.from], let b = order[r.link.to], b - a > 1 else { continue }
    for m in stages[(a + 1)..<b] {
      let f = layout.frames[m.id]!
      if FlowLayout.edgeY(r.x0, r.y0, r.x1, r.y1, at: f.midX) < f.maxY { fail("a ribbon runs through \(m.id)") }
    }
  }
}

func verifyFlowLayout() {
  let sizes = [CGSize(width: 1100, height: 520), CGSize(width: 1100, height: 312), CGSize(width: 1100, height: 780)]
  let small = [
    made([]), made([.rejected]), made([.interview, .final, .offer]), made([.oa, .interview, .rejected]),
    made([.oa]),
  ]
  var mixed = [Job]()
  let shapes: [([Stage], Int)] = [
    ([], 60), ([.rejected], 25), ([.oa], 5), ([.oa, .rejected], 4), ([.oa, .interview], 2),
    ([.interview, .rejected], 2), ([.oa, .interview, .interview, .final], 1),
    ([.interview, .interview, .interview, .final, .offer], 1),
    ([.oa, .interview, .interview, .interview, .final, .rejected], 1), ([.final], 1),
  ]
  for (stages, count) in shapes { for _ in 0..<count { mixed.append(made(stages)) } }
  // A repeatable spread of paths: any mix of stages, any number of rounds, some skipped.
  var seed: UInt64 = 7
  func next(_ n: Int) -> Int {
    seed = seed &* 6364136223846793005 &+ 1442695040888963407
    return Int((seed >> 33) % UInt64(n))
  }
  var random = [Job]()
  for _ in 0..<300 {
    var stages = [Stage]()
    if next(3) == 0 { stages.append(.oa) }
    for _ in 0..<next(5) { stages.append(.interview) }
    if next(4) == 0 { stages.append(.final) }
    if next(8) == 0 { stages.append(.offer) }
    if next(3) == 0 { stages.append(.rejected) }
    random.append(made(next(3) == 0 ? [] : stages))
  }
  for size in sizes {
    check(small, size, "small")
    check(mixed, size, "mixed")
    check(random, size, "random")
  }
  // No applications at all is fine.
  precondition(FlowLayout(FlowGraph([]), size: sizes[0]).frames.isEmpty)
}
