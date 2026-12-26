import SwiftUI
import UserNotifications

struct Preferences: View {
  @Bindable var store: Store
  @Environment(\.dismiss) var dismiss
  @AppStorage("mail") var mail = false
  @AppStorage("account") var account = ""
  @AppStorage("alerts") var alerts = false
  @AppStorage("background") var background = true
  @AppStorage("service") var service = true
  @AppStorage("serviceURL") var serviceURL = ""
  var serviceStatus: String {
    guard service else { return "Off. Internly checks the boards itself." }
    if !serviceURL.clean.isEmpty { return externalStatus }
    switch store.service.state {
    case .running: return "Running."
    case .starting: return "Starting."
    case .stopped: return "Not started yet."
    case .failed(let why): return why + " Internly checks the boards itself instead."
    }
  }
  @State var externalStatus = "Checking."
  func checkService() async {
    guard service else { return }
    if serviceURL.clean.isEmpty { return await store.service.start() }
    guard let client = ServiceSettings.client(serviceURL) else {
      return externalStatus = "Use an address on this Mac, like \(ServiceSettings.exampleURL)."
    }
    do {
      externalStatus = "Running, version \(try await client.health())."
      await store.syncBoards(with: client)
    } catch { externalStatus = "Not running. Internly checks the boards itself instead." }
  }
  var body: some View {
    VStack {
      HStack {
        Text("Settings").font(.title.bold())
        Spacer()
        Button("Done") {
          store.save()
          dismiss()
        }.keyboardShortcut(.defaultAction)
      }
      Form {
        Section("Background") {
          Toggle("Keep Internly in the menu bar", isOn: $background)
          Toggle("Notify me for each new opening", isOn: $alerts).onChange(of: alerts) { _, on in
            if on {
              Task {
                alerts =
                  (try? await UNUserNotificationCenter.current().requestAuthorization(options: [
                    .alert, .sound,
                  ])) ?? false
              }
            }
          }
          Text(
            "Checks every 15 minutes while Internly is running and your Mac is awake. The first scan is silent."
          ).foregroundStyle(.secondary)
        }
        Section("Gmail via Apple Mail") {
          Text(
            "Use the account name shown in Mail. Only message subjects, IDs and dates are read from All Mail or Inbox. Matches stay on this Mac."
          ).foregroundStyle(.secondary)
          TextField("Mail account name", text: $account).onChange(of: account) { _, _ in
            mail = false
            store.db.synced = nil
          }
          Toggle("Sync every 10 minutes", isOn: $mail).disabled(account.clean.isEmpty)
          HStack {
            Button("Sync now") { Task { await store.sync() } }
            Button("Scan history") { Task { await store.sync(history: true) } }
            if store.syncing { ProgressView().controlSize(.small) }
          }.disabled(account.clean.isEmpty || store.syncing)
          if let d = store.db.synced { Text("Last sync \(d.formatted())") }
        }
        Section("Scraper service") {
          Toggle("Use the scraper service", isOn: $service)
          Text(
            "A helper that runs on this Mac and checks the employer boards for Internly. It remembers when each opening first appeared. When it is off or not running, Internly checks the boards itself."
          ).foregroundStyle(.secondary)
          Text(serviceStatus).font(.caption)
          if store.freshness.label(now: .now) != nil {
            Text(store.freshness.detail(now: .now)).font(.caption).foregroundStyle(.secondary)
          }
          if service {
            Button("Restart service") { Task { await store.service.restart() } }
              .disabled(!serviceURL.clean.isEmpty)
            DisclosureGroup("Advanced: use a service you started yourself") {
              TextField("Address", text: $serviceURL, prompt: Text(ServiceSettings.exampleURL))
                .font(.body.monospaced())
            }
          }
        }
        Section("Company logos") {
          Text(
            "Internly looks for the logo of every company that has none after you add or import applications. Names go to Clearbit, domains go to Google and the company's own website."
          ).foregroundStyle(.secondary)
          Text(
            "\(store.logosMissing) waiting · \(store.logosNotFound) not found"
          ).font(.caption)
          HStack {
            Button("Find missing logos") { store.sweepLogos() }.disabled(store.logosMissing == 0)
            Button("Retry not found") { store.retryLogos() }.disabled(store.logosNotFound == 0)
          }
        }
        Section("Public employer boards") {
          Text("One board per line. Use greenhouse, ashby or lever. Example: lever:zoox:Zoox.")
            .foregroundStyle(.secondary)
          TextEditor(text: $store.db.boards).font(.body.monospaced()).frame(height: 125)
          Text(store.db.lastReport).font(.caption).textSelection(.enabled)
          HStack {
            Button("Save and refresh") {
              store.save()
              Task {
                if ServiceSettings.enabled, !(await store.sendBoards()) { return }
                await store.scan()
              }
            }.disabled(store.scanning)
            Button("Restore dismissed (\(store.db.jobs.filter(\.hidden).count))") {
              for i in store.db.jobs.indices { store.db.jobs[i].hidden = false }
              store.save()
            }
          }
        }
      }.formStyle(.grouped)
    }.padding().frame(width: 600, height: 680).onDisappear { store.save() }
      .task(id: service ? serviceURL : "") { await checkService() }
      .onChange(of: service) { _, on in if !on { Task { await store.service.stop() } } }
  }
}
struct Review: View {
  @Bindable var store: Store
  @Environment(\.dismiss) var dismiss
  var body: some View {
    VStack {
      HStack {
        Text("Review mail updates").font(.title2.bold())
        Spacer()
        Button("Done") { dismiss() }
      }
      if store.db.review.isEmpty {
        ContentUnavailableView(
          "Nothing to review", systemImage: "checkmark.circle",
          description: Text("Uncertain recruiting messages appear here after Gmail sync."))
      } else {
        List(store.db.review) { event in
          VStack(alignment: .leading) {
            Text(event.subject).bold()
            Text(event.date.short + " · " + event.stage.rawValue).foregroundStyle(.secondary)
            HStack {
              Menu("Match application") {
                ForEach(store.db.jobs) { j in
                  Button(j.company + " · " + j.title + " · " + j.session) {
                    var updated = j
                    updated.recordMail(event)
                    store.undoJobs = [j]
                    store.put(updated)
                    finish(event)
                  }
                }
              }
              Button("New application") {
                var j = Job(company: "", title: "")
                j.recordMail(event)
                store.panel = .edit(j)
                store.importEvent = event.id
              }
              Button("Ignore") { finish(event) }
            }
          }.padding(.vertical, 5)
        }
      }
    }.padding().frame(width: 560, height: 500)
  }
  func finish(_ event: MailEvent) {
    store.db.review.removeAll { $0.id == event.id }
    store.save()
  }
}
