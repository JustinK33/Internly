import SwiftUI

// One editor for every list on the profile: experience, education, projects and the rest.
struct SheetField<Item> {
  var label: String
  var key: WritableKeyPath<Item, String>
  var prompt = ""
  var long = false

  init(
    _ label: String, _ key: WritableKeyPath<Item, String>, _ prompt: String = "", long: Bool = false
  ) {
    self.label = label
    self.key = key
    self.prompt = prompt
    self.long = long
  }
}

struct ItemSheet<Item>: View {
  var title: String
  @State var item: Item
  var fields: [SheetField<Item>]
  var save: (Item) -> Void
  @Environment(\.dismiss) private var dismiss

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      Text(title).font(.title2.bold())
      ForEach(fields.indices, id: \.self) { i in
        let field = fields[i]
        let text = Binding(
          get: { item[keyPath: field.key] }, set: { item[keyPath: field.key] = $0 })
        VStack(alignment: .leading, spacing: 4) {
          Text(field.label).font(.callout).foregroundStyle(.secondary)
          if field.long {
            TextEditor(text: text).font(.body).frame(height: 120).scrollContentBackground(.hidden)
              .padding(6).background(Color.surface, in: RoundedRectangle(cornerRadius: 6))
              .accessibilityLabel(field.label)
          } else {
            TextField(field.label, text: text, prompt: Text(field.prompt)).labelsHidden()
              .textFieldStyle(.roundedBorder)
          }
        }
      }
      HStack {
        Spacer()
        Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
        Button("Save") {
          save(item)
          dismiss()
        }.keyboardShortcut(.defaultAction).disabled(item[keyPath: fields[0].key].clean.isEmpty)
      }
    }.padding(24).frame(width: 520).preferredColorScheme(.dark)
  }
}

struct SheetRequest: Identifiable {
  let id = UUID()
  var view: AnyView
  init(_ view: some View) { self.view = AnyView(view) }
}

extension Array where Element: Identifiable {
  // Replaces the item with the same id, or adds it at the end.
  mutating func upsert(_ item: Element) {
    if let i = firstIndex(where: { $0.id == item.id }) { self[i] = item } else { append(item) }
  }
}
