import AppKit
import Foundation

enum LogoResult: Equatable {
  case found(URL), notFound, cancelled  // cancelled is not a miss: it is tried again
}

// Company names go to Clearbit. Domains go to Google and to the company's own website, which is
// read once for its icon. Nothing else is sent.
actor Logos {
  static let shared = Logos()
  static let folder = DataFolder.root.appending(path: "logos")
  static let domains = [
    "ramp": "ramp.com", "stripe": "stripe.com", "figma": "figma.com", "datadog": "datadoghq.com",
    "notion": "notion.so", "linear": "linear.app", "openai": "openai.com",
    "cloudflare": "cloudflare.com", "google": "google.com", "meta": "meta.com",
    "microsoft": "microsoft.com", "apple": "apple.com", "amazon": "amazon.com",
    "vercel": "vercel.com", "airbnb": "airbnb.com", "coinbase": "coinbase.com",
    "discord": "discord.com", "robinhood": "robinhood.com", "duolingo": "duolingo.com",
    "databricks": "databricks.com", "mongodb": "mongodb.com",
  ]
  // Your own fixes, {"Company name": "domain.com"}. Kept out of the repo since it names
  // the places you applied.
  private let aliases: [String: String] = {
    let file = folder.deletingLastPathComponent().appending(path: "domains.json")
    let entries =
      (try? JSONDecoder().decode([String: String].self, from: Data(contentsOf: file))) ?? [:]
    return Dictionary(
      entries.map { (query($0.key).key, $0.value) }, uniquingKeysWith: { first, _ in first })
  }()

  static func file(_ company: String) -> URL { folder.appending(path: company.key + ".png") }

  static func query(_ company: String) -> String {
    company.replacingOccurrences(of: #"\([^)]*\)| / .*"#, with: "", options: .regularExpression)
      .clean
  }

  // Exact name or exact .com only: a letter is better than another company's logo.
  static func domain(_ company: String, in suggestions: Data) -> String? {
    struct Suggestion: Decodable { var name: String, domain: String }
    let key = query(company).key
    let all = (try? JSONDecoder().decode([Suggestion].self, from: suggestions)) ?? []
    return all.first { $0.domain == key + ".com" }?.domain
      ?? all.first { $0.name.key == key }?.domain
  }

  private static func get(_ base: String, _ query: [String: String]) async -> Data? {
    var url = URLComponents(string: base)!
    url.queryItems = query.map { URLQueryItem(name: $0.key, value: $0.value) }
    guard let (data, response) = try? await URLSession.shared.data(from: url.url!),
      (response as? HTTPURLResponse)?.statusCode == 200
    else { return nil }
    return data
  }

  // Icons a web page points to, best first: touch icons, then sized icons, then the share image.
  // Only https links on the company's own domain count.
  static func icons(in html: String, base: URL, domain: String) -> [URL] {
    var found = [(score: Int, url: URL)]()
    let tags = html.matches(#"<(?:link|meta)\b[^>]*>"#)
    for tag in tags {
      var attributes = [String: String]()
      for pair in tag.matches(#"([A-Za-z:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')"#) {
        let parts = pair.split(separator: "=", maxSplits: 1).map(String.init)
        guard parts.count == 2 else { continue }
        attributes[parts[0].trimmingCharacters(in: .whitespaces).lowercased()] =
          parts[1].trimmingCharacters(in: CharacterSet(charactersIn: "\"' "))
      }
      let rel = attributes["rel"]?.lowercased() ?? ""
      let size =
        attributes["sizes"].flatMap { Int($0.lowercased().split(separator: "x").first ?? "") }
      let score: Int
      if tag.lowercased().hasPrefix("<meta") {
        guard attributes["property"] == "og:image", attributes["content"] != nil else { continue }
        score = 1
      } else if rel.contains("apple-touch-icon") {
        score = 1000 + (size ?? 180)
      } else if rel.split(separator: " ").contains("icon") {
        guard attributes["sizes"]?.lowercased() != "any" else { continue }
        score = size ?? 16
      } else {
        continue
      }
      guard let link = attributes["href"] ?? attributes["content"],
        let url = URL(string: link, relativeTo: base)?.absoluteURL,
        url.scheme == "https", let host = url.host?.lowercased(),
        host == domain || host.hasSuffix("." + domain),
        !url.path.lowercased().hasSuffix(".svg")
      else { continue }
      found.append((score, url))
    }
    return found.sorted { $0.score > $1.score }.map(\.url)
  }

  private static func download(_ url: URL, limit: Int) async -> Data? {
    var request = URLRequest(url: url)
    request.timeoutInterval = 5
    guard let (data, response) = try? await URLSession.shared.data(for: request),
      (response as? HTTPURLResponse)?.statusCode == 200, data.count <= limit
    else { return nil }
    return data
  }

  private static func save(_ image: Data, to file: URL) -> Bool {
    // Only something that opens as a picture is kept.
    guard NSImage(data: image) != nil,
      (try? FileManager.default.createDirectory(
        at: folder, withIntermediateDirectories: true)) != nil,
      (try? image.write(to: file, options: .atomic)) != nil
    else { return false }
    return true
  }

  func find(_ company: String) async -> LogoResult {
    let key = company.key
    guard !key.isEmpty else { return .notFound }
    let file = Self.file(company)
    if FileManager.default.fileExists(atPath: file.path) { return .found(file) }
    let name = Self.query(company).key
    var domain = aliases[name] ?? Self.domains[name]
    if domain == nil,
      let data = await Self.get(
        "https://autocomplete.clearbit.com/v1/companies/suggest", ["query": Self.query(company)])
    {
      domain = Self.domain(company, in: data)
    }
    guard let domain else { return Task.isCancelled ? .cancelled : .notFound }
    // Google has no icon for some bare domains but does for their www host.
    for host in [domain, "www." + domain] {
      if let image = await Self.get(
        "https://www.google.com/s2/favicons", ["domain": host, "sz": "128"]),
        Self.save(image, to: file)
      {
        return .found(file)
      }
    }
    // The company's own page, for icons Google does not have.
    if let base = URL(string: "https://" + domain),
      let page = await Self.download(base, limit: 1_000_000),
      let html = String(data: page, encoding: .utf8) ?? String(data: page, encoding: .isoLatin1)
    {
      for icon in Self.icons(in: html, base: base, domain: domain).prefix(3) {
        if let image = await Self.download(icon, limit: 2_000_000), Self.save(image, to: file) {
          return .found(file)
        }
      }
    }
    return Task.isCancelled ? .cancelled : .notFound
  }
}
