import SwiftUI

// The resume score of one opening, in the Discover detail pane.
struct ATSPanel: View {
  @Bindable var store: Store
  var job: Job
  @State private var scored = [ScoredResume]()  // best first
  @State private var failure = ""
  @State private var loading = false
  @State private var draft = ""
  @State private var attempt = 0

  private var resumes: [Document] { store.profile.documents.filter { $0.kind == .resume } }
  private var result: ATSResult? { scored.first?.result }
  private var description: String { store.descriptions[job.id] ?? job.details }

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack {
        Text("Resume score").font(.title2.bold()).accessibilityAddTraits(.isHeader)
        Spacer()
        if let resume = scored.first?.resume {
          Text(resume.name).font(.caption).foregroundStyle(.secondary).lineLimit(1)
        }
      }
      content
    }
    .frame(maxWidth: .infinity, alignment: .leading).box(20)
    .task(id: "\(choiceID)|\(description.hashValue)|\(attempt)") {
      await load()
    }
  }

  @ViewBuilder private var content: some View {
    if resumes.isEmpty {
      Text("Add a resume to see how well it matches.").foregroundStyle(.secondary)
      Button("Add a resume") {
        store.profilePage = .profile
        store.go(.profile)
      }
    } else if loading || (description.clean.isEmpty && store.awaitingDescription(job)) {
      ProgressView().controlSize(.small)
    } else if description.clean.isEmpty {
      Text(
        (store.missingDescriptions[job.id] ?? "This opening has no description.")
          + " Paste it here to score against it."
      )
      .foregroundStyle(.secondary)
      TextEditor(text: $draft).font(.body).frame(height: 100).scrollContentBackground(.hidden)
        .padding(6).background(Color.base, in: RoundedRectangle(cornerRadius: 6))
        .accessibilityLabel("Job description")
      Button("Score") { store.descriptions[job.id] = draft }.disabled(draft.clean.isEmpty)
    } else if !failure.isEmpty {
      Text("Scoring is unavailable. " + failure).foregroundStyle(.orange)
      Button("Retry") { attempt += 1 }
    } else if let result {
      if let score = result.score {
        summary(result, score)
      } else {
        Text(result.reason).foregroundStyle(.secondary)
      }
      others
      keywords(result)
      fixes(result)
      Text("An estimate made on this Mac. It is not the employer's own score.")
        .font(.caption).foregroundStyle(.secondary)
    }
  }

  private var choiceID: String {
    let ids = resumes.map(\.id.uuidString).joined()
    let preferred = store.profile.defaultDocument(.resume)?.id.uuidString ?? ""
    return "\(ids)|\(preferred)|\(store.profile.autofill.bestResume)"
  }

  @ViewBuilder private var others: some View {
    if scored.count > 1 {
      VStack(alignment: .leading, spacing: 4) {
        ForEach(scored.indices, id: \.self) { i in
          let entry = scored[i]
          HStack {
            Text(entry.resume.name).lineLimit(1)
            if i == 0 { Chip(text: "Auto fill sends this one") }
            Spacer()
            Text(entry.result.score.map(String.init) ?? "Not scored").monospacedDigit()
          }.font(.callout)
        }
      }
    }
  }

  private func summary(_ result: ATSResult, _ score: Int) -> some View {
    HStack(spacing: 18) {
      ZStack {
        Circle().stroke(Color.rim, lineWidth: 7)
        Circle().trim(from: 0, to: Double(score) / 100)
          .stroke(color(score), style: StrokeStyle(lineWidth: 7, lineCap: .round))
          .rotationEffect(.degrees(-90))
        Text("\(score)").font(.title2.bold())
      }.frame(width: 68, height: 68)
      VStack(alignment: .leading, spacing: 4) {
        Text(result.grade).font(.headline)
        parts(result).font(.callout).foregroundStyle(.secondary)
      }
    }
    .accessibilityElement(children: .ignore)
    .accessibilityLabel("Resume score \(score) of 100, \(result.grade)")
  }

  private func parts(_ result: ATSResult) -> Text {
    let named = [
      ("Keywords", result.keywords), ("Formatting", result.formatting), ("Writing", result.content),
    ]
    return Text(
      named.compactMap { name, part in part.map { "\(name) \($0.score)/\($0.max)" } }
        .joined(separator: "  ·  "))
  }

  private func color(_ score: Int) -> Color {
    score >= 80 ? .green : score >= 60 ? .yellow : .orange
  }

  @ViewBuilder private func keywords(_ result: ATSResult) -> some View {
    if !result.matched.isEmpty {
      Text("In your resume").font(.headline)
      WrapLayout { ForEach(result.matched, id: \.self) { Chip(text: "✓ " + $0) } }
    }
    if !result.missing.isEmpty {
      let have = Set(store.profile.skillList.map { $0.lowercased() })
      Text("Asked for, not in your resume").font(.headline)
      WrapLayout {
        ForEach(result.missing, id: \.self) { skill in
          if have.contains(skill.lowercased()) {
            Chip(text: skill + " · in your skills")
          } else {
            Menu("+ " + skill) {
              Button("I have this, add it to my skills") { store.profile.addSkills([skill]) }
              Button("I do not have this") { store.profile.dismissSkill(skill) }
            }.fixedSize().accessibilityLabel("Missing " + skill)
          }
        }
      }
      Text("To raise the score, add the ones you really have to the resume file itself.")
        .font(.caption).foregroundStyle(.secondary)
    }
  }

  @ViewBuilder private func fixes(_ result: ATSResult) -> some View {
    if !result.fixes.isEmpty {
      DisclosureGroup("\(result.fixes.count) thing\(result.fixes.count == 1 ? "" : "s") to fix") {
        VStack(alignment: .leading, spacing: 6) {
          ForEach(result.fixes, id: \.self) { Text("• " + $0) }
        }.frame(maxWidth: .infinity, alignment: .leading).padding(.top, 6)
      }
    }
  }

  private func load() async {
    failure = ""
    scored = []
    guard !resumes.isEmpty, !description.clean.isEmpty else { return }
    loading = true
    defer { loading = false }
    do {
      let found = try await store.rankResumes(against: description)
      try Task.checkCancellation()
      scored = found
      store.profile.addEvidencedSkills(found.flatMap(\.result.evidenced))
    } catch is CancellationError {
    } catch ServiceError.failed(let why) {
      failure = why
    } catch ServiceError.unreachable {
      failure = "The ats service did not answer."
    } catch { failure = error.localizedDescription }
  }
}

extension Store {
  private func atsClient() async throws -> ServiceClient {
    await ats.start()
    guard let client = ats.client else {
      if case .failed(let why) = ats.state { throw ServiceError.failed(why) }
      throw ServiceError.unreachable
    }
    return client
  }

  // The posting's own page has the headings and lists that the feeds flatten.
  func loadDescription(_ job: Job) async {
    guard descriptions[job.id] == nil, missingDescriptions[job.id] == nil else { return }
    guard let link = job.link.web else {
      missingDescriptions[job.id] = "This opening has no link."
      return
    }
    do {
      let (text, reason) = try await atsClient().description(of: link.absoluteString)
      if text.isEmpty { missingDescriptions[job.id] = reason } else { descriptions[job.id] = text }
    } catch {
      missingDescriptions[job.id] = "The description could not be fetched."
    }
  }

  func awaitingDescription(_ job: Job) -> Bool {
    descriptions[job.id] == nil && missingDescriptions[job.id] == nil
  }

  // Every resume scored against the posting, best first. Only the default one when you
  // chose not to pick by score.
  func rankResumes(against description: String) async throws -> [ScoredResume] {
    let preferred = profile.defaultDocument(.resume)
    let all = profile.documents.filter { $0.kind == .resume }
    let candidates = profile.autofill.bestResume ? all : [preferred].compactMap { $0 }
    var scored = [ScoredResume]()
    for resume in candidates {
      let result = try await score(resume, against: description)
      scored.append(ScoredResume(resume: resume, result: result))
    }
    return ScoredResume.ranked(scored, preferred: preferred?.id)
  }

  func score(_ resume: Document, against description: String) async throws -> ATSResult {
    let client = try await atsClient()
    let data = try Data(contentsOf: DataFolder.root.appending(path: resume.path))
    return try await client.score(
      filename: resume.name, resume: data, description: description,
      experience: profile.experienceText)
  }
}
