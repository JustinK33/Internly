import SwiftUI

struct Overview: View {
  let store: Store
  @State var session = "All sessions"
  var body: some View {
    let all = store.db.jobs.filter {
      store.filter($0) && (session == "All sessions" || $0.session == session)
    }
    let apps = all.filter { $0.stage != nil && $0.stage != .pending }
    let new = store.db.openings.filter {
      store.filter($0) && (session == "All sessions" || $0.session == session)
    }.sorted { ($0.opened ?? $0.seen) > ($1.opened ?? $1.seen) }
    ScrollView {
      VStack(alignment: .leading, spacing: 20) {
        HStack {
          Text(store.tab.rawValue).heading()
          Spacer()
          Picker("", selection: $session) {
            ForEach(
              ["All sessions"] + Set(store.db.jobs.map(\.session).filter { !$0.isEmpty }).sorted(),
              id: \.self
            ) { Text($0) }
          }.frame(width: 175)
        }
        Metrics(apps: apps)
        Heatmap(apps: apps)
        if store.tab == .overview {
          HStack(alignment: .top, spacing: 18) {
            section("New openings", .discover, Array(new.prefix(4)))
            section(
              "Recent activity", .applications,
              Array(
                apps.filter { $0.activityDate != nil }.sorted {
                  ($0.activityDate ?? .distantPast) > ($1.activityDate ?? .distantPast)
                }.prefix(4)))
          }
        } else {
          FlowChart(apps: apps)
          VStack(alignment: .leading, spacing: 12) {
            HStack {
              Text("Reached interview").font(.title2.bold())
              Spacer()
              Text("\(apps.filter(\.reachedInterview).count) total").bold()
              Text(
                "·  \(apps.filter { $0.stage == .rejected && $0.reachedInterview }.count) later rejected"
              )
              .foregroundStyle(.secondary)
            }
            Divider()
            Text("Current stages").font(.title2.bold())
            ForEach(Stage.allCases.dropFirst(), id: \.self) { stage in
              // Interview counts every application that had an interview, like the chart above does.
              let count =
                stage == .interview
                ? apps.filter { $0.steps.contains { $0.stage == .interview } }.count
                : apps.filter { $0.stage == stage }.count
              HStack {
                Text(stage.rawValue).frame(width: 130, alignment: .leading)
                ProgressView(value: Double(count), total: Double(max(1, apps.count))).tint(
                  stage.color)
                Text("\(count)").monospacedDigit()
              }
            }
            Text(
              "Response rate counts assessments, interviews, offers and rejections. Average time uses calendar days to the first reply, only when both dates are known."
            ).foregroundStyle(.secondary)
          }.box()
        }
      }.padding(1)
    }
  }
  func section(_ name: String, _ target: Tab, _ items: [Job]) -> some View {
    VStack(spacing: 12) {
      HStack {
        Text(name).font(.title2.bold())
        Spacer()
        Button(target == .discover ? "View all ↗" : "View board ↗") { store.go(target) }
          .buttonStyle(.plain)
      }
      Divider()
      if items.isEmpty {
        VStack(spacing: 12) {
          Image(systemName: target == .discover ? "magnifyingglass" : "rectangle.3.group").font(
            .title
          ).foregroundStyle(.secondary)
          Text(
            target == .discover
              ? (store.scanning ? "Checking employer boards…" : "No matching openings")
              : "No dated activity yet"
          ).font(.headline)
          Button(target == .discover ? "Explore openings" : "Import or add applications") {
            store.go(target)
          }
        }.frame(maxWidth: .infinity, minHeight: 145)
      }
      ForEach(items) { j in
        Button {
          if target == .discover {
            store.selected = j.id
            store.go(target)
          } else {
            store.panel = .edit(j)
          }
        } label: {
          HStack(spacing: 12) {
            Logo(company: j.company, size: 38)
            VStack(alignment: .leading, spacing: 5) {
              Text(j.company + " · " + j.title).font(.headline).lineLimit(1)
              if let stage = j.stage {
                Label(j.statusLabel, systemImage: "circle.fill").foregroundStyle(stage.color)
              } else {
                Text(j.location + " · " + j.session).foregroundStyle(.secondary).lineLimit(1)
              }
            }
            Spacer()
            VStack(alignment: .trailing) {
              Text(j.pay).bold().lineLimit(1)
              Text(
                j.stage == nil
                  ? j.dateLabel
                  : (j.statusChangedAt?.short ?? j.applied.map { "Applied " + $0.short } ?? "")
              ).foregroundStyle(.secondary)
            }
          }.frame(height: 55).contentShape(Rectangle())
        }.buttonStyle(.plain)
        if items.last?.id != j.id { Divider() }
      }
    }.frame(maxWidth: .infinity, alignment: .topLeading).box(20)
  }
}
struct Metrics: View {
  let apps: [Job]
  func rate(_ n: Int) -> String {
    apps.isEmpty
      ? "N/A"
      : (Double(n) / Double(apps.count)).formatted(.percent.precision(.fractionLength(0...1)))
  }
  var body: some View {
    let times = apps.compactMap(\.responseDays).map(Double.init)
    let avg =
      times.isEmpty ? "N/A" : String(format: "%.1f days", times.reduce(0, +) / Double(times.count))
    let values = [
      String(apps.count), rate(apps.filter(\.hasReply).count),
      rate(apps.filter { $0.stage == .rejected }.count),
      rate(apps.filter(\.reachedInterview).count), rate(apps.filter { $0.stage == .offer }.count),
      avg,
    ]
    let titles = [
      "Applications", "Response rate", "Rejection rate", "Interview rate", "Offer rate",
      "Avg. response",
    ]
    HStack {
      ForEach(titles.indices, id: \.self) { i in
        if i > 0 { Divider().frame(height: 48) }
        VStack(alignment: .leading, spacing: 6) {
          Text(i == 5 ? "Avg. response (\(times.count))" : titles[i]).foregroundStyle(.secondary)
          Text(values[i]).font(.system(size: 26, weight: .bold)).monospacedDigit()
        }.frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 12)
      }
    }.box(18)
  }
}
struct Heatmap: View {
  let apps: [Job]

  var body: some View {
    TimelineView(.periodic(from: .now, by: 60)) { tick in
      let activity = ApplicationActivity(apps, now: tick.date)
      VStack(alignment: .leading, spacing: 12) {
        HStack {
          Text("Application activity").font(.title2.bold())
          Spacer()
          Text("0")
          ForEach(0..<5) { i in
            RoundedRectangle(cornerRadius: 3).fill(Self.color(i)).frame(width: 13, height: 13)
          }
          Text(String(max(1, activity.peak)))
        }
        HStack(spacing: 6) {
          Text("\(activity.total) applications on \(activity.submissions.count) days")
            .fontWeight(.medium)
          Text("·  Last 365 days").foregroundStyle(.secondary)
          if activity.missingDates > 0 {
            Text("·  \(activity.missingDates) without an application date").foregroundStyle(
              .secondary)
          }
        }
        GeometryReader { geo in
          let width = (geo.size.width - 42) / 53
          HStack(alignment: .top, spacing: 0) {
            VStack(alignment: .leading, spacing: 4) {
              Color.clear.frame(height: 18)
              ForEach(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], id: \.self) { name in
                Text(name).font(.caption).frame(height: 16)
              }
            }.frame(width: 42, alignment: .leading)
            ForEach(0..<53) { week in
              let dates = activity.days[(week * 7)..<(week * 7 + 7)]
              VStack(spacing: 4) {
                Color.clear.frame(height: 18).overlay(alignment: .leading) {
                  if week < 52,
                    let first = dates.compactMap({ $0 }).first(where: {
                      Calendar.current.component(.day, from: $0) == 1
                    })
                  {
                    Text(first.formatted(.dateTime.month(.abbreviated))).font(.caption).fixedSize()
                  }
                }
                ForEach(0..<7) { row in
                  if let day = activity.days[week * 7 + row] {
                    ActivitySquare(
                      day: day, jobs: activity.submissions[day] ?? [], peak: activity.peak
                    )
                    .frame(width: min(18, width - 3), height: 16)
                  } else {
                    Color.clear.frame(height: 16)
                  }
                }
              }.frame(width: width)
            }
          }
        }.frame(height: 162)
      }.box(20)
    }
  }

  static func color(_ level: Int) -> Color {
    level == 0 ? Color.white.opacity(0.075) : Color.green.opacity(0.16 + Double(level) * 0.21)
  }
}

private struct ActivitySquare: View {
  let day: Date
  let jobs: [Job]
  let peak: Int
  @State private var showing = false

  var body: some View {
    let level = Int(ceil(4 * Double(jobs.count) / Double(max(1, peak))))
    let label =
      day.short + " · " + String(jobs.count) + (jobs.count == 1 ? " application" : " applications")
    RoundedRectangle(cornerRadius: 3)
      .fill(Heatmap.color(level))
      .help(label)
      .accessibilityLabel(label)
      .onTapGesture { if !jobs.isEmpty { showing = true } }
      .popover(isPresented: $showing) {
        VStack(alignment: .leading, spacing: 10) {
          Text(label).font(.headline)
          Divider()
          ScrollView {
            VStack(alignment: .leading, spacing: 10) {
              ForEach(jobs.sorted { $0.company < $1.company }) { job in
                VStack(alignment: .leading, spacing: 2) {
                  Text(job.company).bold()
                  Text(job.title).foregroundStyle(.secondary)
                }.frame(maxWidth: .infinity, alignment: .leading)
              }
            }
          }.frame(height: min(310, CGFloat(jobs.count) * 54))
        }.padding().frame(width: 340)
      }
  }
}
