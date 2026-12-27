import SwiftUI

// The profile: what auto fill types for you, as pages with a sidebar.
struct ProfileView: View {
  @Bindable var store: Store

  var body: some View {
    HStack(alignment: .top, spacing: 24) {
      sidebar.frame(width: 230)
      ScrollView {
        VStack(alignment: .leading, spacing: 16) {
          Text(store.profilePage.rawValue).heading()
          switch store.profilePage {
          case .profile: ProfilePageView(store: store)
          case .personal: PersonalInfoView(store: store)
          case .preferences: PreferencesView(store: store)
          case .autofill: AutofillSettingsView(store: store)
          }
        }.frame(maxWidth: 780, alignment: .leading).padding(.bottom, 24)
      }.frame(maxWidth: 780)
    }.frame(maxWidth: .infinity, alignment: .top)
  }

  private var sidebar: some View {
    VStack(alignment: .leading, spacing: 10) {
      Text("My career hub").font(.headline)
      ForEach(ProfilePage.allCases, id: \.self) { page in
        let selected = store.profilePage == page
        Button {
          store.profilePage = page
        } label: {
          VStack(alignment: .leading, spacing: 3) {
            Text(page.rawValue).fontWeight(.semibold)
            Text(page.subtitle).font(.caption).foregroundStyle(.secondary)
          }.frame(maxWidth: .infinity, alignment: .leading).box(12)
            .overlay(
              RoundedRectangle(cornerRadius: 9).stroke(
                selected ? Color.accentColor : .clear, lineWidth: 2)
            ).contentShape(Rectangle())
        }.buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
      }
      strength.padding(.top, 8)
      Text("Saved on this Mac only.").font(.caption).foregroundStyle(.secondary)
    }
  }

  private var strength: some View {
    let strength = store.profile.strength
    return VStack(alignment: .leading, spacing: 8) {
      Text("Profile strength \(strength.percent)%").fontWeight(.semibold)
      ProgressView(value: Double(strength.percent), total: 100).labelsHidden()
        .accessibilityLabel("Profile strength")
      ForEach(strength.missing, id: \.label) { gap in
        Button(gap.label, systemImage: "plus.circle") { store.profilePage = gap.page }
          .buttonStyle(.plain).font(.callout).foregroundStyle(.secondary)
      }
    }.frame(maxWidth: .infinity, alignment: .leading).box(12)
  }
}

extension ProfilePage {
  var subtitle: String {
    switch self {
    case .profile: "Resume and experience"
    case .personal: "Contact and demographics"
    case .preferences: "Roles, pay and dates"
    case .autofill: "How forms get filled"
    }
  }
}
