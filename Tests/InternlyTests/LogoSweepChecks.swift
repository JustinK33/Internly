import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test func logoSweep() async { await verifyLogoSweep() }
#else
  @main enum LogoSweepRunner {
    static func main() async {
      await verifyLogoSweep()
      print("Logo sweep checks passed")
    }
  }
#endif

private actor Watch {
  var asked = [String](), active = 0, peak = 0
  func begin(_ name: String) { asked.append(name); active += 1; peak = max(peak, active) }
  func end() { active -= 1 }
}

@MainActor func verifyLogoSweep() async {
  // Icons on a page: touch icon first, only https on the company's own domain
  let base = URL(string: "https://acme.com/about/")!
  let page = """
    <head><meta property="og:image" content="https://acme.com/share.png">
    <link rel="icon" sizes="32x32" href="/f32.png"><link rel='icon' href='/small.ico'>
    <link rel="apple-touch-icon" sizes="180x180" href="touch.png">
    <link rel="icon" href="https://evil.example/x.png">
    <link rel="icon" href="http://acme.com/plain.png">
    <link rel="icon" href="https://cdn.acme.com/cdn.png" sizes="64x64">
    <link rel="icon" href="/logo.svg"><link rel="icon" sizes="any" href="/any.png">
    <link rel="icon" sizes="512x512" href="/big.png">
    <link rel="stylesheet" href="/s.css"></head>
    """
  let icons = Logos.icons(in: page, base: base, domain: "acme.com").map(\.absoluteString)
  precondition(
    icons == [
      "https://acme.com/about/touch.png", "https://acme.com/big.png", "https://cdn.acme.com/cdn.png",
      "https://acme.com/f32.png", "https://acme.com/small.ico", "https://acme.com/share.png",
    ], "\(icons)")
  precondition(Logos.icons(in: "not html <<< ", base: base, domain: "acme.com").isEmpty)
  precondition(Logos.icons(in: "", base: base, domain: "acme.com").isEmpty)

  // Companies: one record per name, a saved logo is found without a lookup
  var db = Library()
  func job(_ company: String) -> Job { Job(company: company, title: "SWE", session: "Summer 2027") }
  db.jobs = [job("Acme"), job("ACME "), job("Globex"), job("Initech"), job(" ")]
  db.syncCompanies(hasFile: { $0 == "Initech" })
  precondition(db.companies.count == 3, "\(db.companies.keys)")
  precondition(db.companies["initech"]?.logo == .found)
  precondition(db.pendingLogos == ["Acme", "Globex"], "\(db.pendingLogos)")
  db.companies["globex"]?.logo = .notFound
  db.syncCompanies(hasFile: { _ in false })
  precondition(db.pendingLogos == ["Acme"], "a failed company waits for the Retry button")
  db.jobs.append(job("Umbrella"))
  db.syncCompanies(hasFile: { _ in false })
  precondition(db.pendingLogos == ["Acme", "Umbrella"], "\(db.pendingLogos)")

  // An old file without the company list still loads
  let old = Data(#"{"jobs":[],"boards":"greenhouse:x:X"}"#.utf8)
  let loaded = try? JSONDecoder().decode(Library.self, from: old)
  precondition(loaded?.boards == "greenhouse:x:X" && loaded?.companies.isEmpty == true)
  let round = try? JSONDecoder().decode(Library.self, from: JSONEncoder().encode(db))
  precondition(round?.companies == db.companies)

  // The sweep: never more than 3 at once, each company asked once, results recorded
  let watch = Watch()
  let sweeper = LogoSweeper()
  var seen = [String: LogoResult]()
  let names = (1...10).map { "Company \($0)" }
  let looked = await sweeper.sweep(
    pending: { names },
    lookup: { name in
      await watch.begin(name)
      try? await Task.sleep(for: .milliseconds(30))
      await watch.end()
      return name.hasSuffix("3") ? .notFound : name.hasSuffix("4") ? .cancelled : .found(URL(filePath: "/x"))
    },
    record: { seen[$0] = $1 })
  let asked = await watch.asked, peak = await watch.peak
  precondition(looked == 10 && seen.count == 10 && Set(asked) == Set(names))
  precondition(peak == 3, "peak \(peak)")
  precondition(seen["Company 3"] == .notFound && seen["Company 4"] == .cancelled)

  // Asking during a sweep does not start a second one, it makes one more pass
  let second = LogoSweeper()
  let calls = Watch()
  var passes = 0
  async let first = second.sweep(
    pending: { passes += 1; return ["A"] },
    lookup: { name in
      await calls.begin(name)
      try? await Task.sleep(for: .milliseconds(150))
      await calls.end()
      return .found(URL(filePath: "/x"))
    },
    record: { _, _ in })
  try? await Task.sleep(for: .milliseconds(50))
  let during = await second.sweep(pending: { ["never"] }, lookup: { _ in .notFound }, record: { _, _ in })
  precondition(during == 0, "a second sweep must not run alongside")
  _ = await first
  let callNames = await calls.asked
  precondition(passes == 2 && !callNames.contains("never"), "passes \(passes)")
  let idle = await second.sweep(pending: { [] }, lookup: { _ in .notFound }, record: { _, _ in })
  precondition(idle == 0)
}
