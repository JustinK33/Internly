import Foundation
import Observation

// Runs the bundled scraper service as a child of the app. See docs/scraper-service/packaging.md.
//
// The app hands the service a secret token on its standard input and keeps that pipe open. When
// the app ends, however it ends, the pipe closes and the service exits by itself.
@MainActor @Observable final class ServiceProcess {
  enum State: Equatable {
    case stopped, starting
    case running(port: Int)
    case failed(String)
  }
  struct Launch {
    var executable: URL
    var arguments: [String] = []
    var environment: [String: String] = [:]
    var log: URL?
  }

  private(set) var state = State.stopped
  private let name: String  // what the messages call it
  private let launch: () -> Launch?
  private let startupTimeout: Duration
  private let restartDelays: [Duration]
  private let health: (ServiceClient) async throws -> Void
  private var process: Process?
  private var input: FileHandle?
  private var token = ""
  private var generation = 0
  private var stopping = false
  private var starting: Task<Void, Never>?
  private var restartTask: Task<Void, Never>?
  private var restarts = [Date]()

  init(
    name: String = "scraper", launch: @escaping () -> Launch?,
    startupTimeout: Duration = .seconds(10),
    restartDelays: [Duration] = [.seconds(1), .seconds(2), .seconds(4)],
    health: @escaping (ServiceClient) async throws -> Void = { _ = try await $0.health() }
  ) {
    self.name = name
    self.launch = launch
    self.startupTimeout = startupTimeout
    self.restartDelays = restartDelays
    self.health = health
  }

  // A service that ships inside the app, or one that reports it is missing (a `swift run` build).
  static func bundled(
    _ name: String = "scraper", environment: [String: String]? = nil
  ) -> ServiceProcess {
    ServiceProcess(
      name: name,
      launch: {
        let python = Bundle.main.resourceURL?.appending(path: "service/python/bin/python3.13")
        guard let python, FileManager.default.isExecutableFile(atPath: python.path) else {
          return nil
        }
        let root = DataFolder.root
        return Launch(
          executable: python, arguments: ["-B", "-I", "-X", "utf8", "-m", "\(name).serve"],
          environment: environment ?? [:], log: root.appending(path: "logs/\(name).log"))
      })
  }

  static func scraper() -> ServiceProcess {
    bundled(
      environment: [
        "SCRAPER_DB": DataFolder.root.appending(path: "scraper.db").path,
        "SCRAPER_INTERVAL": "3600",
      ])
  }

  var client: ServiceClient? {
    guard case .running(let port) = state else { return nil }
    return ServiceClient(baseURL: URL(string: "http://127.0.0.1:\(port)")!, token: token)
  }

  // MARK: Starting

  // Returns when the service is running or has failed. Callers that arrive meanwhile wait for it.
  func start() async {
    if let starting { return await starting.value }
    if case .running = state { return }
    stopping = false
    let task = Task { await self.launchOnce() }
    starting = task
    await task.value
    starting = nil
  }

  func restart() async {
    await stop()
    restarts = []
    await start()
  }

  private func launchOnce() async {
    state = .starting
    guard let config = launch() else {
      state = .failed("The \(name) service is not part of this build.")
      return
    }
    let token = Self.newToken()
    let toChild = Pipe()
    let fromChild = Pipe()
    let task = Process()
    task.executableURL = config.executable
    task.arguments = config.arguments
    task.environment = config.environment
    task.standardInput = toChild
    task.standardOutput = fromChild
    let log = config.log.flatMap { try? Self.openLog($0) } ?? nil
    task.standardError = log ?? FileHandle.nullDevice
    generation += 1
    let mine = generation
    task.terminationHandler = { [weak self] finished in
      let status = finished.terminationStatus
      Task { @MainActor in self?.exited(mine, status) }
    }
    do { try task.run() } catch {
      state = .failed("The \(name) service could not be started: \(error.localizedDescription)")
      try? log?.close()
      return
    }
    try? log?.close()  // the child has its own copy
    process = task
    input = toChild.fileHandleForWriting
    self.token = token
    try? input?.write(contentsOf: Data((token + "\n").utf8))

    guard let port = await Self.readyPort(fromChild.fileHandleForReading, within: startupTimeout)
    else {
      let reason = await explainFailure(of: task)
      await terminate(task)
      if generation == mine { state = .failed(reason) }
      return
    }
    guard generation == mine, !stopping else { return }
    let candidate = ServiceClient(
      baseURL: URL(string: "http://127.0.0.1:\(port)")!, token: token)
    do { try await health(candidate) } catch {
      await terminate(task)
      if generation == mine { state = .failed("The \(name) service started but did not answer.") }
      return
    }
    guard generation == mine, !stopping else { return }
    state = .running(port: port)
  }

  // The child went away: on purpose, while starting, or because it crashed.
  private func exited(_ mine: Int, _ status: Int32) {
    guard mine == generation else { return }
    process = nil
    try? input?.close()
    input = nil
    if stopping {
      state = .stopped
    } else if case .running = state {
      scheduleRestart()
    }
  }

  private func scheduleRestart() {
    restarts = restarts.filter { Date().timeIntervalSince($0) < 600 }
    guard restarts.count < restartDelays.count else {
      state = .failed("The \(name) service keeps stopping.")
      return
    }
    let delay = restartDelays[restarts.count]
    restarts.append(Date())
    state = .starting
    restartTask = Task {
      try? await Task.sleep(for: delay)
      guard !Task.isCancelled, !self.stopping else { return }
      await self.start()
    }
  }

  // MARK: Stopping

  func stop() async {
    stopping = true
    restartTask?.cancel()
    restartTask = nil
    if let task = process {
      try? input?.close()  // the child sees the pipe close and leaves
      await terminate(task, grace: .seconds(2))
    }
    process = nil
    input = nil
    state = .stopped
  }

  // For the moment the app quits, when nothing can be awaited.
  func shutdownNow() {
    stopping = true
    restartTask?.cancel()
    guard let task = process else { return }
    try? input?.close()
    let end = Date().addingTimeInterval(2)
    while task.isRunning && Date() < end { usleep(20_000) }
    if task.isRunning { task.terminate() }
    process = nil
    input = nil
    state = .stopped
  }

  // Wait for a child to leave, then insist.
  private func terminate(_ task: Process, grace: Duration = .milliseconds(100)) async {
    let clock = ContinuousClock()
    let end = clock.now.advanced(by: grace)
    while task.isRunning && clock.now < end { try? await Task.sleep(for: .milliseconds(20)) }
    if task.isRunning {
      task.terminate()
      let more = clock.now.advanced(by: .seconds(1))
      while task.isRunning && clock.now < more { try? await Task.sleep(for: .milliseconds(20)) }
    }
    if task.isRunning { kill(task.processIdentifier, SIGKILL) }
  }

  // Why it did not become ready: it said so by its exit code, or it was just too slow.
  private func explainFailure(of task: Process) async -> String {
    let clock = ContinuousClock()
    let end = clock.now.advanced(by: .milliseconds(500))
    while task.isRunning && clock.now < end { try? await Task.sleep(for: .milliseconds(20)) }
    guard !task.isRunning else { return "The \(name) service did not start in time." }
    switch task.terminationStatus {
    case 2:
      return
        "Another \(name) service is already using this data. Quit it, or enter its address under Advanced."
    case 3:
      return "The \(name) database cannot be used. It may be from a newer version of Internly."
    case 4: return "The \(name) service did not get its security token."
    case let code: return "The \(name) service stopped right away (code \(code))."
    }
  }

  // MARK: Helpers

  static func newToken() -> String {
    var random = SystemRandomNumberGenerator()
    let bytes = (0..<32).map { _ in UInt8.random(in: 0...255, using: &random) }
    return Data(bytes).base64EncodedString()
      .replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
      .replacingOccurrences(of: "=", with: "")
  }

  // Appends to the service's log. A log over 1 MB is set aside as .1 first, so it cannot grow.
  nonisolated static func openLog(_ url: URL) throws -> FileHandle? {
    let fm = FileManager.default
    try fm.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
    if let size = try? fm.attributesOfItem(atPath: url.path)[.size] as? Int, size > 1_000_000 {
      let old = URL(fileURLWithPath: url.path + ".1")
      try? fm.removeItem(at: old)
      try fm.moveItem(at: url, to: old)
    }
    if !fm.fileExists(atPath: url.path) { fm.createFile(atPath: url.path, contents: nil) }
    let handle = try FileHandle(forWritingTo: url)
    try handle.seekToEnd()
    return handle
  }

  // The port from the first line the child prints, or nil if it prints nothing useful in time.
  nonisolated static func readyPort(_ handle: FileHandle, within limit: Duration) async -> Int? {
    await withCheckedContinuation { continuation in
      let once = Once(continuation)
      let buffer = Buffer()
      handle.readabilityHandler = { handle in
        let data = handle.availableData
        guard !data.isEmpty else {
          handle.readabilityHandler = nil
          return once.finish(nil)
        }
        guard let line = buffer.add(data) else { return }
        // Keep reading and drop whatever follows: a child that writes more than the 64 KB pipe
        // holds would otherwise block for good.
        handle.readabilityHandler = { drain in
          if drain.availableData.isEmpty { drain.readabilityHandler = nil }
        }
        struct Ready: Decodable {
          var event: String
          var port: Int
        }
        let ready = try? JSONDecoder().decode(Ready.self, from: Data(line.utf8))
        once.finish(ready?.event == "ready" ? ready?.port : nil)
      }
      Task {
        try? await Task.sleep(for: limit)
        handle.readabilityHandler = nil
        once.finish(nil)
      }
    }
  }
}

private final class Once: @unchecked Sendable {
  private let lock = NSLock()
  private var continuation: CheckedContinuation<Int?, Never>?
  init(_ continuation: CheckedContinuation<Int?, Never>) { self.continuation = continuation }
  func finish(_ port: Int?) {
    lock.lock()
    let pending = continuation
    continuation = nil
    lock.unlock()
    pending?.resume(returning: port)
  }
}

private final class Buffer: @unchecked Sendable {
  private var data = Data()
  func add(_ more: Data) -> String? {
    data.append(more)
    guard let end = data.firstIndex(of: 10) else { return nil }
    return String(decoding: data[..<end], as: UTF8.self)
  }
}
