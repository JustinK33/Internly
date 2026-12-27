import SwiftUI
import UniformTypeIdentifiers

struct ProfilePageView: View {
  @Bindable var store: Store
  @State private var sheet: SheetRequest?
  @State private var importing: Document.Kind?
  @State private var removal: (name: String, action: () -> Void)?
  @State private var expanded = Set<UUID>()
  @State private var newSkill = ""
  @State private var editingFields: String?

  var body: some View {
    Group {
      documents(.resume, "Resume", "Add a resume to fill applications and get scores.")
      documents(.coverLetter, "Cover letters", "Attached when a form requires one.")
      answers
      experience
      education
      projects
      skills
      FieldsCard(store: store, title: "Links", fields: ProfileField.links, editing: $editingFields)
      otherLinks
      languages
    }
    .sheet(item: $sheet) { $0.view }
    .fileImporter(
      isPresented: Binding(get: { importing != nil }, set: { if !$0 { importing = nil } }),
      allowedContentTypes: [.pdf] + ["doc", "docx"].compactMap { UTType(filenameExtension: $0) }
    ) { [kind = importing] result in
      guard let kind else { return }
      do {
        let url = try result.get()
        let scoped = url.startAccessingSecurityScopedResource()
        defer { if scoped { url.stopAccessingSecurityScopedResource() } }
        try store.profile.addDocument(url, as: kind, in: DataFolder.root)
      } catch { store.error = "The file could not be added. " + error.localizedDescription }
    }
    .confirmationDialog(
      "Delete \(removal?.name ?? "")?",
      isPresented: Binding(get: { removal != nil }, set: { if !$0 { removal = nil } })
    ) {
      Button("Delete", role: .destructive) { removal?.action() }
    }
  }

  private func empty(_ text: String) -> some View { Text(text).foregroundStyle(.secondary) }

  private func rowButtons(_ name: String, edit: @escaping () -> Void, delete: @escaping () -> Void)
    -> some View
  {
    HStack {
      Button("Edit", systemImage: "pencil", action: edit).accessibilityLabel("Edit " + name)
      Button("Delete", systemImage: "trash") { removal = (name, delete) }
        .accessibilityLabel("Delete " + name)
    }.labelStyle(.iconOnly)
  }

  private func documents(_ kind: Document.Kind, _ title: String, _ hint: String) -> some View {
    let all = store.profile.documents.filter { $0.kind == kind }
    return Card(title: title, button: "Add", action: { importing = kind }) {
      if all.isEmpty { empty(hint) }
      ForEach(all) { document in
        HStack {
          Image(systemName: "doc.text")
          VStack(alignment: .leading, spacing: 3) {
            HStack {
              Text(document.name).fontWeight(.semibold).lineLimit(1).truncationMode(.middle)
              if document.id == store.profile.defaultDocument(kind)?.id { Chip(text: "Default") }
            }
            Text("Added " + document.added.short).font(.caption).foregroundStyle(.secondary)
          }
          Spacer()
          Button("Preview") {
            NSWorkspace.shared.open(DataFolder.root.appending(path: document.path))
          }
          if document.id != store.profile.defaultDocument(kind)?.id {
            Button("Make default") { store.profile.setDefault(document.id) }
          }
          Button("Delete", systemImage: "trash") {
            removal = (
              document.name, { store.profile.removeDocument(document.id, in: DataFolder.root) }
            )
          }.labelStyle(.iconOnly).accessibilityLabel("Delete " + document.name)
        }
      }
    }
  }

  private func editAnswer(_ item: Answer) {
    sheet = SheetRequest(
      ItemSheet(
        title: "Saved answer", item: item,
        fields: [SheetField("Question", \.question), SheetField("Answer", \.answer, long: true)]
      ) { store.profile.answers.upsert($0) })
  }

  private var answers: some View {
    Card(title: "Saved answers", button: "Add", action: { editAnswer(Answer()) }) {
      if store.profile.answers.isEmpty {
        empty("Answers to questions forms ask are reused from here.")
      }
      ForEach(store.profile.answers) { item in
        HStack(alignment: .top) {
          VStack(alignment: .leading, spacing: 3) {
            Text(item.question).fontWeight(.semibold)
            Text(item.answer).foregroundStyle(.secondary).lineLimit(2)
          }
          Spacer()
          rowButtons(item.question, edit: { editAnswer(item) }) {
            store.profile.answers.removeAll { $0.id == item.id }
          }
        }
      }
    }
  }

  private func entry(
    id: UUID, title: String, subtitle: String, chips: [String], summary: String,
    edit: @escaping () -> Void, delete: @escaping () -> Void
  ) -> some View {
    HStack(alignment: .top) {
      VStack(alignment: .leading, spacing: 8) {
        Text(title).fontWeight(.semibold)
        if !subtitle.isEmpty { Text(subtitle).foregroundStyle(.secondary) }
        WrapLayout { ForEach(chips.filter { !$0.isEmpty }, id: \.self) { Chip(text: $0) } }
        if !summary.isEmpty {
          Text(summary).lineLimit(expanded.contains(id) ? nil : 3).lineSpacing(3)
            .textSelection(.enabled)
          if summary.count > 250 {
            Button(expanded.contains(id) ? "Show less" : "Show more") {
              expanded.formSymmetricDifference([id])
            }.buttonStyle(.link)
          }
        }
      }.frame(maxWidth: .infinity, alignment: .leading)
      rowButtons(title, edit: edit, delete: delete)
    }
  }

  private func dates(_ start: String, _ end: String) -> String {
    [start, end].filter { !$0.isEmpty }.joined(separator: " - ")
  }

  private func editExperience(_ item: Experience) {
    sheet = SheetRequest(
      ItemSheet(
        title: "Work experience", item: item,
        fields: [
          SheetField("Title", \.title), SheetField("Company", \.company),
          SheetField("Location", \.location), SheetField("Start", \.start, "Jun 2026"),
          SheetField("End", \.end, "Oct 2026 or Present"),
          SheetField("Type", \.kind, "Internship"),
          SheetField("Description", \.summary, long: true),
        ]
      ) { store.profile.experience.upsert($0) })
  }

  private var experience: some View {
    Card(title: "Work experience", button: "Add", action: { editExperience(Experience()) }) {
      if store.profile.experience.isEmpty { empty("Add the jobs and internships you have had.") }
      ForEach(store.profile.experience) { item in
        entry(
          id: item.id, title: item.title, subtitle: item.company,
          chips: [item.location, dates(item.start, item.end), item.kind], summary: item.summary,
          edit: { editExperience(item) },
          delete: { store.profile.experience.removeAll { $0.id == item.id } })
      }
    }
  }

  private func editEducation(_ item: Education) {
    sheet = SheetRequest(
      ItemSheet(
        title: "Education", item: item,
        fields: [
          SheetField("School", \.school), SheetField("Degree", \.degree, "Bachelor of Science"),
          SheetField("Major", \.major), SheetField("Start", \.start, "Sep 2024"),
          SheetField("End", \.end, "May 2028"), SheetField("GPA", \.gpa),
        ]
      ) { store.profile.education.upsert($0) })
  }

  private var education: some View {
    Card(title: "Education", button: "Add", action: { editEducation(Education()) }) {
      if store.profile.education.isEmpty { empty("Add your school and degree.") }
      ForEach(store.profile.education) { item in
        entry(
          id: item.id, title: item.school,
          subtitle: [item.degree, item.major].filter { !$0.isEmpty }.joined(separator: ", "),
          chips: [dates(item.start, item.end), item.gpa.isEmpty ? "" : "GPA " + item.gpa],
          summary: "", edit: { editEducation(item) },
          delete: { store.profile.education.removeAll { $0.id == item.id } })
      }
    }
  }

  private func editProject(_ item: Project) {
    sheet = SheetRequest(
      ItemSheet(
        title: "Project", item: item,
        fields: [
          SheetField("Name", \.name), SheetField("Link", \.link, "https://"),
          SheetField("Start", \.start), SheetField("End", \.end),
          SheetField("Description", \.summary, long: true),
        ]
      ) { store.profile.projects.upsert($0) })
  }

  private var projects: some View {
    Card(title: "Projects", button: "Add", action: { editProject(Project()) }) {
      if store.profile.projects.isEmpty { empty("Add projects you would mention.") }
      ForEach(store.profile.projects) { item in
        entry(
          id: item.id, title: item.name, subtitle: item.link,
          chips: [dates(item.start, item.end)], summary: item.summary,
          edit: { editProject(item) },
          delete: { store.profile.projects.removeAll { $0.id == item.id } })
      }
    }
  }

  private func addSkill() {
    store.profile.addSkills(newSkill.components(separatedBy: ","))
    newSkill = ""
  }

  private var skills: some View {
    Card(title: "Skills") {
      WrapLayout {
        ForEach(store.profile.skillList, id: \.self) { skill in
          Button {
            store.profile.removeSkill(skill)
          } label: {
            Chip(text: skill + "  ✕")
          }.buttonStyle(.plain).accessibilityLabel("Remove " + skill)
        }
      }
      HStack {
        TextField("Add a skill", text: $newSkill, prompt: Text("Add a skill, then Return"))
          .labelsHidden().textFieldStyle(.roundedBorder).onSubmit(addSkill)
        Button("Add", action: addSkill).disabled(newSkill.clean.isEmpty)
      }
    }
  }

  private func editLink(_ item: ProfileLink) {
    sheet = SheetRequest(
      ItemSheet(
        title: "Link", item: item,
        fields: [
          SheetField("Name", \.label, "Portfolio"), SheetField("Address", \.url, "https://"),
        ]
      ) { store.profile.links.upsert($0) })
  }

  private var otherLinks: some View {
    Card(title: "Other links", button: "Add", action: { editLink(ProfileLink()) }) {
      if store.profile.links.isEmpty { empty("Portfolio, publications and the like.") }
      ForEach(store.profile.links) { item in
        HStack {
          Text(item.label).fontWeight(.semibold)
          Text(item.url).foregroundStyle(.secondary).lineLimit(1)
          Spacer()
          rowButtons(item.label, edit: { editLink(item) }) {
            store.profile.links.removeAll { $0.id == item.id }
          }
        }
      }
    }
  }

  private func editLanguage(_ item: Language) {
    sheet = SheetRequest(
      ItemSheet(
        title: "Language", item: item,
        fields: [SheetField("Language", \.name), SheetField("Level", \.level, "Native, Fluent")]
      ) { store.profile.languages.upsert($0) })
  }

  private var languages: some View {
    Card(title: "Languages", button: "Add", action: { editLanguage(Language()) }) {
      if store.profile.languages.isEmpty { empty("Add the languages you speak.") }
      ForEach(store.profile.languages) { item in
        HStack {
          Text(item.name).fontWeight(.semibold)
          Text(item.level).foregroundStyle(.secondary)
          Spacer()
          rowButtons(item.name, edit: { editLanguage(item) }) {
            store.profile.languages.removeAll { $0.id == item.id }
          }
        }
      }
    }
  }
}
