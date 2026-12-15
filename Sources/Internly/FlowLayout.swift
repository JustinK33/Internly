import CoreGraphics
import Foundation

// Positions for the Application paths chart. Pure geometry, so it can be tested without drawing.
// Top to bottom on the right: Rejected, then the stages stepping down and to the right, then
// In progress. Rejection ribbons rise to the one Rejected node, and the big In progress ribbon
// runs underneath the stages.
struct FlowLayout {
  struct Ribbon {
    var link: FlowGraph.Link
    var x0: CGFloat, y0: CGFloat, x1: CGFloat, y1: CGFloat, thickness: CGFloat
  }
  private(set) var frames = [String: CGRect]()
  private(set) var labels = [String: CGRect]()
  // Ribbon area under each label, in points squared. Zero means the label sits in clear space.
  private(set) var labelCover = [String: CGFloat]()
  private(set) var ribbons = [Ribbon]()
  private(set) var scale: CGFloat = 1
  // False when the stages could not be kept clear of the In progress ribbon, even when shrunk.
  private(set) var valid = true
  let size: CGSize

  static let barWidth: CGFloat = 14, labelRoom: CGFloat = 240, top: CGFloat = 8
  static let labelHeight: CGFloat = 28, minRibbon: CGFloat = 2.5, minNode: CGFloat = 8

  private init(size: CGSize) { self.size = size }

  init(_ graph: FlowGraph, size: CGSize) {
    // Leave room between Rejected and In progress for the stages and their labels.
    var attempt = (size.height - 2 * Self.top) * 0.78 / CGFloat(max(graph.total, 1))
    var layout = Self.build(graph, size, attempt)
    var tries = 0
    while !layout.valid && tries < 16 {
      attempt *= 0.88
      layout = Self.build(graph, size, attempt)
      tries += 1
    }
    self = layout
  }

  // The number and the name under it, as drawn.
  static func caption(_ node: FlowGraph.Node, _ graph: FlowGraph) -> (number: String, name: String) {
    let flow = graph.flow(through: node.id)
    let part = Double(flow) / Double(max(graph.total, 1))
    let share =
      node.column == 0
      ? "" : " · " + (part < 0.005 ? "<1%" : part.formatted(.percent.precision(.fractionLength(0))))
    return ("\(flow)", node.label + share)
  }

  // Height of the cubic ribbon edge between two points at a given x, with the control points
  // halfway across, the same curve the chart draws.
  static func edgeY(_ x0: CGFloat, _ y0: CGFloat, _ x1: CGFloat, _ y1: CGFloat, at x: CGFloat) -> CGFloat {
    let mid = (x0 + x1) / 2
    var previous = (x: x0, y: y0)
    for step in 1...100 {
      let u = CGFloat(step) / 100, v = 1 - u
      let px = v * v * v * x0 + 3 * v * v * u * mid + 3 * v * u * u * mid + u * u * u * x1
      let py = v * v * v * y0 + 3 * v * v * u * y0 + 3 * v * u * u * y1 + u * u * u * y1
      if px >= x {
        let span = px - previous.x
        return span <= 0 ? py : previous.y + (py - previous.y) * (x - previous.x) / span
      }
      previous = (px, py)
    }
    return y1
  }

  private static func build(_ graph: FlowGraph, _ size: CGSize, _ scale: CGFloat) -> FlowLayout {
    var layout = FlowLayout(size: size)
    layout.scale = scale
    guard let root = graph.nodes.first(where: { $0.id == "applications" }) else { return layout }
    let height = size.height - 2 * top, bottom = top + height
    func thickness(_ link: FlowGraph.Link) -> CGFloat { max(CGFloat(link.count) * scale, minRibbon) }
    func drawn(_ id: String) -> CGFloat {
      let into = graph.links.filter { $0.to == id }.reduce(0) { $0 + thickness($1) }
      let out = graph.links.filter { $0.from == id }.reduce(0) { $0 + thickness($1) }
      return max(CGFloat(graph.flow(through: id)) * scale, into, out, minNode)
    }
    let stages = graph.nodes.filter { !$0.isEnd }
    let rejected = graph.nodes.first { $0.kind == "rejected" }
    let progress = graph.nodes.first { $0.kind == "progress" }
    let span = stages.count > 0 ? (size.width - labelRoom - barWidth) / CGFloat(stages.count) : 0
    let endX = CGFloat(stages.count) * span
    func rejection(_ id: String) -> CGFloat {
      graph.links.first { $0.from == id && $0.to == "rejected" }.map(thickness) ?? 0
    }

    // Stage tops. The root sits a little under the top so its rejection ribbon rises gently, and
    // each stage starts just below the rejection share of the one before it.
    let rejectedHeight = rejected.map { drawn($0.id) } ?? 0
    let rootHeight = drawn(root.id)
    let rootTop = top + min(0.3 * rejectedHeight, max(0, height - rootHeight))
    var tops = [String: CGFloat]()
    var y = rootTop + rejection(root.id)
    for node in stages.dropFirst() {
      tops[node.id] = y
      y += max(26, rejection(node.id) + 12)
    }
    func frames(_ tops: [String: CGFloat]) -> [String: CGRect] {
      var all = [String: CGRect]()
      for (i, node) in stages.enumerated() {
        let t = i == 0 ? rootTop : tops[node.id]!
        all[node.id] = CGRect(x: CGFloat(i) * span, y: t, width: barWidth, height: drawn(node.id))
      }
      if let rejected { all[rejected.id] = CGRect(x: endX, y: top, width: barWidth, height: rejectedHeight) }
      if let progress {
        let h = drawn(progress.id)
        all[progress.id] = CGRect(x: endX, y: bottom - h, width: barWidth, height: h)
      }
      return all
    }
    // Where each ribbon leaves and enters: in the order of the nodes it connects to, so ribbons
    // never cross each other at a node.
    func slots(_ frames: [String: CGRect]) -> [Ribbon] {
      var fromY = [String: CGFloat](), toY = [String: CGFloat]()
      func key(_ l: FlowGraph.Link) -> String { l.from + ">" + l.to }
      for node in graph.nodes {
        let f = frames[node.id]!
        var offset: CGFloat = 0
        for l in graph.links.filter({ $0.from == node.id }).sorted(by: { frames[$0.to]!.midY < frames[$1.to]!.midY }) {
          fromY[key(l)] = f.minY + offset
          offset += thickness(l)
        }
        offset = 0
        for l in graph.links.filter({ $0.to == node.id }).sorted(by: { frames[$0.from]!.midY < frames[$1.from]!.midY }) {
          toY[key(l)] = f.minY + offset
          offset += thickness(l)
        }
      }
      return graph.links.map {
        Ribbon(
          link: $0, x0: frames[$0.from]!.maxX, y0: fromY[key($0)]!, x1: frames[$0.to]!.minX,
          y1: toY[key($0)]!, thickness: thickness($0))
      }
    }
    let index = Dictionary(uniqueKeysWithValues: stages.enumerated().map { ($1.id, $0) })

    // A ribbon that jumps over a stage has to pass below it. If one would run through a stage,
    // move its target and everything after it down until it clears.
    var placed = frames(tops)
    var ribbons = slots(placed)
    for _ in 0..<80 {
      var moved = false
      search: for r in ribbons {
        guard let a = index[r.link.from], let b = index[r.link.to], b - a > 1 else { continue }
        for m in stages[(a + 1)..<b] {
          let f = placed[m.id]!
          let edge = edgeY(r.x0, r.y0, r.x1, r.y1, at: f.midX)
          if edge < f.maxY + 6 {
            let push = f.maxY + 6 - edge + 1
            for later in stages[b...] { tops[later.id]! += push }
            moved = true
            break search
          }
        }
      }
      if !moved { break }
      placed = frames(tops)
      ribbons = slots(placed)
    }

    layout.frames = placed
    layout.ribbons = ribbons

    // Valid: everything inside the canvas, no two nodes touching, and every stage above the big
    // In progress ribbon that runs underneath.
    var ok = placed.values.allSatisfy { $0.minY >= top - 0.5 && $0.maxY <= bottom + 0.5 }
    let list = Array(placed.values)
    for i in list.indices { for j in list.indices where j > i && list[i].intersects(list[j]) { ok = false } }
    if let progress {
      for r in ribbons where r.link.to == progress.id {
        for m in stages.dropFirst() {
          let f = placed[m.id]!
          if f.midX > r.x0 && f.midX < r.x1 && edgeY(r.x0, r.y0, r.x1, r.y1, at: f.midX) < f.maxY + 4 { ok = false }
        }
      }
    }
    layout.valid = ok

    // Labels: for each node try spots around it and take the one that covers the fewest ribbon
    // pixels, never touching a node or another label, and staying as close to the node as it can.
    struct Profile { var xs: [CGFloat], ys: [CGFloat], thickness: CGFloat }
    let profiles = ribbons.map { r -> Profile in
      var xs = [CGFloat](), ys = [CGFloat]()
      let mid = (r.x0 + r.x1) / 2
      for step in 0...60 {
        let u = CGFloat(step) / 60, v = 1 - u
        xs.append(v * v * v * r.x0 + 3 * v * v * u * mid + 3 * v * u * u * mid + u * u * u * r.x1)
        ys.append(v * v * v * r.y0 + 3 * v * v * u * r.y0 + 3 * v * u * u * r.y1 + u * u * u * r.y1)
      }
      return Profile(xs: xs, ys: ys, thickness: r.thickness)
    }
    func covered(_ rect: CGRect) -> CGFloat {
      var area: CGFloat = 0
      for p in profiles {
        var x = max(rect.minX, p.xs.first!)
        while x <= min(rect.maxX, p.xs.last!) {
          var i = 1
          while i < p.xs.count - 1 && p.xs[i] < x { i += 1 }
          let t = (x - p.xs[i - 1]) / max(p.xs[i] - p.xs[i - 1], 0.001)
          let edge = p.ys[i - 1] + (p.ys[i] - p.ys[i - 1]) * t
          area += max(0, min(rect.maxY, edge + p.thickness) - max(rect.minY, edge)) * 4
          x += 4
        }
      }
      return area
    }
    var taken = [CGRect]()
    let order = graph.nodes.sorted { placed[$0.id]!.minY < placed[$1.id]!.minY }
    for node in order {
      let f = placed[node.id]!
      let words = caption(node, graph)
      let width = CGFloat(words.number.count * 12 + words.name.count * 7) + 30
      var best: (rect: CGRect, score: CGFloat)?
      for x in [f.maxX + 8, f.minX - 6, f.maxX + 40] {
        var y = f.minY - 100
        while y <= f.maxY + 100 {
          let rect = CGRect(x: x, y: y, width: width, height: labelHeight)
          y += 5
          if rect.minX < 0 || rect.maxX > size.width || rect.minY < top || rect.maxY > bottom { continue }
          if taken.contains(where: { $0.insetBy(dx: -4, dy: -4).intersects(rect) }) { continue }
          if placed.values.contains(where: { $0.insetBy(dx: -4, dy: -4).intersects(rect) }) { continue }
          let away = hypot(rect.midX - f.maxX, rect.midY - f.midY)
          let score = covered(rect) + away * 6
          if best == nil || score < best!.score { best = (rect, score) }
        }
      }
      var rect = best?.rect ?? CGRect(x: f.maxX + 8, y: f.midY - labelHeight / 2, width: width, height: labelHeight)
      rect.origin.y = min(max(rect.minY, top), bottom - labelHeight)
      taken.append(rect)
      layout.labels[node.id] = rect
      layout.labelCover[node.id] = covered(rect)
    }
    return layout
  }
}
