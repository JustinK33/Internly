import SwiftUI

// What auto fill is doing with one opening.
struct AutofillPanel: View {
  @Bindable var store: Store
  var job: Job
  var run: ApplyRun
  @State private var closing = false

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Auto fill").font(.title2.bold()).accessibilityAddTraits(.isHeader)
        Spacer()
        Button(run.isFinished ? "Close" : "Cancel") {
          // Closing a form you stepped through loses what is in it.
          if run.canFill && !run.isFinished { closing = true } else { cancel() }
        }.accessibilityHint(run.isFinished ? "" : "Closes the tab in Chrome")
          .confirmationDialog("Close the application in Chrome?", isPresented: $closing) {
            Button("Close the tab", role: .destructive) { cancel() }
          } message: {
            Text("Anything on the form that the site has not saved is lost.")
          }
      }
      HStack(spacing: 10) {
        if run.isWorking { ProgressView().controlSize(.small) }
        Text(title).font(.headline).foregroundStyle(color)
      }
      if !run.message.isEmpty { Text(run.message).foregroundStyle(.secondary) }
      if run.canFill && !run.isFinished {
        Button("Fill this page") { Task { await store.fillPage(job.id) } }
          .buttonStyle(.borderedProminent)
          .disabled(run.isWorking)
          .accessibilityHint("Fills the empty fields of the page open in Chrome")
      }
      if let seconds = run.submitInSeconds {
        HStack {
          Text("Submitting in \(seconds) second\(seconds == 1 ? "" : "s")").monospacedDigit()
          Button("Stop, I will submit") { Task { await store.stopCountdown(job.id) } }
            .keyboardShortcut(.cancelAction)
        }
      }
      list("Required, left for you", run.fields.filter(\.needsYou)) { $0.label }
      if !run.blockers.isEmpty && !run.isFinished {
        Text("Why it was not submitted").font(.headline)
        ForEach(run.blockers, id: \.self) { Text("• " + $0).font(.callout) }
      }
      let filled = run.fields.filter { $0.state == "filled" }
      if !filled.isEmpty {
        DisclosureGroup("\(filled.count) filled in") {
          VStack(alignment: .leading, spacing: 6) {
            ForEach(filled.indices, id: \.self) { i in
              HStack(alignment: .firstTextBaseline) {
                Text(filled[i].label).foregroundStyle(.secondary).lineLimit(2)
                Spacer(minLength: 12)
                Text(filled[i].value).lineLimit(2).multilineTextAlignment(.trailing)
              }.font(.callout)
            }
          }.padding(.top, 6)
        }
      }
      learned
    }.frame(maxWidth: .infinity, alignment: .leading).box(20)
  }

  private func cancel() { Task { await store.cancelAutofill(job.id) } }

  private var title: String {
    if run.canFill && run.status == "needs_you" && run.fields.isEmpty {
      return "Waiting for you in Chrome"
    }
    return switch run.status {
    case "queued": "Waiting to start"
    case "filling": run.canFill ? "Filling this page" : "Filling the form in Chrome"
    case "needs_you": "Needs you"
    case "ready": "Ready for your review"
    case "countdown": "Everything is filled"
    case "submitted": run.auto ? "Submitted automatically" : "Submitted"
    case "failed": "Could not fill this one"
    default: "Stopped"
    }
  }
  private var color: Color {
    switch run.status {
    case "submitted": .green
    case "needs_you", "countdown": .yellow
    case "failed": .orange
    default: .primary
    }
  }

  @ViewBuilder private func list(
    _ title: String, _ fields: [ApplyField], text: @escaping (ApplyField) -> String
  ) -> some View {
    if !fields.isEmpty && !run.isFinished {
      Text(title).font(.headline)
      ForEach(fields.indices, id: \.self) { i in
        // A consent question can be a page of legal text, the form itself has all of it.
        Text("• " + text(fields[i])).font(.callout).lineLimit(2).help(text(fields[i]))
      }
    }
  }

  @ViewBuilder private var learned: some View {
    if !run.learned.isEmpty && store.profile.autofill.saveAnswers == "ask" {
      Text("Save what you typed for next time?").font(.headline)
      let saved = Set(store.profile.answers.map { $0.question.key + $0.answer })
      ForEach(run.learned.indices, id: \.self) { i in
        let item = run.learned[i]
        HStack(alignment: .top) {
          VStack(alignment: .leading, spacing: 2) {
            Text(item.question).font(.callout.bold())
            Text(item.answer).font(.callout).foregroundStyle(.secondary).lineLimit(2)
          }
          Spacer()
          let done = saved.contains(item.question.key + item.answer)
          Button(done ? "Saved" : "Save") { store.remember(item) }.disabled(done)
        }
      }
    }
  }
}
