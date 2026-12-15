import SwiftUI
import UniformTypeIdentifiers

struct Applications: View {
  @Bindable var store: Store
  @State var layout = "Board"
  @State var session = ""
  @State var newColumn = ""
  @State var rejected = false
  var items: [Job] {
    store.db.jobs.filter {
      $0.stage != nil && ($0.stage == .rejected) == rejected && store.filter($0)
        && (session.isEmpty || session == $0.session)
    }.sorted { $0.changed > $1.changed }
  }
  func add(_ stage: Stage) {
    store.panel = .edit(
      Job(
        company: "", title: "", session: session, stage: stage,
        applied: stage == .pending ? nil : Date(), interviewed: stage.countsAsInterview))
  }
  var body: some View {
    VStack(alignment: .leading, spacing: 18) {
      HStack {
        Text("Applications").heading()
        Spacer()
        Button("Import spreadsheet") {
          let panel = NSOpenPanel()
          panel.allowedContentTypes = [.commaSeparatedText, UTType(filenameExtension: "xlsx")!]
          if panel.runModal() == .OK, let url = panel.url { Task { await store.load(url) } }
        }
        Button("+ Add application") { add(.applied) }.buttonStyle(.borderedProminent).tint(.white)
          .foregroundStyle(.black)
      }.controlSize(.large)
      HStack(spacing: 20) {
        Picker("", selection: $layout) {
          Text("Board").tag("Board")
          Text("Table").tag("Table")
        }.pickerStyle(.segmented).frame(width: 180).disabled(rejected)
        FilterMenu(
          name: "Session",
          options: Set(store.db.jobs.map(\.session).filter { !$0.isEmpty }).sorted(),
          value: $session)
        Button {
          rejected.toggle()
        } label: {
          HStack {
            Circle().fill(.red).frame(width: 8, height: 8)
            Text(
              rejected
                ? "Back to active"
                : "Rejected  \(store.db.jobs.filter{$0.stage == .rejected}.count)")
          }
        }.dropDestination(for: String.self) { ids, _ in drop(ids, .rejected) }
        Spacer()
        if layout == "Table" || rejected {
          TextField("New column", text: $newColumn).frame(width: 135)
          Button("Add") {
            store.db.customColumns.append(newColumn.clean)
            store.save()
            newColumn = ""
          }.disabled(newColumn.clean.isEmpty || store.db.customColumns.contains(newColumn.clean))
        }
      }
      if layout == "Board" && !rejected {
        HStack(alignment: .top, spacing: 10) {
          ForEach(Stage.allCases.dropLast(), id: \.self) { stage in
            let group = items.filter { $0.stage == stage }
            VStack(spacing: 0) {
              HStack(spacing: 6) {
                Circle().fill(stage.color).frame(width: 9, height: 9)
                Text(stage.rawValue).bold()
                Spacer()
                Text("\(group.count)").foregroundStyle(.secondary)
              }.padding(12)
              Divider()
              ScrollView {
                LazyVStack(spacing: 10) {
                  ForEach(group) { j in
                    Button {
                      store.panel = .edit(j)
                    } label: {
                      VStack(alignment: .leading, spacing: 8) {
                        HStack {
                          Logo(company: j.company, size: 25)
                          Text(j.company).bold().lineLimit(1)
                          Spacer()
                          Image(systemName: "ellipsis").foregroundStyle(.secondary)
                        }
                        Text(j.title).lineLimit(2)
                        HStack {
                          Text(j.session)
                          Spacer()
                          Text(j.applied?.formatted(.dateTime.month().day()) ?? "")
                        }.font(.caption).foregroundStyle(.secondary)
                      }.box(10)
                    }.buttonStyle(.plain).draggable(j.id.uuidString)
                      .contextMenu {
                        ForEach(Stage.allCases, id: \.self) { s in
                          Button(s.rawValue) { store.move(j.id, s) }
                        }
                      }
                  }
                }.padding(8)
              }
              Button("+  Add") { add(stage) }.buttonStyle(.plain).foregroundStyle(.secondary).frame(
                maxWidth: .infinity, alignment: .leading
              ).padding(12)
            }.frame(maxWidth: .infinity, maxHeight: .infinity).background(
              Color.white.opacity(0.021), in: RoundedRectangle(cornerRadius: 9)
            ).overlay(RoundedRectangle(cornerRadius: 9).stroke(Color.rim))
              .dropDestination(for: String.self) { ids, _ in drop(ids, stage) }
          }
        }
      } else if items.isEmpty {
        ContentUnavailableView(
          rejected ? "No rejected applications" : "No applications", systemImage: "tray")
      } else {
        ScrollView([.horizontal, .vertical]) {
          LazyVStack(alignment: .leading, spacing: 0, pinnedViews: .sectionHeaders) {
            Section {
              ForEach(items) { j in
                HStack {
                  Button {
                    store.panel = .edit(j)
                  } label: {
                    Image(systemName: "square.and.pencil")
                  }.frame(width: 32)
                  field(j, \.company, 145)
                  field(j, \.title, 230)
                  ApplicationStatus(store: store, job: j).frame(width: rejected ? 222 : 134)
                  field(j, \.session, 122)
                  field(j, \.location, 145)
                  field(j, \.pay, 110)
                  Text(j.applied?.short ?? "Unknown").frame(width: 112)
                  Text(j.firstReply?.short ?? (j.hasReply ? "Unknown" : "-")).frame(width: 112)
                  Text(j.archivedOpening == true ? j.dateLabel : (j.opened?.short ?? "Unknown"))
                    .frame(width: 112)
                  field(j, \.link, 220)
                  ForEach(store.db.customColumns, id: \.self) { key in
                    TextField(
                      "",
                      text: Binding(
                        get: { store.db.values[j.id.uuidString]?[key] ?? "" },
                        set: {
                          store.db.values[j.id.uuidString, default: [:]][key] = $0
                          store.save()
                        })
                    ).frame(width: 145)
                  }
                }.textFieldStyle(.plain).padding(.vertical, 9)
                Divider()
              }
            } header: {
              HStack {
                Spacer().frame(width: 32)
                Text("Company").frame(width: 145)
                Text("Role / Team").frame(width: 230)
                Text(rejected ? "Stage → Outcome" : "Status").frame(width: rejected ? 222 : 134)
                Text("Session").frame(width: 122)
                Text("Location").frame(width: 145)
                Text("Pay").frame(width: 110)
                Text("Applied").frame(width: 112)
                Text("First response").frame(width: 112)
                Text("Opened").frame(width: 112)
                Text("Application link").frame(width: 220)
                ForEach(store.db.customColumns, id: \.self) { Text($0).frame(width: 145) }
              }.bold().padding(.vertical, 10).background(Color.surface)
            }
          }
        }
      }
    }
  }
  func drop(_ ids: [String], _ stage: Stage) -> Bool {
    guard let s = ids.first, let id = UUID(uuidString: s) else { return false }
    store.move(id, stage)
    return true
  }
  func field(_ j: Job, _ path: WritableKeyPath<Job, String>, _ width: CGFloat) -> some View {
    TextField(
      "",
      text: Binding(
        get: { j[keyPath: path] },
        set: { value in
          if let i = store.db.jobs.firstIndex(where: { $0.id == j.id }) {
            store.db.jobs[i][keyPath: path] = value
            store.save()
          }
        })
    ).frame(width: width)
  }
}
private struct ApplicationStatus: View {
  let store: Store
  let job: Job

  var body: some View {
    Menu(job.statusLabel) {
      if job.stage == .rejected {
        Section("Stage before rejection") {
          ForEach(Stage.priorStages, id: \.self) { stage in
            Button(stage.rawValue + " → Rejected") {
              updateHistory(stage)
            }
          }
          Button("Unknown") { updateHistory(nil) }
        }
        Menu("Return to active") { stages }
      } else {
        stages
      }
    }
  }

  @ViewBuilder private var stages: some View {
    ForEach(Stage.allCases, id: \.self) { stage in
      if job.stage != stage {
        Button(stage.rawValue) { store.move(job.id, stage) }
      }
    }
  }

  private func updateHistory(_ stage: Stage?) {
    var updated = job
    updated.setRejectedAfter(stage)
    store.undoJobs = [job]
    store.put(updated)
    store.message = job.company + " · " + updated.statusLabel
  }
}

struct Editor: View {
  let store: Store
  @State var job: Job
  @Environment(\.dismiss) var dismiss
  var body: some View {
    VStack {
      Text("Application").font(.title2.bold())
      Form {
        TextField("Company", text: $job.company)
        TextField("Role / Team", text: $job.title)
        TextField("Application URL", text: $job.link)
        TextField("Session", text: $job.session)
        TextField("Location", text: $job.location)
        TextField("Pay", text: $job.pay)
        Picker("Status", selection: Binding(get: { job.stage ?? .pending }, set: { job.move($0) }))
        {
          ForEach(Stage.allCases, id: \.self) { Text($0.rawValue) }
        }
        if job.stage == .rejected {
          Picker(
            "Stage before rejection",
            selection: Binding(
              get: { job.rejectedAfter }, set: { job.setRejectedAfter($0) }
            )
          ) {
            Text("Unknown").tag(Stage?.none)
            ForEach(Stage.priorStages, id: \.self) { stage in
              Text(stage.rawValue).tag(Optional(stage))
            }
          }
        }
        date(job.archivedOpening == true ? "Open by" : "Opened", value: $job.opened).onChange(
          of: job.opened
        ) { _, _ in job.archivedOpening = nil }
        date("Applied", value: $job.applied)
        if job.hasReply {
          date("First response", value: $job.response)
          if job.response != nil && job.firstReply == nil {
            Text("Choose a date between the application date and today.").foregroundStyle(.orange)
          }
        }
      }.formStyle(.grouped)
      HStack {
        if job.link.web != nil { Button("Open link ↗") { Task { await store.apply(job) } } }
        Spacer()
        Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
        Button("Save") {
          if let id = store.importEvent { store.db.review.removeAll { $0.id == id } }
          store.put(job)
          dismiss()
        }.keyboardShortcut(.defaultAction).disabled(
          job.company.clean.isEmpty || job.title.clean.isEmpty
            || (job.hasReply && job.response != nil && job.firstReply == nil))
      }
    }.padding().frame(width: 520, height: 560).onDisappear { store.importEvent = nil }
  }
  func date(_ title: String, value: Binding<Date?>) -> some View {
    HStack {
      Toggle(
        title,
        isOn: Binding(
          get: { value.wrappedValue != nil }, set: { value.wrappedValue = $0 ? Date() : nil }))
      if value.wrappedValue != nil {
        DatePicker(
          "",
          selection: Binding(
            get: { value.wrappedValue ?? Date() }, set: { value.wrappedValue = $0 }),
          displayedComponents: .date)
      }
    }
  }
}
