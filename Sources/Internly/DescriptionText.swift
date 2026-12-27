import SwiftUI

// A job description drawn with its shape: "## " is a heading and "• " a list item.
struct DescriptionText: View {
  enum Block: Equatable {
    case heading(String)
    case bullet(String)
    case paragraph(String)
  }
  var text: String

  static func blocks(_ text: String) -> [Block] {
    text.components(separatedBy: .newlines).map(\.clean).filter { !$0.isEmpty }.map { line in
      if line.hasPrefix("## ") { return .heading(String(line.dropFirst(3))) }
      if let mark = ["• ", "- ", "* ", "· "].first(where: line.hasPrefix) {
        return .bullet(String(line.dropFirst(mark.count)))
      }
      // Feeds without markup still title their lists "Requirements:".
      if line.hasSuffix(":") && line.count < 60 { return .heading(line) }
      return .paragraph(line)
    }
  }

  var body: some View {
    let blocks = Self.blocks(text)
    VStack(alignment: .leading, spacing: 10) {
      ForEach(blocks.indices, id: \.self) { i in
        switch blocks[i] {
        case .heading(let line):
          Text(line).font(.headline).padding(.top, i == 0 ? 0 : 10)
            .accessibilityAddTraits(.isHeader)
        case .bullet(let line):
          HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text("•").accessibilityHidden(true)
            Text(line).lineSpacing(4).fixedSize(horizontal: false, vertical: true)
          }.padding(.leading, 8)
        case .paragraph(let line):
          Text(line).lineSpacing(4).fixedSize(horizontal: false, vertical: true)
        }
      }
    }.textSelection(.enabled).frame(maxWidth: 720, alignment: .leading)
  }
}
