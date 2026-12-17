import SwiftUI
import UserNotifications

// Using the scraper service from the app. The logic worth testing is in Service.swift.
enum ServiceSettings {
  static let defaultURL = "http://127.0.0.1:8765"
  static var enabled: Bool { UserDefaults.standard.bool(forKey: "service") }
  static var address: String { UserDefaults.standard.string(forKey: "serviceURL") ?? defaultURL }

  // Only this Mac: the service has no sign-in yet, so the app never sends it anywhere else.
  static func client(_ address: String = address) -> ServiceClient? {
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
    guard let client = ServiceSettings.client() else { return false }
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
      if !initial && !result.run.firstScan { await notify(fresh, visible: visible) }
      return true
    } catch ServiceError.unreachable {
      return false
    } catch {
      self.error = "The scraper service could not scan. \(error.localizedDescription)"
      return true
    }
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
    guard let client = ServiceSettings.client() else {
      error = "Use an address on this Mac, like \(ServiceSettings.defaultURL)."
      return false
    }
    let lines = db.boards.components(separatedBy: .newlines).map(\.clean).filter { !$0.isEmpty }
    do {
      try await client.setSources(lines)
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

  // Show the service's own list when the local one was never changed from the default.
  func loadBoards() async {
    guard db.boards == Scanner.defaults, let client = ServiceSettings.client(),
      let sources = try? await client.sources(), !sources.isEmpty
    else { return }
    db.boards = sources.map(\.line).joined(separator: "\n")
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
