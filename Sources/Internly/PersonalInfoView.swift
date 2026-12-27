import SwiftUI

struct PersonalInfoView: View {
  @Bindable var store: Store
  @State private var editing: String?

  var body: some View {
    FieldsCard(store: store, title: "Contact", fields: ProfileField.contact, editing: $editing)
    FieldsCard(store: store, title: "Address", fields: ProfileField.address, editing: $editing)
    FieldsCard(
      store: store, title: "Work authorization", fields: ProfileField.authorization,
      note: "Never guessed. A blank answer stays blank on the application.", editing: $editing)
    FieldsCard(
      store: store, title: "Demographics (optional)", fields: ProfileField.demographics,
      note: "Only used to answer these questions on forms. Never used for scoring.",
      editing: $editing)
  }
}
