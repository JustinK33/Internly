import SwiftUI

// Sankey-style chart of the paths applications took. Layout lives here, counting in Flow.swift.
struct FlowChart: View {
  let apps: [Job]
  @AppStorage("pathsRepliesOnly") private var repliesOnly = false
  @AppStorage("pathsZoom") private var zoom = 2
  static let zooms = [0.6, 0.8, 1.0, 1.25, 1.5]

  var body: some View {
    let graph = FlowGraph(apps, repliesOnly: repliesOnly)
    let level = min(max(zoom, 0), Self.zooms.count - 1)
    VStack(alignment: .leading, spacing: 14) {
      HStack(spacing: 14) {
        Text("Application paths").font(.title2.bold())
        Spacer()
        Text(repliesOnly ? "\(graph.total) of \(graph.all) applications" : "\(graph.total) applications")
          .foregroundStyle(.secondary)
        Picker("", selection: $repliesOnly) {
          Text("All applications").tag(false)
          Text("Replies only").tag(true)
        }.pickerStyle(.segmented).labelsHidden().frame(width: 230)
        HStack(spacing: 4) {
          Button {
            zoom = max(level - 1, 0)
          } label: {
            Image(systemName: "minus")
          }.disabled(level == 0).help("Zoom out")
          Text("\(Int(Self.zooms[level] * 100))%").monospacedDigit().frame(width: 44)
          Button {
            zoom = min(level + 1, Self.zooms.count - 1)
          } label: {
            Image(systemName: "plus")
          }.disabled(level == Self.zooms.count - 1).help("Zoom in")
        }
      }
      if graph.links.isEmpty {
        Text("No applications yet.").foregroundStyle(.secondary)
      } else {
        Canvas { context, size in Self.draw(graph, &context, size) }
          .frame(height: 520 * Self.zooms[level])
      }
    }.box(20).frame(maxWidth: .infinity, alignment: .leading)
  }

  static func color(_ node: FlowGraph.Node) -> Color {
    switch node.kind {
    case "applications": Color(white: 0.72)
    case "progress": .cyan
    case "rejected": .red
    default: node.stage?.color ?? .gray
    }
  }

  // Positions come from FlowLayout. This only draws them.
  static func draw(_ graph: FlowGraph, _ context: inout GraphicsContext, _ size: CGSize) {
    let layout = FlowLayout(graph, size: size)
    let nodes = Dictionary(uniqueKeysWithValues: graph.nodes.map { ($0.id, $0) })
    // Big ribbons first, so thin ones stay visible on top.
    for r in layout.ribbons.sorted(by: { $0.link.count > $1.link.count }) {
      let mid = (r.x0 + r.x1) / 2
      var ribbon = Path()
      ribbon.move(to: CGPoint(x: r.x0, y: r.y0))
      ribbon.addCurve(
        to: CGPoint(x: r.x1, y: r.y1), control1: CGPoint(x: mid, y: r.y0),
        control2: CGPoint(x: mid, y: r.y1))
      ribbon.addLine(to: CGPoint(x: r.x1, y: r.y1 + r.thickness))
      ribbon.addCurve(
        to: CGPoint(x: r.x0, y: r.y0 + r.thickness),
        control1: CGPoint(x: mid, y: r.y1 + r.thickness),
        control2: CGPoint(x: mid, y: r.y0 + r.thickness))
      ribbon.closeSubpath()
      // The ribbon fades from where it came from to where it goes.
      let fade = GraphicsContext.Shading.linearGradient(
        Gradient(colors: [
          color(nodes[r.link.from]!).opacity(0.4), color(nodes[r.link.to]!).opacity(0.62),
        ]),
        startPoint: CGPoint(x: r.x0, y: 0), endPoint: CGPoint(x: r.x1, y: 0))
      context.fill(ribbon, with: fade)
    }
    for node in graph.nodes {
      let frame = layout.frames[node.id]!
      context.fill(Path(roundedRect: frame, cornerRadius: 3), with: .color(color(node)))
      let rect = layout.labels[node.id]!
      let words = FlowLayout.caption(node, graph)
      // A label that could not find clear space gets a backing so it stays readable.
      if layout.labelCover[node.id, default: 0] > 60 {
        context.fill(Path(roundedRect: rect, cornerRadius: 6), with: .color(Color.surface.opacity(0.85)))
      }
      let number = context.resolve(Text(words.number).font(.title3.bold()).foregroundColor(.white))
      let name = context.resolve(
        Text(words.name).font(.callout).foregroundColor(Color(white: 0.82)))
      let gap = number.measure(in: CGSize(width: 200, height: 40)).width
      context.draw(number, at: CGPoint(x: rect.minX + 8, y: rect.midY), anchor: .leading)
      context.draw(name, at: CGPoint(x: rect.minX + 8 + gap + 7, y: rect.midY + 1), anchor: .leading)
    }
  }
}
