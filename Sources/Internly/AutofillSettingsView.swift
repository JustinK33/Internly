import SwiftUI

struct AutofillSettingsView: View {
  @Bindable var store: Store

  private var s: Binding<AutofillSettings> { $store.profile.autofill }
  private var submitting: Bool { store.profile.autofill.mode == "submit" }

  var body: some View {
    Card(title: "When a form is filled") {
      Picker("Mode", selection: s.mode) {
        Text("Stop for my review").tag("review")
        Text("Submit when safe").tag("submit")
      }.pickerStyle(.segmented).labelsHidden().fixedSize()
      note(
        submitting
          ? "Submits only when every condition below holds. A required consent or signature box always stops for you, and many forms have one."
          : "Fills the form and leaves it open. You check it and press Submit.")
      Toggle("Pause all auto fill", isOn: s.paused)
    }
    if submitting { submitConditions }
    Card(title: "Answers") {
      choice(
        "A required question it cannot answer", s.unknownRequired,
        [("ask", "Pause and ask me"), ("cancel", "Give up on that job")])
      choice(
        "An optional question it cannot answer", s.unknownOptional,
        [("blank", "Leave blank"), ("ask", "Ask me")])
      choice(
        "Essay questions", s.essays, [("leave", "Leave for me"), ("saved", "Use my saved answer")])
      choice(
        "New answers I type on a form", s.saveAnswers,
        [("ask", "Ask before saving"), ("always", "Always save"), ("never", "Never save")])
      choice(
        "Demographic questions", s.demographics,
        [("mine", "Use my answers"), ("decline", "Decline to answer"), ("blank", "Leave blank")])
      choice(
        "Previously worked there, or referred", s.previousEmployee,
        [("ask", "Ask me"), ("no", "Answer no")])
      row("How did you hear about us") {
        TextField("How did you hear about us", text: s.heardFrom, prompt: Text("Leave blank"))
          .labelsHidden().textFieldStyle(.roundedBorder)
      }
      Toggle("Replace what a site fills in from my resume with my profile", isOn: s.replacePrefill)
    }
    Card(title: "Salary and documents") {
      choice(
        "Posting shows a pay range", s.salaryRange,
        [
          ("low", "Ask for the low end"), ("midpoint", "Ask for the middle"),
          ("high", "Ask for the high end"),
        ])
      choice(
        "Posting shows no pay", s.salaryNoRange, [("target", "Use my target"), ("ask", "Ask me")])
      choice(
        "Range is below my lowest", s.belowMinimum,
        [("pause", "Stop and tell me"), ("minimum", "Ask for my lowest")])
      choice(
        "Cover letter", s.coverLetter,
        [("required", "Only when required"), ("always", "Whenever possible"), ("never", "Never")])
      Toggle("Send the resume that scores highest for each job", isOn: s.bestResume)
      note(
        "When off, or when a job has no description, your default resume is sent. Targets and lowest pay are set under Job preferences."
      )
    }
    Card(title: "Browser") {
      Stepper(
        "Wait up to \(store.profile.autofill.waitMinutes) minutes for me", value: s.waitMinutes,
        in: 5...120, step: 5)
      Toggle("Keep the tab open after it is submitted", isOn: s.keepBrowserOpen)
      Toggle("Keep site cookies between runs", isOn: s.keepCookies)
      Button("Clear cookies") { Task { await store.clearBrowserData() } }
        .disabled(store.runs.values.contains { !$0.isFinished })
    }
    Card(title: "After applying") {
      Toggle("Refuse a job I already applied to", isOn: s.blockDuplicates)
      Toggle("Notify me when a form needs my review", isOn: s.notify)
      Toggle("Mark as applied when a confirmation page appears", isOn: s.markApplied)
      Toggle("Keep a record of what was sent, on this Mac", isOn: s.keepRecords)
      Stepper(
        "Delete records after \(store.profile.autofill.recordDays) days", value: s.recordDays,
        in: 30...365, step: 30
      )
      .disabled(!store.profile.autofill.keepRecords)
      Button("Show the records") {
        NSWorkspace.shared.activateFileViewerSelecting([SentRecord.file(in: DataFolder.root)])
      }.disabled(!FileManager.default.fileExists(atPath: SentRecord.file(in: DataFolder.root).path))
    }
    Card(title: "Always true") {
      note(
        "Consent, certification and signature boxes are never ticked. Work authorization and demographics are never guessed. No accounts are created, no CAPTCHA is bypassed, and the browser is always visible."
      )
      Button("Reset to defaults") {
        // What you unlocked by applying stays unlocked.
        var fresh = AutofillSettings()
        fresh.unlockedSites = store.profile.autofill.unlockedSites
        store.profile.autofill = fresh
      }
    }
  }

  private var submitConditions: some View {
    Card(title: "Auto submit") {
      Text("Sites").fontWeight(.semibold)
      ForEach(AutofillSettings.sites, id: \.self) { site in
        let unlocked = store.profile.autofill.unlockedSites.contains(site)
        Toggle(
          isOn: Binding(
            get: { unlocked && store.profile.autofill.submitSites.contains(site) },
            set: { on in
              var sites = store.profile.autofill.submitSites.filter { $0 != site }
              if on { sites.append(site) }
              store.profile.autofill.submitSites = sites
            })
        ) {
          Text(site.capitalized)
          if !unlocked {
            note("Locked until one auto filled application you submit there is confirmed.")
          }
        }.disabled(!unlocked)
      }
      Stepper(
        "Countdown before submitting: \(store.profile.autofill.countdown) seconds",
        value: s.countdown, in: 5...60, step: 5)
      Stepper(
        "At most \(store.profile.autofill.dailyLimit) automatic submissions a day",
        value: s.dailyLimit, in: 1...20)
      Stepper(
        "Only when the resume score is at least \(store.profile.autofill.minScore)",
        value: s.minScore, in: 0...90, step: 5)
      Toggle("Stop if a salary or free text answer was used", isOn: s.holdGenerated)
    }
  }

  private func note(_ text: String) -> some View {
    Text(text).font(.callout).foregroundStyle(.secondary).fixedSize(
      horizontal: false, vertical: true)
  }

  private func row(_ label: String, @ViewBuilder control: () -> some View) -> some View {
    HStack {
      Text(label)
      Spacer()
      control().frame(width: 240)
    }
  }

  private func choice(_ label: String, _ value: Binding<String>, _ options: [(String, String)])
    -> some View
  {
    row(label) {
      Picker(label, selection: value) {
        ForEach(options, id: \.0) { Text($0.1).tag($0.0) }
      }.labelsHidden().frame(maxWidth: .infinity, alignment: .trailing)
    }
  }
}
