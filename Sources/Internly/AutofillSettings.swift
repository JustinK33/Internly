import Foundation

// How auto fill behaves. Every default is the careful one. The wire names are shared with
// services/apply, see services/apply/contract.
struct AutofillSettings: Codable, Equatable {
  var mode = "review"  // review, or submit when safe
  var paused = false
  var submitSites = [String]()  // sites you allow to auto submit
  var unlockedSites = [String]()  // sites where one auto filled application reached confirmation
  var countdown = 10
  var dailyLimit = 5
  var holdGenerated = true  // no auto submit when a salary or free text answer was used
  var minScore = 60
  var unknownRequired = "ask"  // ask, cancel
  var unknownOptional = "blank"  // blank, ask
  var essays = "leave"  // leave, saved
  var saveAnswers = "ask"  // ask, always, never
  var demographics = "mine"  // mine, decline, blank
  var replacePrefill = true
  var heardFrom = ""
  var previousEmployee = "ask"  // ask, no
  var salaryRange = "midpoint"  // low, midpoint, high
  var salaryNoRange = "target"  // target, ask
  var belowMinimum = "pause"  // pause, minimum
  var bestResume = true  // send the resume that scores highest for the job
  var coverLetter = "required"  // required, always, never
  var waitMinutes = 30
  var keepBrowserOpen = true
  var keepCookies = true
  var blockDuplicates = true
  var notify = true
  var markApplied = true
  var keepRecords = true
  var recordDays = 90

  // Where Internly may submit for you. The other sites are filled for your review only.
  static let sites = ["greenhouse", "lever", "ashby"]

  // A confirmation on a site is what unlocks auto submit for it.
  mutating func unlock(_ site: String) {
    if Self.sites.contains(site) && !unlockedSites.contains(site) { unlockedSites.append(site) }
  }

  init() {}

  // A setting added later must not make an older profile unreadable.
  init(from decoder: Decoder) throws {
    let c = try decoder.container(keyedBy: CodingKeys.self)
    mode = try c.value(.mode, mode)
    paused = try c.value(.paused, paused)
    submitSites = try c.value(.submitSites, submitSites)
    unlockedSites = try c.value(.unlockedSites, unlockedSites)
    countdown = try c.value(.countdown, countdown)
    dailyLimit = try c.value(.dailyLimit, dailyLimit)
    holdGenerated = try c.value(.holdGenerated, holdGenerated)
    minScore = try c.value(.minScore, minScore)
    unknownRequired = try c.value(.unknownRequired, unknownRequired)
    unknownOptional = try c.value(.unknownOptional, unknownOptional)
    essays = try c.value(.essays, essays)
    saveAnswers = try c.value(.saveAnswers, saveAnswers)
    demographics = try c.value(.demographics, demographics)
    replacePrefill = try c.value(.replacePrefill, replacePrefill)
    heardFrom = try c.value(.heardFrom, heardFrom)
    previousEmployee = try c.value(.previousEmployee, previousEmployee)
    salaryRange = try c.value(.salaryRange, salaryRange)
    salaryNoRange = try c.value(.salaryNoRange, salaryNoRange)
    belowMinimum = try c.value(.belowMinimum, belowMinimum)
    bestResume = try c.value(.bestResume, bestResume)
    coverLetter = try c.value(.coverLetter, coverLetter)
    waitMinutes = try c.value(.waitMinutes, waitMinutes)
    keepBrowserOpen = try c.value(.keepBrowserOpen, keepBrowserOpen)
    keepCookies = try c.value(.keepCookies, keepCookies)
    blockDuplicates = try c.value(.blockDuplicates, blockDuplicates)
    notify = try c.value(.notify, notify)
    markApplied = try c.value(.markApplied, markApplied)
    keepRecords = try c.value(.keepRecords, keepRecords)
    recordDays = try c.value(.recordDays, recordDays)
  }
}

extension KeyedDecodingContainer {
  // The stored value, or the fallback when the key is missing.
  func value<T: Decodable>(_ key: Key, _ fallback: T) throws -> T {
    try decodeIfPresent(T.self, forKey: key) ?? fallback
  }
}
