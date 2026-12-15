import AppKit

// Render each scale independently so the arrow stays crisp in the Dock and Finder.
func render(_ pixels: Int, tile: Bool) throws -> Data {
  let bitmap = NSBitmapImageRep(
    bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
    bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
    colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
  NSGraphicsContext.saveGraphicsState()
  defer { NSGraphicsContext.restoreGraphicsState() }
  let context = NSGraphicsContext(bitmapImageRep: bitmap)!
  NSGraphicsContext.current = context
  let scale = CGFloat(pixels) / (tile ? 1024 : 720)
  context.cgContext.scaleBy(x: scale, y: scale)
  if tile {
    let frame = NSRect(x: 100, y: 100, width: 824, height: 824)
    let path = NSBezierPath(roundedRect: frame, xRadius: 188, yRadius: 188)
    NSGradient(starting: NSColor(white: 0.21, alpha: 1), ending: NSColor(white: 0.065, alpha: 1))!
      .draw(in: path, angle: -90)
    NSColor(white: 0.36, alpha: 0.65).setStroke()
    path.lineWidth = 5
    path.stroke()
  } else {
    context.cgContext.translateBy(x: -152, y: -152)
  }
  func color(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat) -> NSColor {
    NSColor(srgbRed: r / 255, green: g / 255, blue: b / 255, alpha: 1)
  }
  for (index, tint) in [color(41, 157, 107), color(98, 233, 166), NSColor.white].enumerated() {
    let y = CGFloat(363 + 148 * index)
    let layer = NSBezierPath()
    layer.move(to: NSPoint(x: 512, y: y + 149))
    layer.line(to: NSPoint(x: 788, y: y))
    layer.line(to: NSPoint(x: 512, y: y - 149))
    layer.line(to: NSPoint(x: 236, y: y))
    layer.close()
    layer.lineJoinStyle = .round
    layer.lineWidth = 55
    tint.setFill()
    tint.setStroke()
    layer.fill()
    layer.stroke()
  }
  let arrow = NSBezierPath()
  arrow.move(to: NSPoint(x: 424, y: 612))
  arrow.line(to: NSPoint(x: 590, y: 702))
  arrow.move(to: NSPoint(x: 475, y: 710))
  arrow.line(to: NSPoint(x: 590, y: 702))
  arrow.line(to: NSPoint(x: 596, y: 619))
  arrow.lineCapStyle = .round
  arrow.lineJoinStyle = .round
  arrow.lineWidth = 39
  color(25, 37, 33).setStroke()
  arrow.stroke()
  context.flushGraphics()
  return bitmap.representation(using: .png, properties: [:])!
}
let folder = URL(fileURLWithPath: CommandLine.arguments[1])
for size in [16, 32, 128, 256, 512] {
  for factor in [1, 2] {
    let name = "icon_\(size)x\(size)" + (factor == 2 ? "@2x" : "") + ".png"
    try render(size * factor, tile: true).write(to: folder.appendingPathComponent(name))
  }
}
try render(144, tile: false).write(to: URL(fileURLWithPath: CommandLine.arguments[2]))
