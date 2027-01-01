import Foundation
import UserNotifications

// Starting auto fill for an opening and following it to the end.
extension Store {
  static func applyService() -> ServiceProcess {
    let outer = ProcessInfo.processInfo.environment
    var environment = ["APPLY_DB": DataFolder.root.appending(path: "apply.db").path]
    // Chrome needs these, the service gets nothing else of ours.
    for key in ["HOME", "TMPDIR", "PATH", "USER"] { environment[key] = outer[key] }
    // For trying auto fill on real postings without sending anything.
    if outer["INTERNLY_APPLY_DRY_RUN"] == "1" { environment["APPLY_DRY_RUN"] = "1" }
    return ServiceProcess.bundled("apply", environment: environment)
  }

  private func applyClient() async throws -> ServiceClient {
    await applying.start()
    guard let client = applying.client else {
      if case .failed(let why) = applying.state { throw ServiceError.failed(why) }
      throw ServiceError.unreachable
    }
    return client
  }

  func autofill(_ job: Job) async {
    if let run = runs[job.id], !run.isFinished { return }
    let settings = profile.autofill
    if settings.paused {
      error = "Auto fill is paused. Turn it back on under Profile, Autofill."
      return
    }
    if settings.blockDuplicates && (job.applied != nil || job.stage.map { $0 != .pending } == true)
    {
      error = "You already applied to this job."
      return
    }
    appliedRuns.remove(job.id)
    runs[job.id] = ApplyRun(id: "", status: "queued", message: "Starting…")
    do {
      if job.needsCheck, !(await Scanner.verify(job)) {
        throw ServiceError.failed("The posting could not be verified. Refresh and try again.")
      }
      await loadDescription(job)  // which resume to send depends on it
      var resume = profile.defaultDocument(.resume)
      var score: Int?
      let about = self.about(job)
      if !about.clean.isEmpty, let top = try? await rankResumes(against: about).first,
        top.result.score != nil
      {
        resume = top.resume
        score = top.result.score
      }
      let client = try await applyClient()
      let request = try ApplyRequest(
        job: job, profile: profile, root: DataFolder.root, resume: resume, score: score)
      await follow(try await client.startApplication(request), job: job, client: client)
    } catch ServiceError.failed(let why) {
      runs[job.id] = ApplyRun(id: "", status: "failed", message: why)
    } catch {
      runs[job.id] = ApplyRun(
        id: "", status: "failed", message: "The apply service did not answer.")
    }
  }

  private func follow(_ first: ApplyRun, job: Job, client: ServiceClient) async {
    var run = first
    var misses = 0
    while !run.isFinished {
      // Cancelled from the panel.
      guard runs[job.id] != nil else { return }
      runs[job.id] = run
      try? await Task.sleep(for: .seconds(1))
      // The run then ends, which keeps the record of what was sent.
      if appliedRuns.contains(job.id) && !AutofillSettings.sites.contains(run.site),
        (try? await client.markApplied(run.id)) != nil
      {
        appliedRuns.remove(job.id)
      }
      do {
        let next = try await client.application(run.id)
        // A form you step through says so once, when it opens. After that you are in Chrome.
        // An emailed code can turn up on a run already waiting for you, so it has its own test.
        let changed =
          next.status != run.status && (next.status == "ready" || next.status == "needs_you")
          && !run.canFill
        if changed || (next.asksForCode && !run.asksForCode) {
          await tell(job, next)
        }
        run = next
        misses = 0
      } catch {
        misses += 1
        if misses > 5 {
          run.status = "failed"
          run.message = "Lost contact with the apply service."
        }
      }
    }
    guard runs[job.id] != nil else { return }
    finish(run, job: job)
    try? await client.deleteApplication(run.id)  // nothing about it stays in the service
  }

  private func tell(_ job: Job, _ run: ApplyRun) async {
    guard profile.autofill.notify else { return }
    let content = UNMutableNotificationContent()
    content.title =
      run.asksForCode
      ? "Check your email for a code"
      : run.canFill ? "Sign in to continue" : "Ready for your review"
    content.body = job.company + " · " + job.title
    content.sound = .default
    let center = UNUserNotificationCenter.current()
    guard (try? await center.requestAuthorization(options: [.alert, .sound])) == true else {
      return
    }
    try? await center.add(
      UNNotificationRequest(identifier: run.id, content: content, trigger: nil))
  }

  func finish(_ run: ApplyRun, job: Job) {
    var run = run
    // A cancelled run comes back emptied, so keep what was typed while it was open.
    if run.learned.isEmpty { run.learned = runs[job.id]?.learned ?? [] }
    runs[job.id] = run
    if profile.autofill.saveAnswers == "always" { for item in run.learned { remember(item) } }
    guard run.status == "submitted" else { return }
    profile.autofill.unlock(run.site)
    if profile.autofill.keepRecords {
      let record = SentRecord(
        date: Date(), company: job.company, title: job.title, link: job.link,
        automatic: run.auto,
        answers: run.fields.filter { $0.state == "filled" }.map {
          .init(label: $0.label, value: $0.value)
        })
      do {
        try SentRecord.add(record, keep: profile.autofill.recordDays, in: DataFolder.root)
      } catch { self.error = error.localizedDescription }
    }
    if profile.autofill.markApplied { move(job.id, .applied) }
  }

  // A site filled for review only may show no confirmation Internly knows, so this ends its run,
  // also when the form is still being filled. See follow.
  func markApplied(_ job: Job) {
    move(job.id, .applied)
    if runs[job.id].map({ !$0.isFinished }) ?? false { appliedRuns.insert(job.id) }
  }

  func remember(_ item: Learned) {
    var answer =
      profile.answers.first { $0.question.key == item.question.key }
      ?? Answer(question: item.question)
    answer.answer = item.answer
    profile.answers.upsert(answer)
  }

  func fillPage(_ jobID: UUID) async {
    guard let run = runs[jobID], run.canFill, let client = applying.client else { return }
    do { runs[jobID] = try await client.fillPage(run.id) } catch {
      self.error = AutofillSupport.fillFailure(error)
    }
  }

  func stopCountdown(_ jobID: UUID) async {
    guard let run = runs[jobID], let client = applying.client else { return }
    if let held = try? await client.holdApplication(run.id) { runs[jobID] = held }
  }

  func cancelAutofill(_ jobID: UUID) async {
    guard let run = runs.removeValue(forKey: jobID), !run.id.isEmpty else { return }
    try? await applying.client?.deleteApplication(run.id)
  }
}
