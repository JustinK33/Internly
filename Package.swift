// swift-tools-version: 6.2
import PackageDescription

let package = Package(
  name: "Internly", platforms: [.macOS(.v15)],
  targets: [
    .executableTarget(name: "Internly"),
    .testTarget(name: "InternlyTests", dependencies: ["Internly"]),
  ])
