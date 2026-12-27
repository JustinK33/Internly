import SwiftUI
import UniformTypeIdentifiers

struct ProfileView: View {
  @Bindable var store: Store
  @State var choosing = false

  var body: some View {
    // The title sits inside the form, so it lines up with the cards at any window width.
    Form {
      Section {
        HStack {
          Text(store.profile.defaultDocument(.resume)?.name ?? "No resume yet")
          Spacer()
          if let resume = store.profile.defaultDocument(.resume) {
            Button("Open") { NSWorkspace.shared.open(DataFolder.root.appending(path: resume.path)) }
          }
          Button("Choose PDF or Word file…") { choosing = true }
        }
      } header: {
        VStack(alignment: .leading, spacing: 16) {
          Text("Profile").heading()
          Text("Used to fill applications for you. It stays on this Mac.").font(.body)
            .foregroundStyle(.secondary)
          Text("Resume")
        }
      }
      Section("Personal") { rows(ProfileField.contact + ProfileField.address + ProfileField.links) }
      Section {
        rows(ProfileField.authorization + ProfileField.demographics)
      } header: {
        Text("Work eligibility and demographics")
      } footer: {
        Text("Never guessed. Anything left blank stays blank on the application.")
      }
      Section {
        rows(ProfileField.pay)
      } header: {
        Text("Expected pay")
      } footer: {
        Text("For postings that show no pay. When a posting shows its pay, that is used.")
      }
      Section("Skills") {
        TextField(
          "Skills", text: $store.profile.skills, prompt: Text("Python, Swift, PostgreSQL"),
          axis: .vertical
        ).lineLimit(2...6).labelsHidden()
      }
      ForEach($store.profile.experience) { $item in
        Section(item.company.isEmpty ? "Experience" : "Experience · " + item.company) {
          TextField("Title", text: $item.title)
          TextField("Company", text: $item.company)
          TextField("Location", text: $item.location)
          TextField("Start", text: $item.start, prompt: Text("Jun 2026"))
          TextField("End", text: $item.end, prompt: Text("Oct 2026 or Present"))
          TextField("Type", text: $item.kind, prompt: Text("Internship"))
          VStack(alignment: .leading, spacing: 8) {
            Text("Description")
            TextField(
              "Description", text: $item.summary, prompt: Text("What you did"), axis: .vertical
            ).lineLimit(3...12).labelsHidden().multilineTextAlignment(.leading)
          }
          Button("Remove", role: .destructive) {
            store.profile.experience.removeAll { $0.id == item.id }
          }
        }
      }
      Section { Button("Add experience") { store.profile.experience.append(Experience()) } }
      ForEach($store.profile.education) { $item in
        Section(item.school.isEmpty ? "Education" : "Education · " + item.school) {
          TextField("School", text: $item.school)
          TextField("Degree", text: $item.degree, prompt: Text("Bachelor of Science"))
          TextField("Major", text: $item.major)
          TextField("Start", text: $item.start, prompt: Text("Sep 2024"))
          TextField("End", text: $item.end, prompt: Text("May 2028"))
          TextField("GPA", text: $item.gpa)
          Button("Remove", role: .destructive) {
            store.profile.education.removeAll { $0.id == item.id }
          }
        }
      }
      Section { Button("Add education") { store.profile.education.append(Education()) } }
    }.formStyle(.grouped).scrollContentBackground(.hidden)
      .onChange(of: store.profile) { store.saveProfile() }
      .fileImporter(
        isPresented: $choosing,
        allowedContentTypes: [.pdf] + ["doc", "docx"].compactMap { UTType(filenameExtension: $0) }
      ) { result in
        do {
          let url = try result.get()
          let scoped = url.startAccessingSecurityScopedResource()
          defer { if scoped { url.stopAccessingSecurityScopedResource() } }
          try store.profile.addDocument(url, as: .resume, in: DataFolder.root)
        } catch { store.error = "The resume could not be added. " + error.localizedDescription }
      }
  }

  @ViewBuilder func rows(_ list: [ProfileField]) -> some View {
    ForEach(list) { field in
      let value = Binding(
        get: { store.profile.fields[field.id] ?? "" },
        set: { store.profile.fields[field.id] = $0 })
      if field.choices.isEmpty {
        TextField(field.label, text: value, prompt: Text("Add"))
      } else {
        Picker(field.label, selection: value) {
          Text("Not set").tag("")
          ForEach(field.choices, id: \.self) { Text($0).tag($0) }
        }
      }
    }
  }
}
