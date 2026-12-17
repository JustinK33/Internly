import SwiftUI
import UserNotifications

// Using the scraper service from the app. The logic worth testing is in Service.swift.
enum ServiceSettings {
  static let exampleURL = "http://127.0.0.1:8765"
  // On unless the user turned it off.
  static var enabled: Bool { UserDefaults.standard.object(forKey: "service") as? Bool ?? true }
  // Empty means the service Internly starts itself. Anything else is one started by hand.
  static var address: String { UserDefaults.standard.string(forKey: "serviceURL") ?? "" }

  // Only this Mac: the service has no sign-in yet, so the app never sends it anywhere else.
  static func client(_ address: String) -> ServiceClient? {
    guard let url = URL(string: address.clean), url.scheme == "http",
      ["127.0.0.1", "localhost"].contains(url.host)
    else { return nil }
    return ServiceClient(baseURL: url)
  }
}

extension Store {
  // True if the service took care of the scan, including when it answered with an error.
  // False if it could not be reached, so the built-in scanner should run instead.
  func scanWithService() async -> Bool {
    guard let client = await serviceClient() else { return false }
    await syncBoards(with: client)
    let initial = db.lastScan == nil
    do {
      let result = try await client.scan { done, count in
        await MainActor.run { self.progress = "\(done)/\(count) boards" }
      }
      let fresh = db.apply(service: result.jobs, readOK: result.readOK)
      db.lastScan = Date()
      let visible = db.openings
      let matched = visible.filter { result.readOK.contains($0.source) }.count
      db.lastReport =
        "\(result.run.checked) postings checked across \(result.readOK.count) boards. \(matched) unique matches."
      if !result.run.failed.isEmpty {
        db.lastReport += " Unavailable: " + result.run.failed.sorted().joined(separator: ", ")
      }
      save()
      sweepLogos()
      if !initial && !result.run.firstScan { await notify(fresh, visible: visible) }
      return true
    } catch ServiceError.unreachable {
      return false
    } catch {
      self.error = "The scraper service could not scan. \(error.localizedDescription)"
      return true
    }
  }

  // The service Internly runs itself, or the one at the address under Advanced.
  // Nil if there is none, and the reason is kept in `serviceNote`.
  func serviceClient() async -> ServiceClient? {
    let address = ServiceSettings.address.clean
    if !address.isEmpty {
      guard let client = ServiceSettings.client(address) else {
        serviceNote = "The service address must be on this Mac, like \(ServiceSettings.exampleURL)."
        return nil
      }
      return client
    }
    await service.start()
    if let client = service.client { return client }
    if case .failed(let reason) = service.state { serviceNote = reason }
    return nil
  }

  func notify(_ fresh: [Job], visible: [Job]) async {
    guard UserDefaults.standard.bool(forKey: "alerts") else { return }
    let visibleIDs = Set(visible.map(\.id))
    for job in fresh where visibleIDs.contains(job.id) {
      let content = UNMutableNotificationContent()
      content.title = job.company + " · " + job.title
      content.body = job.session + " · " + job.location + " · " + job.pay
      try? await UNUserNotificationCenter.current().add(
        UNNotificationRequest(identifier: job.id.uuidString, content: content, trigger: nil))
    }
  }

  // Send the board list to the service. False if it was refused, with the reason in `error`, and
  // the scan should not go ahead. If it is not running, that is fine: the built-in scanner takes
  // over and uses the local list.
  func sendBoards() async -> Bool {
    guard let client = await serviceClient() else { return true }
    do {
      try await client.setSources(boardLines)
      return true
    } catch ServiceError.invalid(let bad) {
      error = "The service did not accept these boards: " + bad.joined(separator: ", ")
    } catch ServiceError.unreachable {
      return true
    } catch {
      self.error = "The scraper service refused the board list. \(error.localizedDescription)"
    }
    return false
  }

  var boardLines: [String] {
    db.boards.components(separatedBy: .newlines).map(\.clean).filter { !$0.isEmpty }
  }

  // Once per run: a fresh service database holds the default boards, so a list the user changed
  // here is sent over. A list changed on the service side is shown here instead.
  func syncBoards(with client: ServiceClient) async {
    guard !boardsSynced, let list = try? await client.boardList() else { return }
    switch BoardSync.decide(
      serviceIsDefault: list.isDefault, local: db.boards, defaults: Scanner.defaults)
    {
    case .send: guard (try? await client.setSources(boardLines)) != nil else { return }
    case .adopt: db.boards = list.sources.map(\.line).joined(separator: "\n")
    case .keep: break
    }
    boardsSynced = true
  }
}

extension ServiceError: LocalizedError {
  var errorDescription: String? {
    switch self {
    case .unreachable: "It is not running."
    case .invalid(let bad): "Not accepted: " + bad.joined(separator: ", ")
    case .failed(let reason): reason.prefix(1).uppercased() + reason.dropFirst() + "."
    }
  }
}
