import SwiftUI
import UserNotifications

extension Color {
  static let base = Color(white: 0.095), surface = Color(white: 0.133),
    rim = Color.white.opacity(0.11)
}
extension View {
  func box(_ padding: CGFloat = 16) -> some View {
    self.padding(padding).background(Color.surface, in: RoundedRectangle(cornerRadius: 9)).overlay(
      RoundedRectangle(cornerRadius: 9).stroke(Color.rim))
  }
  func heading() -> some View { self.font(.system(size: 30, weight: .bold)) }
}
extension Stage {
  var color: Color {
    switch self {
    case .pending: .gray
    case .applied: .purple
    case .oa: .blue
    case .interview: .yellow
    case .final: .orange
    case .offer: .green
    case .rejected: .red
    }
  }
}
struct Logo: View {
  var company: String
  var size: CGFloat = 32
  var body: some View {
    let domains = [
      "Ramp": "ramp.com", "Stripe": "stripe.com", "Figma": "figma.com", "Datadog": "datadoghq.com",
      "Notion": "notion.so", "Linear": "linear.app", "OpenAI": "openai.com",
      "Cloudflare": "cloudflare.com", "Google": "google.com", "Meta": "meta.com",
      "Microsoft": "microsoft.com", "Apple": "apple.com", "Amazon": "amazon.com",
      "Vercel": "vercel.com", "Airbnb": "airbnb.com", "Coinbase": "coinbase.com",
      "Discord": "discord.com", "Robinhood": "robinhood.com", "Duolingo": "duolingo.com",
      "Databricks": "databricks.com", "MongoDB": "mongodb.com",
    ]
    let url = domains[company].flatMap { URL(string: "https://" + $0 + "/favicon.ico") }
    AsyncImage(url: url) { phase in
      if let image = phase.image {
        image.resizable().scaledToFit()
      } else {
        Text(company.prefix(1).uppercased()).font(.system(size: size * 0.55, weight: .bold))
      }
    }.frame(width: size, height: size).background(Color.white.opacity(0.08)).clipShape(
      RoundedRectangle(cornerRadius: size / 5))
  }
}
@main struct InternlyApp: App {
  @State var store = Store()
  @AppStorage("background") var background = true
  var body: some Scene {
    Window("Internly", id: "main") {
      Root(store: store).preferredColorScheme(.dark).frame(minWidth: 1080, minHeight: 670)
        .onAppear {
          NSApp.setActivationPolicy(.regular)
          NSApp.activate(ignoringOtherApps: true)
        }
    }.windowStyle(.hiddenTitleBar).defaultSize(width: 1360, height: 860)
      .commands {
        CommandGroup(after: .newItem) {
          Button("New application") {
            store.panel = .edit(Job(company: "", title: "", stage: .applied, applied: Date()))
          }.keyboardShortcut("n")
          Button("Refresh openings") { Task { await store.scan() } }.keyboardShortcut("r")
        }
      }
    MenuBarExtra("Internly", systemImage: "square.3.layers.3d", isInserted: $background) {
      MenuContent(store: store)
    }
  }
}
struct MenuContent: View {
  let store: Store
  @Environment(\.openWindow) var open
  var body: some View {
    Button("Open Internly") {
      open(id: "main")
      NSApp.activate(ignoringOtherApps: true)
    }
    Button("Refresh openings") { Task { await store.scan() } }
    Button("Quit Internly") { NSApp.terminate(nil) }
  }
}
struct Root: View {
  @Bindable var store: Store
  @FocusState var focus: Bool
  var body: some View {
    VStack(spacing: 0) {
      HStack(spacing: 14) {
        HStack(spacing: 8) {
          if let url = Bundle.main.url(forResource: "Mark", withExtension: "png"),
            let mark = NSImage(contentsOf: url)
          {
            Image(nsImage: mark).resizable().frame(width: 26, height: 26).accessibilityHidden(true)
          } else {
            Image(systemName: "square.3.layers.3d")
          }
          Text("Internly")
        }.font(.system(size: 19, weight: .bold)).padding(.leading, 66)
        Spacer()
        ForEach(Tab.allCases, id: \.self) { tab in
          Button {
            store.go(tab)
          } label: {
            Text(tab.rawValue).fontWeight(tab == store.tab ? .semibold : .regular).padding(
              .horizontal, 12
            ).padding(.vertical, 7).background(
              tab == store.tab ? Color.rim : .clear, in: RoundedRectangle(cornerRadius: 6))
          }.headerControl()
        }
        Spacer()
        HStack {
          Image(systemName: "magnifyingglass")
          TextField("Search Internly", text: $store.search).focused($focus).textFieldStyle(.plain)
            .frame(width: 130)
        }.box(7).headerControl()
        Button {
          store.panel = .review
        } label: {
          Image(systemName: store.db.review.isEmpty ? "bell" : "bell.badge")
        }.headerControl().help("Review mail updates")
        Button {
          store.panel = .settings
        } label: {
          Image(systemName: "gearshape")
        }.headerControl().help("Settings").keyboardShortcut(",")
        Button("") { focus = true }.keyboardShortcut("f").frame(width: 0).opacity(0)
      }.buttonStyle(.plain).font(.system(size: 14)).padding(.horizontal, 20).frame(height: 58)
        .fullScreenTitleBar()
      Divider()
      Group {
        switch store.tab {
        case .overview, .analytics: Overview(store: store)
        case .discover: Discover(store: store)
        case .applications: Applications(store: store)
        }
      }.padding(24).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }.background(Color.base).ignoresSafeArea(.container, edges: .top)
      .overlay(alignment: .bottom) {
        if !store.message.isEmpty {
          HStack(spacing: 16) {
            Text(store.message)
            if !store.undoJobs.isEmpty { Button("Undo") { store.undo() } }
            Button {
              store.message = ""
            } label: {
              Image(systemName: "xmark")
            }
          }.box(12).shadow(radius: 10).padding()
        }
      }
      .sheet(item: $store.panel) { panel in
        Group {
          switch panel {
          case .settings: Preferences(store: store)
          case .review: Review(store: store)
          case .edit(let j): Editor(store: store, job: j)
          }
        }.preferredColorScheme(.dark)
      }
      .alert(
        "Internly",
        isPresented: Binding(get: { !store.error.isEmpty }, set: { if !$0 { store.error = "" } })
      ) {
        Button("OK") { store.error = "" }
      } message: {
        Text(store.error)
      }
      .onAppear { store.start() }
  }
}
extension Store {
  func start() {
    guard !started else { return }
    started = true
    Task {
      while !Task.isCancelled {
        if Date().timeIntervalSince(db.lastScan ?? .distantPast) >= 900 { await scan() }
        if UserDefaults.standard.bool(forKey: "mail")
          && Date().timeIntervalSince(db.synced ?? .distantPast) >= 600
        {
          await sync()
        }
        try? await Task.sleep(for: .seconds(60))
      }
    }
  }
}
