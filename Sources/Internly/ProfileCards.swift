import SwiftUI

// The pieces every profile page is made of.
struct Card<Content: View>: View {
  var title: String
  var button: String?  // the header button's name, "Add" or "Edit"
  var action: () -> Void = {}
  @ViewBuilder var content: Content

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack {
        Text(title).font(.title3.bold()).accessibilityAddTraits(.isHeader)
        Spacer()
        if let button {
          Button(button, systemImage: button == "Add" ? "plus" : "pencil", action: action)
            .accessibilityLabel(button + " " + title.lowercased())
        }
      }
      content
    }.frame(maxWidth: .infinity, alignment: .leading).box(20)
  }
}

// Lays children out in rows, wrapping like words in a paragraph.
struct WrapLayout: Layout {
  var spacing: CGFloat = 8

  private func rows(_ width: CGFloat, _ subviews: Subviews) -> [(CGPoint, CGSize)] {
    var frames = [(CGPoint, CGSize)]()
    var x: CGFloat = 0
    var y: CGFloat = 0
    var line: CGFloat = 0
    for view in subviews {
      let size = view.sizeThatFits(ProposedViewSize(width: width, height: nil))
      if x > 0 && x + size.width > width {
        x = 0
        y += line + spacing
        line = 0
      }
      frames.append((CGPoint(x: x, y: y), size))
      x += size.width + spacing
      line = max(line, size.height)
    }
    return frames
  }

  func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
    let width = proposal.width ?? 600
    let height = rows(width, subviews).map { $0.0.y + $0.1.height }.max() ?? 0
    return CGSize(width: width, height: height)
  }

  func placeSubviews(
    in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()
  ) {
    for (view, frame) in zip(subviews, rows(bounds.width, subviews)) {
      view.place(
        at: CGPoint(x: bounds.minX + frame.0.x, y: bounds.minY + frame.0.y),
        proposal: ProposedViewSize(frame.1))
    }
  }
}

struct Chip: View {
  var text: String
  var body: some View {
    Text(text).font(.callout).padding(.horizontal, 10).padding(.vertical, 5)
      .background(Color.rim, in: Capsule())
  }
}

// A card of named fields, read as a grid and edited in place on a copy until you save.
struct FieldsCard: View {
  @Bindable var store: Store
  var title: String
  var fields: [ProfileField]
  var note = ""
  @Binding var editing: String?  // only one card is edited at a time
  @State private var draft = [String: String]()

  var body: some View {
    let open = editing == title
    Card(
      title: title, button: open ? nil : "Edit",
      action: {
        draft = store.profile.fields
        editing = title
      }
    ) {
      LazyVGrid(
        columns: [
          GridItem(.flexible(), alignment: .topLeading),
          GridItem(.flexible(), alignment: .topLeading),
        ],
        alignment: .leading, spacing: 16
      ) {
        ForEach(fields) { field in
          VStack(alignment: .leading, spacing: 4) {
            Text(field.label).font(.callout).foregroundStyle(.secondary)
            if !open {
              let value = store.profile.fields[field.id] ?? ""
              Text(value.isEmpty ? "Not set" : value)
                .foregroundStyle(value.isEmpty ? .tertiary : .primary).textSelection(.enabled)
            } else if field.choices.isEmpty {
              TextField(field.label, text: binding(field.id)).labelsHidden()
                .textFieldStyle(.roundedBorder)
            } else {
              Picker(field.label, selection: binding(field.id)) {
                Text("Not set").tag("")
                ForEach(field.choices, id: \.self) { Text($0).tag($0) }
              }.labelsHidden()
            }
          }
        }
      }
      if !note.isEmpty { Text(note).font(.caption).foregroundStyle(.secondary) }
      if open {
        HStack {
          Spacer()
          Button("Cancel") { editing = nil }.keyboardShortcut(.cancelAction)
          Button("Save") {
            for field in fields {
              store.profile.fields[field.id] = draft[field.id]?.clean ?? ""
            }
            editing = nil
          }.keyboardShortcut(.defaultAction)
        }
      }
    }
  }

  private func binding(_ key: String) -> Binding<String> {
    Binding(get: { draft[key] ?? "" }, set: { draft[key] = $0 })
  }
}
