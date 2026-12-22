import Foundation

#if SWIFT_PACKAGE
  @testable import Internly
  import Testing
  @Test @MainActor func serviceProcess() async throws { try await verifyServiceProcess() }
#else
  @main enum ServiceProcessRunner {
    static func main() async throws {
      try await verifyServiceProcess()
      print("Service process checks passed")
    }
  }
#endif

// A stand-in for the real service. It reads the token line like the real one, says it is ready,
// and leaves when its input closes. The first argument picks how it misbehaves.
private let fakeService = """
  #!/bin/bash
  mode="$1"
  read -r token
  if [ -n "$FAKE_RECORD" ]; then
    echo "$token" > "$FAKE_RECORD/token"
    echo "$$" > "$FAKE_RECORD/pid"
    printf '%s\\n' "$@" > "$FAKE_RECORD/args"
    env > "$FAKE_RECORD/env"
    echo started >> "$FAKE_RECORD/starts"
  fi
  case "$mode" in
    locked) echo "another scraper service is running" >&2; exit 2 ;;
    store) exit 3 ;;
    notoken) exit 4 ;;
    chatty) echo '{"event":"ready","port":4242,"version":"t"}'
      head -c 200000 /dev/zero | tr '\\0' x; echo; touch "$FAKE_RECORD/wrote"; cat > /dev/null; exit 0 ;;
    silent) cat > /dev/null; exit 0 ;;
    crash) echo '{"event":"ready","port":4242,"version":"t"}'; sleep 0.3; exit 1 ;;
    *) echo '{"event":"ready","port":4242,"version":"t"}'; cat > /dev/null; exit 0 ;;
  esac
  """

@MainActor
func verifyServiceProcess() async throws {
  let fm = FileManager.default
  let dir = fm.temporaryDirectory.appending(path: "internly-process-\(UUID().uuidString)")
  try fm.createDirectory(at: dir, withIntermediateDirectories: true)
  defer { try? fm.removeItem(at: dir) }
  let script = dir.appending(path: "fake-service")
  try fakeService.write(to: script, atomically: true, encoding: .utf8)
  try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: script.path)

  func text(_ name: String) -> String {
    (try? String(contentsOf: dir.appending(path: name), encoding: .utf8)) ?? ""
  }
  func reset() { for name in ["token", "pid", "args", "env", "starts"] { try? fm.removeItem(at: dir.appending(path: name)) } }
  func alive(_ pid: Int32) -> Bool { kill(pid, 0) == 0 }
  func pid() -> Int32 { Int32(text("pid").trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0 }
  func starts() -> Int { text("starts").split(separator: "\n").count }
  func until(_ what: String, _ seconds: Double = 5, _ check: () -> Bool) async {
    let end = Date().addingTimeInterval(seconds)
    while !check() {
      precondition(Date() < end, "timed out waiting for: \(what)")
      try? await Task.sleep(for: .milliseconds(20))
    }
  }
  func make(
    _ mode: String, timeout: Duration = .seconds(5), delays: [Duration] = [.milliseconds(10), .milliseconds(10), .milliseconds(10)],
    health: @escaping (ServiceClient) async throws -> Void = { _ in }
  ) -> ServiceProcess {
    reset()
    return ServiceProcess(
      launch: {
        .init(
          executable: script, arguments: [mode], environment: ["FAKE_RECORD": dir.path],
          log: dir.appending(path: "logs/service.log"))
      }, startupTimeout: timeout, restartDelays: delays, health: health)
  }
  func failure(_ service: ServiceProcess) -> String {
    if case .failed(let reason) = service.state { return reason }
    preconditionFailure("expected a failure, got \(service.state)")
  }

  // Starting: running on the port it announced, with the token only on its input
  let service = make("ok")
  precondition(service.state == .stopped && service.client == nil)
  await service.start()
  precondition(service.state == .running(port: 4242), "\(service.state)")
  let client = service.client!
  precondition(client.baseURL.absoluteString == "http://127.0.0.1:4242")
  precondition(client.token?.count == 43 && client.token == text("token").trimmingCharacters(in: .whitespacesAndNewlines))
  precondition(!text("args").contains(client.token!) && !text("env").contains(client.token!), "token must not be in arguments or environment")
  precondition(text("args") == "ok\n")
  precondition(!text("env").contains("PATH="), "the child gets only what it is given")
  let firstPid = pid()
  precondition(alive(firstPid))

  // Starting again changes nothing, starting at the same time starts one process
  await service.start()
  async let a: Void = service.start()
  async let b: Void = service.start()
  _ = await (a, b)
  precondition(starts() == 1 && pid() == firstPid)

  // Stopping closes its input, so it leaves by itself, quickly, and it is not restarted.
  // (Insisting with a signal only starts after two seconds, so a fast stop proves the clean way.)
  let began = ContinuousClock.now
  await service.stop()
  precondition(ContinuousClock.now - began < .seconds(1), "stop should not need a signal")
  precondition(service.state == .stopped && service.client == nil)
  await until("child gone") { !alive(firstPid) }
  precondition(starts() == 1)
  await service.stop()  // stopping twice is fine
  precondition(service.state == .stopped)

  // A restart gets a new token
  await service.start()
  precondition(service.state == .running(port: 4242) && starts() == 2)
  precondition(service.client?.token != client.token, "every start has its own token")

  // Restarting: the old child leaving late must not disturb the new one
  await service.restart()
  try await Task.sleep(for: .milliseconds(400))
  precondition(service.state == .running(port: 4242), "an old exit changed the state")
  precondition(starts() == 3, "an old exit caused another start, got \(starts())")
  precondition(alive(pid()), "an old exit closed the new child's input")
  await service.stop()

  // A child that keeps writing to stdout after the ready line must never block on a full pipe
  let chatty = make("chatty")
  await chatty.start()
  await until("chatty child wrote it all", 10) { fm.fileExists(atPath: dir.appending(path: "wrote").path) }
  await chatty.stop()

  // Not running when the app is not given a service to run
  let missing = ServiceProcess(launch: { nil })
  await missing.start()
  precondition(failure(missing).contains("not part of this build"), failure(missing))

  // Refusals by exit code are explained and not retried
  for (mode, words) in [("locked", "already"), ("store", "newer version"), ("notoken", "token")] {
    let refused = make(mode)
    await refused.start()
    let reason = failure(refused)
    precondition(reason.localizedCaseInsensitiveContains(words), "\(mode): \(reason)")
    try? await Task.sleep(for: .milliseconds(150))
    precondition(starts() == 1, "\(mode) must not be retried")
  }
  precondition(text("logs/service.log").contains("another scraper service") || fm.fileExists(atPath: dir.appending(path: "logs/service.log").path))

  // No ready line in time: the child is stopped and the reason says so
  let silent = make("silent", timeout: .milliseconds(400))
  await silent.start()
  precondition(failure(silent).contains("did not start in time"), failure(silent))
  await until("silent child gone") { !alive(pid()) }

  // Running but not answering: also a failure, and the child is stopped
  let deaf = make("ok") { _ in throw ServiceError.unreachable }
  await deaf.start()
  precondition(failure(deaf).contains("did not answer"), failure(deaf))
  await until("deaf child gone") { !alive(pid()) }

  // A child that dies while running is restarted, with a limit
  let crashing = make("crash")
  await crashing.start()
  precondition(crashing.state == .running(port: 4242))
  await until("three restarts then give up") {
    if case .failed = crashing.state { return true } else { return false }
  }
  precondition(starts() == 4, "the first start and three restarts, got \(starts())")
  precondition(failure(crashing).contains("keeps stopping"), failure(crashing))
  await crashing.stop()

  // Killed from outside: comes back by itself
  let killed = make("ok")
  await killed.start()
  let before = pid()
  kill(before, SIGKILL)
  await until("restarted") { starts() == 2 && killed.state == .running(port: 4242) }
  precondition(pid() != before && alive(pid()))
  await killed.stop()
  await until("final child gone") { !alive(pid()) }

  // Where the app keeps its files
  setenv("INTERNLY_DATA", dir.appending(path: "somewhere").path, 1)
  precondition(DataFolder.root.path == dir.appending(path: "somewhere").path)
  setenv("INTERNLY_DATA", "", 1)
  precondition(DataFolder.root == URL.applicationSupportDirectory.appending(path: "Internly"))
  unsetenv("INTERNLY_DATA")
  precondition(DataFolder.root == URL.applicationSupportDirectory.appending(path: "Internly"))

  // The log is capped
  let log = dir.appending(path: "logs/big.log")
  try Data(repeating: 65, count: 2_000_000).write(to: log)
  let handle = try ServiceProcess.openLog(log)
  try handle?.close()
  precondition(fm.fileExists(atPath: log.path + ".1"), "the old log is kept as .1")
  let fresh = try fm.attributesOfItem(atPath: log.path)[.size] as? Int
  precondition(fresh == 0, "and a new one starts empty")

  // Which board list wins when the app connects
  let local = "ashby:a:A\nashby:b:B"
  let defaults = "ashby:a:A\nlever:z:Z\n"
  precondition(BoardSync.decide(serviceIsDefault: true, local: local, defaults: defaults) == .send)
  precondition(BoardSync.decide(serviceIsDefault: true, local: defaults, defaults: defaults) == .keep)
  precondition(BoardSync.decide(serviceIsDefault: true, local: "  ashby:a:A \n\nlever:z:Z", defaults: defaults) == .keep, "spacing does not matter")
  precondition(BoardSync.decide(serviceIsDefault: false, local: local, defaults: defaults) == .adopt)
  precondition(BoardSync.decide(serviceIsDefault: false, local: defaults, defaults: defaults) == .adopt)
}
