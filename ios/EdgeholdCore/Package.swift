// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "EdgeholdCore",
    platforms: [.iOS(.v16), .macOS(.v13)],
    products: [.library(name: "EdgeholdCore", targets: ["EdgeholdCore"])],
    targets: [
        .target(name: "EdgeholdCore"),
        .executableTarget(name: "skrtool", dependencies: ["EdgeholdCore"]),
        .testTarget(name: "EdgeholdCoreTests", dependencies: ["EdgeholdCore"]),
    ]
)
