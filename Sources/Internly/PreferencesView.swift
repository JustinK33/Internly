import SwiftUI

struct PreferencesView: View {
  @Bindable var store: Store
  @State private var editing: String?

  var body: some View {
    let openings = store.db.openings
    Card(title: "Looking for") {
      Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 12) {
        picker("Role", \.role, Rules.categories.map(\.0))
        picker("Session", \.session, Set(openings.map(\.session)).sorted())
        picker("Work type", \.workType, ["Remote", "Hybrid", "Onsite"])
        picker("Location", \.location, Set(openings.map(\.location)).sorted())
      }
      Button("Show matching openings") {
        let wanted = store.profile.preferences
        store.go(.discover)
        store.filters = wanted
      }
    }
    FieldsCard(
      store: store, title: "Pay", fields: ProfileField.pay,
      note:
        "A posting's own pay range comes first. Auto fill never asks for less than your lowest.",
      editing: $editing)
    FieldsCard(
      store: store, title: "Availability", fields: ProfileField.availability, editing: $editing)
  }

  private func picker(
    _ label: String, _ key: WritableKeyPath<JobPreferences, String>, _ options: [String]
  ) -> some View {
    let current = store.profile.preferences[keyPath: key]
    let binding = Binding(
      get: { store.profile.preferences[keyPath: key] },
      set: { store.profile.preferences[keyPath: key] = $0 })
    return GridRow {
      Text(label).foregroundStyle(.secondary)
      Picker(label, selection: binding) {
        Text("Any").tag("")
        // A saved choice stays listed even when no opening has it today.
        ForEach(Set(options + [current]).subtracting([""]).sorted(), id: \.self) {
          Text($0).tag($0)
        }
      }.labelsHidden().frame(width: 240, alignment: .leading)
    }
  }
}
