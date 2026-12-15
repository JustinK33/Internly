import Foundation

// Company names go to Clearbit and domains to Google. Nothing else is sent.
actor Logos {
  static let shared = Logos()
  static let folder = URL.applicationSupportDirectory.appending(path: "Internly/logos")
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
  private var missed = Set<String>()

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

  func fetch(_ company: String) async -> URL? {
    let key = company.key
    guard !key.isEmpty else { return nil }
    let file = Self.file(company)
    if FileManager.default.fileExists(atPath: file.path) { return file }
    guard !missed.contains(key) else { return nil }
    let name = Self.query(company).key
    var domain = aliases[name] ?? Self.domains[name]
    if domain == nil,
      let data = await Self.get(
        "https://autocomplete.clearbit.com/v1/companies/suggest", ["query": Self.query(company)])
    {
      domain = Self.domain(company, in: data)
    }
    // Google has no icon for some bare domains but does for their www host.
    for host in domain.map({ [$0, "www." + $0] }) ?? [] {
      if let image = await Self.get(
        "https://www.google.com/s2/favicons", ["domain": host, "sz": "128"]),
        (try? FileManager.default.createDirectory(
          at: Self.folder, withIntermediateDirectories: true)) != nil,
        (try? image.write(to: file, options: .atomic)) != nil
      {
        return file
      }
    }
    // A view that scrolled away cancels its request, which is not a miss.
    if !Task.isCancelled { missed.insert(key) }
    return nil
  }
}
