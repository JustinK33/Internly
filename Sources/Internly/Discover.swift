import SwiftUI

struct FilterMenu: View {
  var name: String
  var options: [String]
  @Binding var value: String
  var body: some View {
    Menu {
      Button("All") { value = "" }
      ForEach(options, id: \.self) { s in Button(s) { value = s } }
    } label: {
      Text(value.isEmpty ? name : value).lineLimit(1)
    }.fixedSize()
  }
}
struct Discover: View {
  @Bindable var store: Store
  @State var pay = ""
  @State var fresh = ""
  @State var layout = "Split"
  @State var expandedCompanies = Set<String>()
  @State var newest = true
  var body: some View {
    let all = store.db.openings
    let jobs = all.filter { j in
      store.filter(j) && (store.filters.role.isEmpty || Rules.category(j.title) == store.filters.role)
        && (store.filters.session.isEmpty || store.filters.session == j.session)
        && j.offers(store.filters.workType)
        && (store.filters.location.isEmpty || store.filters.location == j.location)
        && (pay.isEmpty || (pay == "Undisclosed") == j.pay.contains("undisclosed"))
        && (fresh.isEmpty
          || Date().timeIntervalSince(j.opened ?? j.seen) < Double(
            Int(fresh.prefix(while: { $0.isNumber })) ?? 0) * 86400)
    }.sorted { a, b in
      let first = a.opened ?? a.seen
      let second = b.opened ?? b.seen
      return newest ? first > second : first < second
    }
    let current = jobs.first { $0.id == store.selected } ?? jobs.first
    VStack(alignment: .leading, spacing: 16) {
      HStack {
        Text("Discover").heading()
        Spacer()
        if store.scanning {
          Text(store.progress).foregroundStyle(.secondary)
          ProgressView().controlSize(.small)
        }
        if !store.scanNote.isEmpty { Text(store.scanNote).foregroundStyle(.orange).font(.callout) }
        TimelineView(.periodic(from: .now, by: 60)) { context in
          if let text = store.freshness.label(now: context.date) {
            let level = store.freshness.level(now: context.date, wokeAt: store.wokeAt) ?? .fine
            Text(text).font(.callout)
              .foregroundStyle(level == .red ? .red : level == .amber ? .orange : .secondary)
              .help(store.freshness.detail(now: context.date))
          }
        }
        Text("\(jobs.count) opening\(jobs.count == 1 ? "" : "s")").foregroundStyle(.secondary).help(store.db.lastReport)
        Button {
          Task { await store.scan() }
        } label: {
          Label("Refresh", systemImage: "arrow.clockwise")
        }.disabled(store.scanning)
      }
      HStack {
        ScrollView(.horizontal, showsIndicators: false) {
          HStack {
            FilterMenu(name: "Role", options: Rules.categories.map(\.0), value: $store.filters.role)
            FilterMenu(name: "Session", options: Set(all.map(\.session)).sorted(), value: $store.filters.session)
            FilterMenu(
              name: "Work type", options: ["Remote", "Hybrid", "Onsite"],
              value: $store.filters.workType)
            FilterMenu(name: "Location", options: Set(all.map(\.location)).sorted(), value: $store.filters.location)
            FilterMenu(name: "Pay", options: ["Disclosed", "Undisclosed"], value: $pay)
            FilterMenu(
              name: "Freshness", options: ["1 day", "3 days", "7 days", "14 days"], value: $fresh)
          }.padding(.vertical, 3)
        }
        Picker("", selection: $layout) {
          ForEach(["Split", "Table", "Cards"], id: \.self) { Text($0) }
        }.pickerStyle(.segmented).frame(width: 230)
      }
      if let current {
        if layout == "Split" {
          HStack(spacing: 0) {
            ScrollViewReader { proxy in
            ScrollView {
              LazyVStack(alignment: .leading, spacing: 12) {
                Button(newest ? "↓ Newest first" : "↑ Oldest first") { newest.toggle() }
                  .buttonStyle(.plain)
                let groups = Dictionary(grouping: jobs, by: \.company)
                let companies = jobs.filter { groups[$0.company]?.first?.id == $0.id }.map(
                  \.company)
                ForEach(companies, id: \.self) { company in
                  let group = groups[company] ?? []
                  Divider().id(company)
                  Button {
                    if expandedCompanies.contains(company) {
                      expandedCompanies.remove(company)
                    } else {
                      expandedCompanies.insert(company)
                    }
                  } label: {
                    HStack {
                      Logo(company: company)
                      Text(company).font(.title3.bold())
                      Text(group.count == 1 ? "1 role" : "\(group.count) roles").foregroundStyle(.secondary)
                      Spacer()
                      Image(
                        systemName: expandedCompanies.contains(company) ? "chevron.down" : "chevron.right")
                    }.contentShape(Rectangle())
                  }.buttonStyle(.plain)
                  if expandedCompanies.contains(company) {
                    ForEach(group) { j in
                      Button {
                        store.selected = j.id
                      } label: {
                        VStack(alignment: .leading, spacing: 5) {
                          Text(j.title).font(.headline)
                          Text(j.location + " · " + j.modeLabel)
                          Text([j.session, j.pay].filter { !$0.isEmpty }.joined(separator: " · "))
                          HStack {
                            Text(j.dateLabel)
                            if Date().timeIntervalSince(j.opened ?? j.seen) < 86400 {
                              Text(j.opened == nil ? "Newly found" : "New").bold()
                            }
                          }.foregroundStyle(.secondary)
                        }.frame(maxWidth: .infinity, alignment: .leading).padding(12).background(
                          j.id == current.id ? Color.rim : .clear,
                          in: RoundedRectangle(cornerRadius: 7)
                        ).contentShape(Rectangle())
                      }.buttonStyle(.plain)
                    }
                  }
                }
              }.padding(18)
            }.onChange(of: jobs.map(\.id)) { old, new in
              // The job on screen was applied to, dismissed or deleted. Stay with its company and
              // keep that company in view, because the group moves in a list sorted by date.
              // With nothing chosen yet, the pane shows the first job.
              guard let gone = store.selected ?? old.first, !new.contains(gone), old.contains(gone)
              else { return }
              let company = store.db.jobs.first { $0.id == gone }?.company
              let sibling = jobs.first { $0.company == company }
              let index = min(old.firstIndex(of: gone) ?? 0, max(0, new.count - 1))
              guard let next = sibling ?? (new.isEmpty ? nil : jobs[index]) else { return }
              store.selected = next.id
              expandedCompanies.insert(next.company)
              withAnimation { proxy.scrollTo(next.company, anchor: .top) }
            }
            }.frame(minWidth: 340, idealWidth: 410, maxWidth: 480)
            Divider()
            ScrollView { JobDetails(store: store, job: current).padding(26) }.id(current.id).frame(
              maxWidth: .infinity)
          }.box(0)
        } else {
          ScrollView {
            LazyVGrid(
              columns: layout == "Cards"
                ? [GridItem(.adaptive(minimum: 285))] : [GridItem(.flexible())]
            ) {
              ForEach(jobs) { j in
                Button {
                  store.selected = j.id
                  layout = "Split"
                } label: {
                  let structure =
                    layout == "Cards"
                    ? AnyLayout(VStackLayout(alignment: .leading, spacing: 9))
                    : AnyLayout(HStackLayout(spacing: 14))
                  structure {
                    HStack {
                      Logo(company: j.company)
                      Text(j.company).bold()
                    }
                    Text(j.title)
                    Spacer()
                    Text(j.location)
                    Text(j.session)
                    Text(j.pay)
                    Text(j.dateLabel).foregroundStyle(.secondary)
                  }.frame(maxWidth: .infinity, alignment: .leading).box()
                }.buttonStyle(.plain)
              }
            }
          }
        }
      } else {
        ContentUnavailableView {
          Label(
            store.scanning ? "Checking employer boards…" : "No matching openings",
            systemImage: "magnifyingglass")
        } description: {
          Text(
            store.db.lastReport.isEmpty
              ? "Only paid US internships and co-ops with confirmed future sessions appear here."
              : store.db.lastReport)
        } actions: {
          Button("Reset filters") {
            store.filters = JobPreferences()
            pay = ""
            fresh = ""
            store.search = ""
          }
          Button("Manage sources") { store.panel = .settings }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
      }
    }
  }
}
struct JobDetails: View {
  let store: Store, job: Job
  @Environment(\.controlActiveState) private var window
  var body: some View {
    VStack(alignment: .leading, spacing: 20) {
      HStack {
        Logo(company: job.company, size: 46)
        Text(job.company).font(.title2.bold())
      }
      Text(job.title).heading()
      HStack {
        Button("Apply ↗") { Task { await store.apply(job) } }.buttonStyle(.borderedProminent).tint(
          .white
        ).foregroundStyle(window == .inactive ? Color.primary : .black)
        if AutofillSupport.supports(link: job.link, source: job.source) {
          Button("Auto fill") { Task { await store.autofill(job) } }
            .disabled(store.runs[job.id].map { !$0.isFinished } ?? false)
        }
        Button("✓ Mark applied") { store.markApplied(job) }
        Button("× Dismiss") {
          store.undoJobs = [job]
          var j = job
          j.hidden = true
          store.put(j)
          store.message = "Opening dismissed"
        }
      }.controlSize(.large)
      Divider()
      Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 16) {
        GridRow {
          Text("Location").foregroundStyle(.secondary)
          Text(job.location)
          Text("Work type").foregroundStyle(.secondary)
          Text(job.modeLabel)
        }
        GridRow {
          Text("Session").foregroundStyle(.secondary)
          Text(job.session)
          Text("Pay").foregroundStyle(.secondary)
          Text(job.pay)
        }
        GridRow {
          Text(job.dateCaption).foregroundStyle(.secondary)
          Text((job.opened ?? job.seen).short)
          Text("Job ID").foregroundStyle(.secondary)
          Text(job.req).lineLimit(1).truncationMode(.middle)
        }
      }
      Divider()
      if job.archivedOpening == true {
        Text(
          "The listing was already open on this date according to the Simplify archive. Its exact opening date is unknown."
        ).font(.callout).foregroundStyle(.secondary)
      }
      if let run = store.runs[job.id] { AutofillPanel(store: store, job: job, run: run) }
      ATSPanel(store: store, job: job)
      Text("About the role").font(.title2.bold())
      let about = store.about(job)
      DescriptionText(text: about)
      if about.isEmpty, let why = store.missingDescriptions[job.id] {
        Text(why).foregroundStyle(.secondary)
        Button("Try again") {
          store.missingDescriptions[job.id] = nil
          if job.readOnRequest { Task { await store.loadDescription(job, asked: true) } }
        }
      } else if about.isEmpty, job.readOnRequest {
        if store.readingDescriptions.contains(job.id) {
          ProgressView().controlSize(.small)
        } else {
          Button("Read description") { Task { await store.loadDescription(job, asked: true) } }
        }
      }
    }.frame(maxWidth: .infinity, alignment: .leading)
      .task(id: "\(job.id)|\(store.awaitingDescription(job))") { await store.loadDescription(job) }
  }
}
