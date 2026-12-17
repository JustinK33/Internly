import SwiftUI

// Finds logos for every company that has none, whenever the companies may have changed.
extension Store {
  func sweepLogos() {
    Task {
      let looked = await sweeper.sweep(
        pending: {
          db.syncCompanies()
          return db.pendingLogos
        },
        lookup: { await Logos.shared.find($0) },
        record: { name, result in
          switch result {
          case .found:
            db.companies[name.key]?.logo = .found
            db.companies[name.key]?.tried = Date()
            LogoBoard.shared.version += 1
          case .notFound:
            db.companies[name.key]?.logo = .notFound
            db.companies[name.key]?.tried = Date()
          case .cancelled: break
          }
        })
      if looked > 0 { save() }
    }
  }

  var logosMissing: Int { db.companies.values.filter { $0.logo == .pending }.count }
  var logosNotFound: Int { db.companies.values.filter { $0.logo == .notFound }.count }

  // The only way a company that failed is tried again.
  func retryLogos() {
    for key in db.companies.keys where db.companies[key]?.logo == .notFound {
      db.companies[key]?.logo = .pending
    }
    sweepLogos()
  }
}

extension Store {
  // Once a day: delete openings nobody acted on that are older than a week.
  func cleanUp() {
    guard db.cleanupDue() else { return }
    let removed = db.removeStale()
    save(removed > 0 ? "Removed \(removed) openings older than a week" : "")
  }
}
