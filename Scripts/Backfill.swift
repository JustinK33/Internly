import Foundation

// Fetches logos for every tracked company. Reads the library and never writes it.
@main enum Backfill {
  static func main() async throws {
    let file = URL.applicationSupportDirectory.appending(path: "Internly/state.json")
    let library = try JSONDecoder().decode(Library.self, from: Data(contentsOf: file))
    let companies = Set(library.jobs.filter { $0.stage != nil }.map(\.company)).sorted()
    var missing = [String]()
    var remaining = companies.makeIterator()
    await withTaskGroup(of: String?.self) { group in
      func add() {
        guard let company = remaining.next() else { return }
        group.addTask {
          if case .found = await Logos.shared.find(company) { return nil }
          return company
        }
      }
      for _ in 0..<6 { add() }
      for await miss in group {
        if let miss { missing.append(miss) }
        add()
      }
    }
    print("\(companies.count - missing.count) of \(companies.count) logos in \(Logos.folder.path)")
    if !missing.isEmpty { print("Missing: " + missing.sorted().joined(separator: ", ")) }
  }
}
