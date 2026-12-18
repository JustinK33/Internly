import Foundation

enum Rules {
  static func category(_ title: String) -> String? {
    guard title.has(#"\b(intern(ship|s)?|co[ -]?op)\b"#),
      !title.has(
        #"\b(android|ios|mobile|embedded|firmware|hardware|postdoc|sales|marketing|mba|product manager|ph\.?d|masters only)\b"#
      )
    else { return nil }
    for (name, pattern) in categories where title.has(pattern) { return name }
    return nil
  }
  static let categories = [
    ("Quantitative", #"quant(itative)? (developer|engineer|research|trading|trader)"#),
    ("Data science", "data scien"), ("Data engineering", "data (engineer|infrastructure|platform)"),
    ("AI & ML", #"\b(ai\b|ml\b|artificial intelligence|machine learning|applied scien)"#),
    ("Cloud", "cloud"), ("DevOps", #"devops|site reliability|\bsre\b|infrastructure engineer"#),
    ("Security", "security engineer|cybersecurity"), ("Platform", "platform engineer"),
    ("Product", "product engineer"),
    ("Software", #"software|developer|back[ -]?end|front[ -]?end|full[ -]?stack|\bswe\b"#),
  ]
  static func term(_ text: String, now: Date) -> String? {
    let cal = Calendar.current
    let pattern =
      #"\b(?:(?:winter|spring|summer|fall|autumn)[\s,/–-]+20\d\d|20\d\d[\s,/–-]+(?:winter|spring|summer|fall|autumn))\b"#
    for (i, line) in text.components(separatedBy: .newlines).enumerated() where line.has(pattern) {
      if i > 0
        && line.has(#"graduat|class of|return(?:ing)? to (school|university)|degree (?:by|in)"#)
      {
        continue
      }
      for match in line.matches(pattern) {
        guard let year = match.matches(#"20\d\d"#).first, let y = Int(year), y >= 2027,
          let season = match.matches("[a-z]+").first?.capitalized
        else { continue }
        let month = ["Winter": 1, "Spring": 3, "Summer": 6, "Fall": 9, "Autumn": 9][season] ?? 1
        if let date = cal.date(from: DateComponents(year: y, month: month, day: 1)), date > now {
          return "\(season) \(y)"
        }
      }
      if i == 0 { return nil }
    }
    return nil
  }
  static func salary(_ raw: String) -> String? {
    guard !raw.has(#"\bunpaid\b|volunteer only"#) else { return nil }
    let pattern =
      #"\$\s?[\d,.]+k?(?:\s*(?:-|–|\x{2014}|to)\s*\$?\s?[\d,.]+k?)?\s*(?:(?:/|per |an? )\s*)?(?:hours?|hrs?|h\b|hourly|months?|mo\b|weeks?|year|yr|annual(?:ly)?)"#
    let hourly =
      #"\bhourly\b[^$\d.]{0,80}(\$\s*\d{1,3}(?:\.\d{1,2})?(?:\s*(?:-|–|to)\s*\$?\s*\d{1,3}(?:\.\d{1,2})?)?)(?![\d,.]|\s*(?:/|per))"#
    let monthly = #"\bmonthly (?:base )?(?:salary|pay|rate)\b[^$\d.]{0,40}(\$[\d,]+(?:\.\d+)?)"#
    let normalized = raw.replacingOccurrences(
      of: monthly, with: "$1/month", options: [.caseInsensitive, .regularExpression]
    )
    .replacingOccurrences(of: " USD per ", with: " per ", options: .caseInsensitive)
    .replacingOccurrences(
      of: hourly, with: "$1/hr", options: [.caseInsensitive, .regularExpression])
    for m in normalized.matches(pattern) {
      let amounts = m.matches(#"\d[\d,.]*k?"#).compactMap { s -> Double? in
        let n = Double(
          s.lowercased().replacingOccurrences(of: ",", with: "").replacingOccurrences(
            of: "k", with: ""))
        return n.map { $0 * (s.lowercased().hasSuffix("k") ? 1000 : 1) }
      }
      let factor: Double =
        m.has("month|mo$") ? 2080 / 12 : m.has("week") ? 40 : m.has("year|yr|annual") ? 2080 : 1
      if (amounts.max() ?? 0) / factor >= 17 { return m }
    }
    if normalized.has(pattern) { return nil }
    if raw.has(
      #"\bpaid (summer |full.time )?(internship|co.op|position|role)|interns (are|will be) paid|competitive (salary|pay)|paid hourly"#
    ) {
      return "Paid - amount undisclosed"
    }
    return nil
  }
  static func undergraduate(_ s: String) -> Bool {
    guard s.has(#"undergrad|bachelor|\bb\.?s\.?\b"#),
      !s.has(
        #"(ph\.?d|master.?s|graduate students?) only|must (?:be )?(?:pursuing|enrolled in) (?:a )?(?:master|phd)"#
      )
    else { return false }
    let graduation = s.components(separatedBy: .newlines).filter {
      $0.has(#"graduat(ing|ion|e (in|between|by))"#)
    }.joined(separator: " ")
    let years = graduation.matches(#"\b20\d\d\b"#).compactMap(Int.init)
    if years.count == 1, let year = years.first, year < 2028, graduation.has("or later|or after") {
      return true
    }
    if let min = years.min(), let max = years.max(), !(min...max).contains(2028) { return false }
    return !graduation.has(#"(?:december|fall|august) 2028 (?:or later|through|to)"#)
  }
  static func us(_ s: String) -> Bool {
    !s.has(#"canada|india\b|united kingdom|london|australia|germany|ireland|toronto"#)
      && s.has(
        #"\b(united states|usa|us|u\.s\.a?|nyc|sf|new york|san francisco|seattle|boston|chicago|austin|palo alto|mountain view)\b|,\s*(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)\b"#
      )
  }
}
extension String {
  var plain: String {
    replacingOccurrences(of: "&lt;", with: "<").replacingOccurrences(of: "&gt;", with: ">")
      .replacingOccurrences(
        of: #"</(p|li|div)>|<br\s*/?>"#, with: "\n", options: .regularExpression
      )
      .replacingOccurrences(of: "<[^>]*>", with: " ", options: .regularExpression)
      .replacingOccurrences(of: "&amp;", with: "&").replacingOccurrences(of: "&nbsp;", with: " ")
      .replacingOccurrences(of: "&#39;", with: "'").replacingOccurrences(of: "&ndash;", with: "–")
      .replacingOccurrences(of: "&mdash;", with: "–").replacingOccurrences(of: "&quot;", with: "\"")
      .replacingOccurrences(of: #"[ \t]+"#, with: " ", options: .regularExpression).clean
  }
}
struct Scan: Sendable {
  var jobs = [Job](), success = Set<String>(), failed = [String](), checked = 0
}
enum Scanner {
  static let originalBoards = """
    ashby:ramp:Ramp
    ashby:openai:OpenAI
    ashby:linear:Linear
    ashby:notion:Notion
    ashby:vercel:Vercel
    ashby:cursor:Cursor
    greenhouse:stripe:Stripe
    greenhouse:figma:Figma
    greenhouse:datadog:Datadog
    greenhouse:cloudflare:Cloudflare
    greenhouse:airbnb:Airbnb
    greenhouse:robinhood:Robinhood
    greenhouse:affirm:Affirm
    greenhouse:coinbase:Coinbase
    greenhouse:discord:Discord
    greenhouse:databricks:Databricks
    greenhouse:mongodb:MongoDB
    greenhouse:duolingo:Duolingo
    greenhouse:lyft:Lyft
    greenhouse:janestreet:Jane Street
    greenhouse:twosigma:Two Sigma
    greenhouse:verkada:Verkada
    greenhouse:andurilindustries:Anduril
    greenhouse:spaceX:SpaceX
    greenhouse:hudsonrivertrading:Hudson River Trading
    """
  // The boards that have produced something. The rest are in docs/scraper-service/boards-pruned.txt.
  static let defaults = """
    ashby:notion:Notion
    greenhouse:affirm:Affirm
    greenhouse:verkada:Verkada
    greenhouse:andurilindustries:Anduril
    ashby:amplify:Amplify
    ashby:astro-mechanica:Astro Mechanica
    ashby:benchling:Benchling
    ashby:ctgt:CTGT
    ashby:gecko-robotics:Gecko Robotics
    ashby:hadrian-automation:Hadrian
    ashby:integrate:Integrate
    ashby:quadrillion-labs:Quadrillion
    ashby:qumulo:Qumulo
    ashby:rivianvw.tech:Rivian and Volkswagen Group Technologies
    ashby:scout-ai:Scout AI
    ashby:shield:Shield AI
    ashby:skydio:Skydio
    ashby:winklevosscapital:Winklevoss Capital
    greenhouse:addepar1:Addepar
    greenhouse:asteraearlycareer2027:Astera Labs
    greenhouse:astranis:Astranis
    greenhouse:c3ascend:C3.ai
    greenhouse:chicagotradingcampus:Chicago Trading Company
    greenhouse:courierhealth:Courier Health
    greenhouse:cssmerge:Atoms
    greenhouse:ctccampusboard:Chicago Trading Company
    greenhouse:dvtrading:DV Trading
    greenhouse:freeformfuturecorp:Freeform
    greenhouse:gardacp:Garda Capital Partners
    greenhouse:hpiq:HP IQ
    greenhouse:icapitalnetwork:iCapital Network
    greenhouse:muonspace:Muon Space
    greenhouse:nationallifeinsurancecompany:National Life
    greenhouse:rocketlab:Rocket Lab Corporation
    greenhouse:sharkninjaoperatingllc:SharkNinja
    greenhouse:tanium:Tanium
    greenhouse:thenuclearcompany:The Nuclear Company
    greenhouse:vardaspace:Varda Space
    lever:veeva:Veeva Systems
    lever:zoox:Zoox
    """
  // The list before it was pruned. A list still equal to it moves to `defaults`.
  static let formerDefaults = """
    ashby:ramp:Ramp
    ashby:openai:OpenAI
    ashby:linear:Linear
    ashby:notion:Notion
    greenhouse:stripe:Stripe
    greenhouse:figma:Figma
    greenhouse:datadog:Datadog
    greenhouse:cloudflare:Cloudflare
    greenhouse:airbnb:Airbnb
    greenhouse:robinhood:Robinhood
    greenhouse:affirm:Affirm
    greenhouse:coinbase:Coinbase
    greenhouse:discord:Discord
    greenhouse:databricks:Databricks
    greenhouse:mongodb:MongoDB
    greenhouse:duolingo:Duolingo
    greenhouse:lyft:Lyft
    greenhouse:janestreet:Jane Street
    greenhouse:verkada:Verkada
    greenhouse:andurilindustries:Anduril
    greenhouse:spaceX:SpaceX
    ashby:Etched:Etched
    ashby:G2:G2
    ashby:Sierra:Sierra
    ashby:Talos-Trading:Talos
    ashby:allen-control-systems:Allen Control Systems
    ashby:american-housing:The American Housing Corporation
    ashby:amplify:Amplify
    ashby:anthelioncap:Anthelion Capital
    ashby:apex-technology-inc:Apex
    ashby:astro-mechanica:Astro Mechanica
    ashby:basecamp-research:Basecamp Research
    ashby:bayesianhealth:Bayesian Health
    ashby:bedrock-robotics:Bedrock Robotics
    ashby:benchling:Benchling
    ashby:crusoe:Crusoe
    ashby:ctgt:CTGT
    ashby:cyvl:Cyvl
    ashby:fab2:Fab2
    ashby:first-resonance:First Resonance
    ashby:gecko-robotics:Gecko Robotics
    ashby:goaly:Goaly
    ashby:hadrian-automation:Hadrian
    ashby:heliux:Heliux
    ashby:ibotta:ibotta
    ashby:illumio:Illumio
    ashby:integrate:Integrate
    ashby:keyrock:Keyrock
    ashby:kira:Kira Learning
    ashby:netic:Netic
    ashby:nexus-cognitive:Nexus Cognitive Technologies
    ashby:pangramlabs:Pangram Labs
    ashby:phoebe-work:Phoebe
    ashby:podium-automation:Podium Automation
    ashby:pylon-labs:Pylon
    ashby:quadrillion-labs:Quadrillion
    ashby:qumulo:Qumulo
    ashby:regent:REGENT
    ashby:reliable-robotics:Reliable Robotics
    ashby:rescale:Rescale
    ashby:rivianvw.tech:Rivian and Volkswagen Group Technologies
    ashby:saronic:Saronic
    ashby:scout-ai:Scout AI
    ashby:semgrep:Semgrep
    ashby:shield:Shield AI
    ashby:skydio:Skydio
    ashby:standinsurance:Stand Insurance
    ashby:starfish-space-inc:Starfish Space
    ashby:telus-digital:TELUS Digital
    ashby:teza-technologies:Teza Technologies
    ashby:the-exploration-company:The Exploration Company
    ashby:vital-lyfe:Vital Lyfe
    ashby:wayve:Wayve
    ashby:winklevosscapital:Winklevoss Capital
    greenhouse:addepar1:Addepar
    greenhouse:appian:Appian
    greenhouse:arcboatcompany:Arc
    greenhouse:asteraearlycareer2027:Astera Labs
    greenhouse:astranis:Astranis
    greenhouse:attainpartners:Attain Partners
    greenhouse:axq:AXQ Capital
    greenhouse:bandwidth:Bandwidth
    greenhouse:biohub:Biohub
    greenhouse:c3ascend:C3.ai
    greenhouse:chicagotradingcampus:Chicago Trading Company
    greenhouse:courierhealth:Courier Health
    greenhouse:cssmerge:Atoms
    greenhouse:ctccampusboard:Chicago Trading Company
    greenhouse:datacor:Datacor
    greenhouse:dept:DEPT
    greenhouse:doordashusa:DoorDash
    greenhouse:duolingounirecruitment:Duolingo
    greenhouse:dvtrading:DV Trading
    greenhouse:ecjobb:CarGurus
    greenhouse:eulerity:Eulerity
    greenhouse:figureai:Figure
    greenhouse:fiveringsllc:Five Rings Capital
    greenhouse:forwardnetworks:Forward Networks
    greenhouse:freeformfuturecorp:Freeform
    greenhouse:fspco-op012325:Flagship Pioneering
    greenhouse:gardacp:Garda Capital Partners
    greenhouse:gofundme:GoFundMe
    greenhouse:gravitonresearchcapital:Graviton
    greenhouse:heartflowinc:HeartFlow
    greenhouse:hivefinancialsystems:Hive Financial Systems
    greenhouse:hpiq:HP IQ
    greenhouse:icapitalnetwork:iCapital Network
    greenhouse:iconiqhandshake:ICONIQ Capital
    greenhouse:integrainterns:Integra FEC
    greenhouse:inversionspace:Inversion Space
    greenhouse:krollbondratingagency:Kroll Bond Rating Agency
    greenhouse:lightmatter:Lightmatter
    greenhouse:mill:Mill
    greenhouse:moloco:Moloco
    greenhouse:muonspace:Muon Space
    greenhouse:nationallifeinsurancecompany:National Life
    greenhouse:nex:Nex
    greenhouse:octaura:Octaura
    greenhouse:opensesame:OpenSesame
    greenhouse:pdtpartners:PDT Partners
    greenhouse:perpay:Perpay
    greenhouse:podium81:Podium
    greenhouse:point72:Point72
    greenhouse:purestorage:Pure Storage
    greenhouse:quantiq:Quantiq
    greenhouse:quberesearchandtechnologies:Qube Research & Technologies
    greenhouse:queracomputinginc:QuEra Computing
    greenhouse:rocketlab:Rocket Lab Corporation
    greenhouse:ruggedrobotics:Rugged Robotics
    greenhouse:samsungresearchamericainternship:Samsung Research America
    greenhouse:scaleai:Scale AI
    greenhouse:sevenresearch:Seven Research
    greenhouse:sharkninjaoperatingllc:SharkNinja
    greenhouse:skhynixmemorysolutionsamericainc:SK hynix
    greenhouse:smartsheetjobads:Smartsheet
    greenhouse:smartsheetur:Smartsheet
    greenhouse:southernpovertylawcenter:SPLC
    greenhouse:spacekinetic:Space Kinetic
    greenhouse:stratolaunch:Stratolaunch
    greenhouse:studentprogram:Esri
    greenhouse:tactilemedical:Tactile Medical
    greenhouse:tanium:Tanium
    greenhouse:terrapowerllc:TerraPower
    greenhouse:thealleninstitute:The Allen Institute for AI
    greenhouse:thenuclearcompany:The Nuclear Company
    greenhouse:transmarketgroup:TransMarket Group
    greenhouse:truveta:Truveta
    greenhouse:usafacts:USAFacts
    greenhouse:vardaspace:Varda Space
    greenhouse:virtu:Virtu Financial
    greenhouse:voloridgeinvestmentmanagement:Voloridge
    greenhouse:voyagertechnologiesinc:Voyager Technologies
    greenhouse:workshop:Workshop
    greenhouse:xantium:Xantium
    lever:analyticpartners:Analytic Partners
    lever:duetti:Duetti
    lever:emersoncollective:Emerson Collective
    lever:epwealth:EP Wealth Advisors
    lever:exowatt:Exowatt
    lever:futo-org:FUTO
    lever:hermeus:Hermeus
    lever:humble-robotics:Humble Robotics
    lever:matchgroup:Tinder
    lever:palantir:Palantir
    lever:pivotal:Pivotal Aero
    lever:questanalytics:Quest Analytics
    lever:solopulseco:SoloPulse
    lever:sonatype:Sonatype
    lever:stradaeducation:Strada Education Foundation
    lever:tri:Toyota Research Institute
    lever:until:UntilLabs
    lever:veeva:Veeva Systems
    lever:xcimer:Xcimer Energy
    lever:zoox:Zoox
    """
  static func fetch(_ url: URL) async throws -> Data {
    let (data, response) = try await URLSession.shared.data(
      for: URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 18))
    guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode),
      !data.isEmpty
    else { throw URLError(.badServerResponse) }
    return data
  }
  static func verify(_ job: Job) async -> Bool {
    guard let url = job.link.web else { return false }
    do {
      let (data, response) = try await URLSession.shared.data(
        for: URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 16))
      guard (response as? HTTPURLResponse)?.statusCode == 200, let target = response.url,
        target.scheme == "https", target.absoluteString.contains(job.req), data.count > 500
      else { return false }
      let page = String(decoding: data, as: UTF8.self)
      return !page.has(
        #"this (job|position|posting) (is no longer|has been closed)|no longer accepting applications|job not found"#
      )
    } catch { return false }
  }
  // Read the original posting date exposed to Google Jobs. A date without
  // a time is a calendar day, so parsing it as UTC midnight would shift it in the US.
  static func postingDate(in page: String, title: String, now: Date = Date()) -> Date? {
    let scripts = page.matches(#"(?s)<script\b[^>]*application/ld\+json[^>]*>.*?</script>"#)
    for script in scripts {
      guard let start = script.firstIndex(of: ">"), let end = script.lastIndex(of: "<"),
        start < end,
        let data = script[script.index(after: start)..<end].data(using: .utf8),
        let item = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
        item["@type"] as? String == "JobPosting",
        let name = item["title"] as? String, name.plain.key == title.key,
        let value = item["datePosted"] as? String
      else { continue }
      if value.has(#"^\d{4}-\d{2}-\d{2}$"#) {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM-dd"
        if let day = formatter.date(from: value), day <= now { return day }
      } else {
        let iso = ISO8601DateFormatter()
        if value.contains(".") { iso.formatOptions.insert(.withFractionalSeconds) }
        if let date = iso.date(from: value), date <= now { return date }
      }
    }
    return nil
  }

  static func board(_ line: String, dated: Set<String>) async -> Scan {
    var result = Scan()
    let parts = line.components(separatedBy: ":")
    guard parts.count == 3, parts[1].has("^[a-z0-9_.-]+$"), ![".", ".."].contains(parts[1]) else {
      result.failed = [line]
      return result
    }
    let platform = parts[0]
    let slug = parts[1].lowercased()
    let endpoint: String
    switch platform {
    case "ashby":
      endpoint = "https://api.ashbyhq.com/posting-api/job-board/\(slug)?includeCompensation=true"
    case "greenhouse": endpoint = "https://boards-api.greenhouse.io/v1/boards/\(slug)/jobs"
    case "lever": endpoint = "https://api.lever.co/v0/postings/\(slug)?mode=json"
    default:
      result.failed = [line]
      return result
    }
    do {
      let data = try await fetch(URL(string: endpoint)!)
      let json = try JSONSerialization.jsonObject(with: data)
      guard
        let rows = (json as? [[String: Any]]) ?? (json as? [String: Any])?["jobs"]
          as? [[String: Any]]
      else { throw URLError(.cannotParseResponse) }
      result.checked = rows.count
      for row in rows {
        guard let title = (row["title"] ?? row["text"]) as? String, Rules.category(title) != nil
        else { continue }
        var detail = row
        if platform == "greenhouse" {
          guard let id = row["id"] as? Int,
            let loc = (row["location"] as? [String: Any])?["name"] as? String, Rules.us(loc)
          else { continue }
          guard
            let data = try? await fetch(URL(string: endpoint + "/\(id)?pay_transparency=true")!),
            let full = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
          else { continue }
          detail.merge(full) { _, new in new }
        }
        guard var job = candidate(detail, line: line) else { continue }
        if await verify(job) {
          if job.opened == nil, !dated.contains(job.posting),
            let url = job.posting.web, ["jobs.ashbyhq.com", "jobs.lever.co"].contains(url.host),
            url.lastPathComponent == job.req, let html = try? await fetch(url)
          {
            job.opened = postingDate(in: String(decoding: html, as: UTF8.self), title: job.title)
          }
          job.checked = Date()
          result.jobs.append(job)
        }
      }
      result.success.insert(line)
    } catch { result.failed = [parts[2]] }
    return result
  }
  static func candidate(_ row: [String: Any], line: String) -> Job? {
    let parts = line.components(separatedBy: ":")
    let platform = parts[0]
    let slug = parts[1].lowercased()
    guard let title = (row["title"] ?? row["text"]) as? String, Rules.category(title) != nil,
      row["isListed"] as? Bool != false, let id = row["id"]
    else { return nil }
    let req = String(describing: id)
    let loc =
      (row["location"] as? String) ?? (row["location"] as? [String: Any])?["name"] as? String
      ?? (row["categories"] as? [String: Any])?["location"] as? String ?? ""
    guard Rules.us(loc) || row["country"] as? String == "US" else { return nil }
    var body = (row["descriptionPlain"] as? String) ?? (row["content"] as? String)?.plain ?? ""
    if platform == "lever" {
      for item in row["lists"] as? [[String: Any]] ?? [] {
        body += "\n" + ((item["content"] as? String)?.plain ?? "")
      }
      body += "\n" + (row["additionalPlain"] as? String ?? "")
    }
    let comp = (row["compensation"] as? [String: Any])?["compensationTierSummary"] as? String ?? ""
    guard let session = Rules.term(title + "\n" + body, now: Date()), Rules.undergraduate(body),
      let pay = Rules.salary(comp + "\n" + body),
      let posting = (row["jobUrl"] ?? row["hostedUrl"] ?? row["absolute_url"]) as? String
    else { return nil }
    let link =
      platform == "greenhouse"
      ? "https://job-boards.greenhouse.io/\(slug)/jobs/\(req)#app" : row["applyUrl"] as? String
    guard let link, link.web != nil else { return nil }
    let work = (row["workplaceType"] as? String) ?? loc + " " + title
    let mode =
      work.has("hybrid")
      ? "Hybrid"
      : work.has("remote") ? "Remote" : work.has("on.?site|in.?office") ? "Onsite" : "Unspecified"
    var job = Job(
      company: parts[2], title: title.clean, link: link, posting: posting, req: req, source: line,
      location: loc, mode: mode, session: session, pay: pay, details: body)
    if let internalID = row["internal_job_id"] as? Int {
      job.employerID = "greenhouse-\(internalID)"
    }
    if let date = row["first_published"] as? String {
      job.opened = ISO8601DateFormatter().date(from: date)
    }
    return job
  }
  static func run(
    _ boards: String, dated: Set<String> = [],
    progress: @Sendable (Int, Int) async -> Void = { _, _ in }
  )
    async -> Scan
  {
    var total = Scan()
    let lines = Array(
      Set(boards.components(separatedBy: .newlines).map(\.clean).filter { !$0.isEmpty }))
    var remaining = lines.makeIterator()
    let count = lines.count
    var completed = 0
    await withTaskGroup(of: Scan.self) { group in
      for _ in 0..<min(count, 6) {
        if let line = remaining.next() { group.addTask { await board(line, dated: dated) } }
      }
      for await batch in group {
        if let line = remaining.next() { group.addTask { await board(line, dated: dated) } }
        completed += 1
        await progress(completed, count)
        total.jobs += batch.jobs
        total.success.formUnion(batch.success)
        total.failed += batch.failed
        total.checked += batch.checked
      }
    }
    return total
  }
}
