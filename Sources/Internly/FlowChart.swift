import SwiftUI

// Sankey-style chart of the paths applications took. Layout lives here, counting in Flow.swift.
struct FlowChart: View {
  let apps: [Job]
  var body: some View {
    let graph = FlowGraph(apps)
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Application paths").font(.title2.bold())
        Spacer()
        Text("\(graph.total) applications").foregroundStyle(.secondary)
      }
      if graph.links.isEmpty {
        Text("No applications yet.").foregroundStyle(.secondary)
      } else {
        Canvas { context, size in Self.draw(graph, &context, size) }.frame(height: 340)
      }
    }.box(20).frame(maxWidth: .infinity, alignment: .leading)
  }

  static func color(_ node: FlowGraph.Node) -> Color {
    switch node.id {
    case "noAnswer": .gray
    case "progress": .cyan
    case "applications": Stage.applied.color
    default: node.stage?.color ?? .gray
    }
  }

  static func draw(_ graph: FlowGraph, _ context: inout GraphicsContext, _ size: CGSize) {
    let barWidth: CGFloat = 14, gap: CGFloat = 10, labelRoom: CGFloat = 130
    let top: CGFloat = 8, height = size.height - top - 8
    let busiest = Dictionary(grouping: graph.nodes, by: \.column).values.map { nodes in
      nodes.reduce(0) { $0 + graph.flow(through: $1.id) } + 0
    }.max() ?? 1
    let tallest = Dictionary(grouping: graph.nodes, by: \.column).values.map(\.count).max() ?? 1
    let scale = (height - CGFloat(tallest - 1) * gap) / CGFloat(max(busiest, 1))
    let span = (size.width - labelRoom - barWidth) / CGFloat(max(graph.columns - 1, 1))
    var frames = [String: CGRect]()
    for (_, nodes) in Dictionary(grouping: graph.nodes, by: \.column) {
      var y = top
      for node in nodes {
        let h = CGFloat(graph.flow(through: node.id)) * scale
        frames[node.id] = CGRect(
          x: CGFloat(node.column) * span, y: y, width: barWidth, height: max(h, 2))
        y += max(h, 2) + gap
      }
    }
    let order = Dictionary(uniqueKeysWithValues: graph.nodes.enumerated().map { ($1.id, $0) })
    var outgoing = [String: CGFloat](), incoming = [String: CGFloat]()
    // Stack ribbons by where they go, so they cross as little as possible.
    for link in graph.links.sorted(by: { (order[$0.to]!, order[$0.from]!) < (order[$1.to]!, order[$1.from]!) }) {
      let a = frames[link.from]!, b = frames[link.to]!
      let thickness = CGFloat(link.count) * scale
      let y0 = a.minY + outgoing[link.from, default: 0]
      let y1 = b.minY + incoming[link.to, default: 0]
      outgoing[link.from, default: 0] += thickness
      incoming[link.to, default: 0] += thickness
      let x0 = a.maxX, x1 = b.minX, mid = (x0 + x1) / 2
      var ribbon = Path()
      ribbon.move(to: CGPoint(x: x0, y: y0))
      ribbon.addCurve(to: CGPoint(x: x1, y: y1), control1: CGPoint(x: mid, y: y0), control2: CGPoint(x: mid, y: y1))
      ribbon.addLine(to: CGPoint(x: x1, y: y1 + thickness))
      ribbon.addCurve(
        to: CGPoint(x: x0, y: y0 + thickness), control1: CGPoint(x: mid, y: y1 + thickness),
        control2: CGPoint(x: mid, y: y0 + thickness))
      ribbon.closeSubpath()
      let node = graph.nodes.first { $0.id == link.to }!
      context.fill(ribbon, with: .color(color(node).opacity(0.38)))
      context.stroke(ribbon, with: .color(color(node).opacity(0.38)), lineWidth: 0.6)
    }
    for node in graph.nodes {
      let frame = frames[node.id]!
      context.fill(Path(roundedRect: frame, cornerRadius: 3), with: .color(color(node)))
      let text = context.resolve(
        Text("\(node.label): \(graph.flow(through: node.id))").font(.callout.weight(.medium))
          .foregroundColor(.white))
      let box = text.measure(in: CGSize(width: 200, height: 40))
      // End labels sit beside their bar. The others go just under theirs, on a backing, so the
      // ribbons behind do not make them hard to read.
      let last = node.column == graph.columns - 1
      let origin =
        last
        ? CGPoint(x: frame.maxX + 8, y: frame.midY - box.height / 2)
        : CGPoint(x: frame.minX, y: frame.maxY + 6)
      if !last {
        context.fill(
          Path(
            roundedRect: CGRect(
              x: origin.x - 5, y: origin.y - 2, width: box.width + 10, height: box.height + 4),
            cornerRadius: 5), with: .color(Color.surface.opacity(0.88)))
      }
      context.draw(text, at: origin, anchor: .topLeading)
    }
  }
}
