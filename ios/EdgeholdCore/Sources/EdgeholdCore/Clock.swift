import Foundation

/// The phone's clock for recordings: Unix time in ns that never jumps. Read once from the wall clock, then carried by a counter that also runs while the phone sleeps.
public struct HostClock {
    let offset: Int64
    public init() { offset = Int64(Date().timeIntervalSince1970 * 1e9) - HostClock.counter() }
    public func now() -> Int64 { HostClock.counter() + offset }
    /// Host time of something the system stamped with a wall-clock date a moment ago, such as a location fix.
    public func at(_ d: Date) -> Int64 { now() + Int64(d.timeIntervalSinceNow * 1e9) }

    static func counter() -> Int64 {
        var t = timespec()
        #if canImport(Darwin)
        clock_gettime(CLOCK_MONOTONIC_RAW, &t)  // on Apple systems this one goes on during sleep
        #else
        clock_gettime(CLOCK_BOOTTIME, &t)
        #endif
        return Int64(t.tv_sec) * 1_000_000_000 + Int64(t.tv_nsec)
    }
}
