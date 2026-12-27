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
extension NSImage {
  // A dark mark on a transparent background disappears into the dark theme.
  var isDark: Bool {
    guard let data = tiffRepresentation, let pixels = NSBitmapImageRep(data: data) else {
      return false
    }
    var light = 0.0, count = 0.0
    for x in 0..<pixels.pixelsWide {
      for y in 0..<pixels.pixelsHigh {
        guard let c = pixels.colorAt(x: x, y: y)?.usingColorSpace(.sRGB), c.alphaComponent > 0.5
        else { continue }
        light += 0.2126 * c.redComponent + 0.7152 * c.greenComponent + 0.0722 * c.blueComponent
        count += 1
      }
    }
    return count > 0 && light / count < 0.25
  }
}
struct Logo: View {
  var company: String
  var size: CGFloat = 32
  @State private var image: NSImage?
  var body: some View {
    Group {
      if let image {
        Image(nsImage: image).resizable().scaledToFit()
      } else {
        Text(company.prefix(1).uppercased()).font(.system(size: size * 0.55, weight: .bold))
      }
    }.frame(width: size, height: size).background(
      image?.isDark == true ? Color.white : Color.white.opacity(0.08)
    ).clipShape(
      RoundedRectangle(cornerRadius: size / 5)
    ).task(id: "\(company)\(LogoBoard.shared.version)") {
      // Only what the sweep has already saved: scrolling never goes to the network.
      let file = Logos.file(company)
      image = FileManager.default.fileExists(atPath: file.path) ? NSImage(contentsOf: file) : nil
    }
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
        .zoomTitleBar()
      Divider()
      Group {
        switch store.tab {
        case .overview, .analytics: Overview(store: store)
        case .discover: Discover(store: store)
        case .applications: Applications(store: store)
        case .profile: ProfileView(store: store)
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
            .transition(.opacity)
            .task(id: store.message) {
              try? await Task.sleep(for: .seconds(5))
              guard !Task.isCancelled else { return }
              withAnimation(.easeOut(duration: 0.4)) {
                store.message = ""
                store.undoJobs = []
              }
            }
        }
      }
      .animation(.easeInOut(duration: 0.3), value: store.message.isEmpty)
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
      .onChange(of: store.profile) { store.saveProfile() }
      .onAppear { store.start() }
  }
}
extension Store {
  func start() {
    guard !started else { return }
    started = true
    freshness.boards = db.lastScan
    sweepLogos()  // catches up companies that were added before logos were tracked
    Task {
      while !Task.isCancelled {
        cleanUp()
        // The service keeps its own schedule, so with it the app only takes what it finished.
        let handled = ServiceSettings.enabled ? await refreshFromService() : false
        if !handled && Date().timeIntervalSince(db.lastScan ?? .distantPast) >= 900 { await scan() }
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
