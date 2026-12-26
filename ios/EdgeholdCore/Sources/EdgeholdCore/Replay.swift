import Foundation

/// The fake sensor: plays a `.skr` back as if it were being measured now. Device times stay as recorded; phone times are moved to now.
/// `step(upTo:)` is driven by a timer in the app and by hand in tests.
public final class ReplaySource: SensorSource {
    public let name: String
    public private(set) var finished = false
    public var owesData: Bool { false }
    public var isExample: Bool { true }
    private let file: SkrFile, speed: Double, now: () -> Int64
    private weak var sink: SensorSink?
    private var at = 0, shift: Int64 = 0, begun: Int64 = 0, t0: Int64 = 0, ids: [UInt8: UInt8] = [:]
    private let epoch = UInt32.random(in: 1...UInt32.max)  // a second playback must not look like the first one sent twice

    public init(_ d: Data, name: String = "Example recording", speed: Double = 1, now: @escaping () -> Int64) throws {
        file = try SkrFile(d); self.name = name; self.speed = speed; self.now = now
        guard let h = file.head, !h.streams.isEmpty else { throw SkrError("nothing to play") }
    }

    public func start(_ sink: SensorSink) {
        self.sink = sink
        for h in file.head!.streams { ids[h.id] = sink.attach(h, from: self) }
        at = 0; finished = false; begun = now()
        t0 = file.chunks.lazy.compactMap(ReplaySource.time).min() ?? 0
        shift = begun - t0
        sink.status("Playing an example", from: self)
    }
    public func stop() { finished = true }
    public func persisted() {}

    static func time(_ c: Chunk) -> Int64? {
        switch c {
        case .imu(let b): return b.hostNs
        case .beat(let b): return b.hostNs
        case .fix(let f): return f.hostNs
        case .pressure(let p): return p.hostNs
        case .event(let e): return e.hostNs
        case .head: return nil
        }
    }

    /// Hand over everything that would have arrived by now. Blocks without an arrival time come with the one before them.
    public func step() {
        guard let sink, !finished else { return }
        let limit = t0 + Int64(Double(now() - begun) * speed)
        while at < file.chunks.count {
            let c = file.chunks[at]
            if let t = ReplaySource.time(c), t > limit { return }
            at += 1
            switch c {
            case .head: break
            case .imu(var b): guard let s = ids[b.stream] else { break }; b.stream = s; b.epoch = b.epoch &+ epoch; b.hostNs = b.hostNs.map { $0 + shift }; _ = sink.imu(b)
            case .beat(var b): guard let s = ids[b.stream] else { break }; b.stream = s; b.epoch = b.epoch &+ epoch; b.hostNs += shift; sink.beat(b)
            case .fix(var f): f.hostNs += shift; sink.fix(f)
            case .pressure(var p): p.hostNs += shift; sink.pressure(p)
            case .event(var e): e.hostNs += shift; sink.event(e)
            }
        }
        finished = true
        sink.status("Example finished", from: self)
    }
}
