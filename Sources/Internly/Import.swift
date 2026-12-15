import Foundation

enum Importer {
  static func csv(_ s: String) -> [[String]] {
    var grid = [[String]]()
    var row = [String]()
    var field = ""
    var quoted = false
    var it = s.replacingOccurrences(of: "\r\n", with: "\n").makeIterator()
    while let c = it.next() {
      if c == "\"" {
        if quoted {
          var look = it
          if look.next() == "\"" {
            field.append(c)
            it = look
            continue
          }
        }
        quoted.toggle()
      } else if !quoted && (c == "," || c == "\n") {
        row.append(field)
        field = ""
        if c == "\n" {
          grid.append(row)
          row = []
        }
      } else {
        field.append(c)
      }
    }
    if !field.isEmpty || !row.isEmpty { grid.append(row + [field]) }
    return grid
  }
  static func xlsx(_ url: URL) throws -> [[String]] {
    func xml(_ path: String) throws -> XMLDocument {
      let task = Process()
      let pipe = Pipe()
      task.executableURL = URL(fileURLWithPath: "/usr/bin/unzip")
      task.arguments = ["-p", url.path, path]
      task.standardOutput = pipe
      task.standardError = FileHandle.nullDevice
      try task.run()
      let data = pipe.fileHandleForReading.readDataToEndOfFile()
      task.waitUntilExit()
      guard task.terminationStatus == 0 else { throw CocoaError(.fileReadCorruptFile) }
      return try XMLDocument(data: data, options: .nodeLoadExternalEntitiesNever)
    }
    let shared =
      (try? xml("xl/sharedStrings.xml").nodes(forXPath: "//*[local-name()='si']").map {
        $0.stringValue ?? ""
      }) ?? []
    let rows = try xml("xl/worksheets/sheet1.xml").nodes(forXPath: "//*[local-name()='row']")
    return rows.map { row in
      var fields = [String]()
      for case let cell as XMLElement in row.children ?? [] where cell.localName == "c" {
        let ref = cell.attribute(forName: "r")?.stringValue ?? ""
        let col = ref.prefix(while: { $0.isLetter }).utf8.reduce(0) {
          min(16385, $0 * 26 + Int($1) - 64)
        }
        guard col > 0, col <= 16384 else { continue }
        while fields.count < col { fields.append("") }
        let value =
          cell.children?.first(where: { $0.localName == "v" || $0.localName == "is" })?.stringValue
          ?? ""
        if cell.attribute(forName: "t")?.stringValue == "s", let i = Int(value),
          shared.indices.contains(i)
        {
          fields[col - 1] = shared[i]
        } else {
          fields[col - 1] = value
        }
      }
      return fields
    }
  }
  static func date(_ text: String) -> Date? {
    if let n = Double(text), n > 30000, n < 90000 {
      return Calendar.current.date(
        byAdding: .day, value: Int(n) - 25569,
        to: Calendar.current.startOfDay(for: Date(timeIntervalSince1970: 43200)))
    }
    let f = DateFormatter()
    f.locale = Locale(identifier: "en_US_POSIX")
    let s = text.replacingOccurrences(
      of: #"(?<=\d)(st|nd|rd|th)\b"#, with: "", options: .regularExpression)
    for pattern in ["yyyy-MM-dd", "M/d/yyyy", "MMM d, yyyy", "MMMM d, yyyy", "MMM d yyyy"] {
      f.dateFormat = pattern
      if let date = f.date(from: s) { return date }
    }
    return nil
  }
  static func jobs(_ rows: [[String]]) throws -> [Job] {
    guard let header = rows.first?.map(\.key), header.contains("company"),
      !Set(header).isDisjoint(with: ["role", "roleteam", "title", "jobtitle"])
    else { throw CocoaError(.fileReadCorruptFile) }
    return rows.dropFirst().compactMap { row in
      func get(_ names: String...) -> String {
        guard let i = header.firstIndex(where: names.contains), row.indices.contains(i) else {
          return ""
        }
        return row[i].clean
      }
      let company = get("company")
      let title = get("roleteam", "role", "title", "jobtitle")
      guard !company.isEmpty, !title.isEmpty else { return nil }
      let applied = date(get("dateapplied", "applied"))
      let status = get("status", "stage")
      // "Applied → OA → Interview → Rejected" is a whole path.
      let parts = status.components(separatedBy: "→").map(\.clean)
      let chain = parts.count > 1 ? parts.compactMap(Stage.parse) : []
      let stage: Stage =
        chain.count == parts.count
        ? chain.last!
        : status.key == "ghosted"
          ? .applied : (Stage.parse(status) ?? (applied == nil ? .pending : .applied))
      var job = Job(
        company: company, title: title, link: get("applicationlink", "link", "url"),
        location: get("location"), session: get("session", "season"), pay: get("pay"),
        opened: date(get("dateopened", "opened")), stage: stage, applied: applied,
        changed: applied ?? Date(), interviewed: stage.countsAsInterview)
      if stage.isReply { job.response = date(get("firstresponse", "replydate", "responsedate")) }
      if chain.count == parts.count {
        job.setFollowUps(chain.map { Step(stage: $0) })
      } else if stage == .rejected {
        let prior = get("stagebeforerejection", "priorstage", "rejectedafter")
        let prefix = status.components(separatedBy: "→").dropLast().last?.clean
        job.setRejectedAfter(Stage.parse(prior.isEmpty ? prefix ?? "" : prior))
      }
      return job
    }
  }
}

enum MailReader {
  static func events(account: String, since: Date) throws -> [MailEvent] {
    let script = #"""
      on run argv
        set acct to item 1 of argv
        set cutoff to (current date) - (item 2 of argv as integer)
        set output to ""
        tell application "Mail"
          set a to account acct
          set box to mailbox "INBOX" of a
          try
            set box to mailbox "All Mail" of mailbox "[Gmail]" of a
          end try
          set batch to (every message of box whose date received > cutoff)
          repeat with m in batch
            set elapsed to ((current date) - (date received of m)) as integer
            set output to output & (id of m as text) & tab & elapsed & tab & (subject of m) & linefeed
          end repeat
        end tell
        return output
      end run
      """#
    let task = Process()
    let out = Pipe()
    let err = Pipe()
    task.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
    task.arguments = ["-e", script, account, String(max(0, Int(Date().timeIntervalSince(since))))]
    task.standardOutput = out
    task.standardError = err
    try task.run()
    let data = out.fileHandleForReading.readDataToEndOfFile()
    task.waitUntilExit()
    if task.terminationStatus != 0 {
      throw NSError(
        domain: "Mail", code: 1,
        userInfo: [
          NSLocalizedDescriptionKey: String(
            decoding: err.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
        ])
    }
    return String(decoding: data, as: UTF8.self).split(separator: "\n").compactMap {
      line -> MailEvent? in
      let parts = line.split(separator: "\t", maxSplits: 2).map(String.init)
      guard parts.count == 3, let seconds = Double(parts[1]), let stage = Stage.parse(parts[2])
      else { return nil }
      if stage.isReply
        && parts[2].has(
          "reminder|expir|received your application|application (received|confirmation)|thank(s| you) for (applying|your application)|assessment (completed|results)|thanks for taking|interview prep|practice|newsletter|webinar|job alert|verify your email"
        )
      {
        return nil
      }
      return MailEvent(
        id: account + "-" + parts[0], subject: parts[2], date: Date().addingTimeInterval(-seconds),
        stage: stage)
    }.sorted { $0.date < $1.date }
  }
}
extension Library {
  mutating func ingest(_ events: [MailEvent]) -> [Job] {
    var undo = [Job]()
    for event in events where processed.insert(event.id).inserted {
      let matches = jobs.indices.filter { i in
        let j = jobs[i]
        let name = NSRegularExpression.escapedPattern(for: j.company)
        return j.company.count >= 3 && event.subject.has("\\b" + name + "\\b")
          && (event.subject.key.contains(j.title.key)
            || (!j.req.isEmpty && event.subject.contains(j.req)))
      }
      guard matches.count == 1, let i = matches.first else {
        review.append(event)
        continue
      }
      let original = jobs[i]
      jobs[i].recordMail(event)
      if jobs[i] != original && !undo.contains(where: { $0.id == original.id }) {
        undo.append(original)
      }
    }
    return undo
  }
}
