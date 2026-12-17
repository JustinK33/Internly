import Network

// Is there a network? After a wake it takes a few seconds to come back.
enum Network {
  static func isUp(within seconds: Double) async -> Bool {
    let monitor = NWPathMonitor()
    let paths = AsyncStream<Bool> { feed in
      monitor.pathUpdateHandler = { feed.yield($0.status == .satisfied) }
      feed.onTermination = { _ in monitor.cancel() }
      monitor.start(queue: DispatchQueue(label: "internly.network"))
    }
    return await withTaskGroup(of: Bool.self) { group in
      group.addTask {
        for await up in paths where up { return true }
        return false
      }
      group.addTask {
        try? await Task.sleep(for: .seconds(seconds))
        return false
      }
      let first = await group.next() ?? false
      group.cancelAll()
      return first
    }
  }
}
