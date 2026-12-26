import Foundation

/// Writes everything to `.skr` files and keeps running whatever the screen does. It knows nothing about Bluetooth, screens or web pages.
/// NOT thread safe on purpose: the app calls it from one serial queue, and `tick()` about every 2 s.
///
/// A day has one session name and several files ("parts"). A new part starts on Review, when a sensor with other settings appears, while standing still after
/// 10 minutes, and after 30 minutes at the latest, so that each analysis stays short. Data that a boot delivers late goes into the part where it belongs, by its device time.
public final class Recorder: SensorSink {
    public struct Part { public let name: String, url: URL; public fileprivate(set) var startNs: Int64, endNs: Int64?, size: Int }
    struct Epoch: Hashable { var stream: UInt8, epoch: UInt32 }
    final class Open {
        var part: Part, head: FileHead, from: [Epoch: Int64], handle: FileHandle?, dirty = false, samples = false
        init(part: Part, head: FileHead, from: [Epoch: Int64], handle: FileHandle?) { self.part = part; self.head = head; self.from = from; self.handle = handle }
    }

    public let folder: URL
    public private(set) var recording = false
    public private(set) var failure: String?
    public var onStatus: (String, String) -> Void = { _, _ in }          // source name, text
    public var onDetail: (String) -> Void = { _ in }                      // the system's own words for an error: for a log, not for the skier
    public var onFinished: () -> Void = {}                                // a part was finished, or a finished one grew
    var files: [Open] = []
    private var sources: [SensorSource] = [], streams: [StreamHead] = [], session = "", now: () -> Int64
    private var offset: [Epoch: Int64] = [:]  // smallest arrival minus device time: device clock to host clock, never early
    private var mounts: [Event] = [], stillSince: Int64?
    private var examples = Set<UInt8>()  // streams of a played example: they never share a file with real ones
    private var playing: Bool { sources.contains { $0.isExample } }
    private var current: [StreamHead] { streams.filter { examples.contains($0.id) == playing } }
    private var grew = false
    static let softNs: Int64 = 600_000_000_000, hardNs: Int64 = 1_800_000_000_000, stillNs: Int64 = 30_000_000_000, waitNs: Int64 = 900_000_000_000

    /// Takes over a folder with earlier parts: damaged ends are cut off and today's boots are told what is already here.
    public init(folder: URL, now: @escaping () -> Int64) throws {
        self.folder = folder; self.now = now
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        for u in try FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil).filter({ $0.pathExtension == "skr" }).sorted(by: { $0.lastPathComponent < $1.lastPathComponent }) {
            if let o = try? Recorder.reopen(u) { files.append(o) }  // anything unreadable stays on the phone untouched and unlisted
        }
    }

    // MARK: start and stop

    /// A real sensor ends a played example, and an example does not start beside a real sensor. Either way a new file begins, so that `source: example` is true for all of a file.
    public func add(_ s: SensorSource) {
        if s.isExample, sources.contains(where: { !$0.isExample }) { onStatus(s.name, "Not played while a real sensor is on"); return }
        if !s.isExample { for e in sources where e.isExample { remove(e); onStatus(e.name, "Ended, a real sensor is on") } }
        let was = playing
        sources.append(s)
        if recording && playing != was { rotate() }
        s.start(self)
    }
    public func remove(_ s: SensorSource) {
        guard sources.contains(where: { $0 === s }) else { return }
        s.stop()
        let was = playing
        sources.removeAll { $0 === s }
        if recording && playing != was { rotate() }
    }

    public func startDay() throws {
        guard !recording else { return }
        session = Recorder.day(now())
        streams = []; mounts = []; stillSince = nil; examples = []
        for f in files where f.head.session == session {  // the app was restarted: go on with the same day
            for s in f.head.streams where !streams.contains(s) { streams.append(s); if f.head.source == "example" { examples.insert(s.id) } }
            for c in (try? SkrFile(Data(contentsOf: f.part.url)))?.chunks ?? [] {
                switch c {
                case .event(let e): if e.kind == .mountChanged && !mounts.contains(e) { mounts.append(e) }
                case .imu(let b): arrived(b)
                case .beat(let b): arrived(b)
                default: break
                }
            }
        }
        recording = true
        do { try newPart() } catch { recording = false; throw error }
    }

    public func stopDay() { if recording { flush(last: true); sync(); close(); recording = false; onFinished() } }

    /// The skier tapped Review: finish this part so that it can be analysed. Recording goes on in the next one.
    public func review() { if recording { rotate() } }

    // MARK: what sources deliver

    public func attach(_ h: StreamHead, from: SensorSource) -> UInt8 {
        var h = h
        for s in streams where examples.contains(s.id) == from.isExample { h.id = s.id; if s == h { return s.id } }
        h.id = (streams.map(\.id).max()).map { $0 + 1 } ?? 0
        streams.append(h)
        if from.isExample { examples.insert(h.id) }
        if recording { widen() }  // the header stands at the start of a file, so a new sensor needs a new file
        return h.id
    }

    @discardableResult public func imu(_ b: ImuBlock) -> Bool {
        arrived(b)
        guard recording, let f = home(Epoch(stream: b.stream, epoch: b.epoch), b.devNs) else { return false }
        return put(.imu(b), in: f)
    }

    public func beat(_ b: Beat) {
        arrived(b)
        if recording, let f = files.last { put(.beat(b), in: f) }
    }

    public func fix(_ x: Fix) {
        guard recording, let f = files.last else { return }
        put(.fix(x), in: f)
        if x.speed.isNaN || x.speed > 1 { stillSince = nil } else if stillSince == nil { stillSince = x.hostNs }
    }

    public func pressure(_ p: Pressure) { if recording, let f = files.last { put(.pressure(p), in: f) } }

    public func event(_ e: Event) {
        if e.kind == .mountChanged { mounts.append(e) }
        if recording, let f = files.last { put(.event(e), in: f) }
    }

    public func status(_ t: String, from: SensorSource) { onStatus(from.name, t) }

    private func arrived(_ b: ImuBlock) { if let h = b.hostNs { late(b.stream, b.epoch, h - b.devNs - Int64(Double(b.samples) * b.periodNs)) } }
    private func arrived(_ b: Beat) { late(b.stream, b.epoch, b.hostNs - b.devNs) }
    private func late(_ s: UInt8, _ e: UInt32, _ d: Int64) { let k = Epoch(stream: s, epoch: e); offset[k] = min(offset[k] ?? .max, d) }

    // MARK: files

    /// Call about every 2 s. Syncs, and only then lets the boots forget.
    public func tick() {
        guard recording else { return }
        if sync() { for s in sources { s.persisted() } }
        let t = now(), age = t - (files.last?.part.startNs ?? t)
        if files.last?.head.streams != current || age > Recorder.hardNs || (age > Recorder.softNs && t - (stillSince ?? t) > Recorder.stillNs) { rotate() }
        if grew { grew = false; onFinished() }
    }

    /// Finished parts, oldest first, for the review page. A part waits for late data for at most 15 minutes.
    public func finished() -> [(part: Part, incomplete: Bool)] {
        let owed = sources.contains { $0.owesData }, t = now()
        return files.filter { $0.part.endNs != nil }.map { ($0.part, recording && owed && t - $0.part.endNs! < Recorder.waitNs) }
    }

    public func delete(_ names: [String]) {
        for f in files where names.contains(f.part.name) && f.part.endNs != nil { try? f.handle?.close(); try? FileManager.default.removeItem(at: f.part.url) }
        files.removeAll { names.contains($0.part.name) && $0.part.endNs != nil }
    }

    @discardableResult private func put(_ c: Chunk, in f: Open) -> Bool {
        do {
            let d = try c.encoded()
            if f.handle == nil { f.handle = try FileHandle(forWritingTo: f.part.url) }
            // Never leave half a chunk in the middle: go back to the last whole one first.
            try f.handle!.truncate(atOffset: UInt64(f.part.size))
            try f.handle!.write(contentsOf: d)
            f.part.size += d.count; f.dirty = true
            switch c { case .imu, .fix: f.samples = true; default: break }
            if f.part.endNs != nil { grew = true }
            return true
        } catch { failed(error); return false }
    }

    @discardableResult private func sync() -> Bool {
        do {
            for f in files where f.dirty { try f.handle?.synchronize(); f.dirty = false }
            failure = nil
            return true
        } catch { failed(error); return false }
    }

    private func failed(_ e: Error) {
        let first = failure == nil
        failure = "This phone cannot save data. Is it full? What the bands send now is lost."
        if first { onStatus("Phone", failure!); onDetail("\(e)") }
    }

    /// The part a block belongs to: the last one that has this stream and began before the block was measured.
    private func home(_ k: Epoch, _ dev: Int64) -> Open? {
        guard let s = streams.first(where: { $0.id == k.stream }) else { return nil }
        let mine = files.filter { $0.head.session == session && $0.head.streams.contains(s) }
        // A part that does not know this start of the sensor is where that start happened, as far as the phone could tell.
        return mine.last { f in f.from[k].map { dev >= $0 } ?? true } ?? mine.first
    }

    /// A new sensor right after the start, usually the second boot: the young file is written again with both in its header, so that the run is not cut in two.
    private func widen() {
        guard let old = files.last, old.part.endNs == nil, now() - old.part.startNs < 120_000_000_000, sync(), let s = try? SkrFile(Data(contentsOf: old.part.url)) else { return rotate() }
        do {
            try newPart(carrying: s.chunks, from: old.from, startNs: old.part.startNs)
            files.last!.samples = old.samples
            try? old.handle?.close(); try? FileManager.default.removeItem(at: old.part.url)  // only now: the new file is on disk
            files.removeAll { $0 === old }
        } catch { failed(error) }
    }

    /// The new part comes first: if it cannot be made, the old one goes on, and `tick()` tries again.
    private func rotate() {
        flush(last: false)
        sync()
        let old = files.last { $0.part.endNs == nil }
        do { try newPart() } catch { failed(error); return }
        if let old { finish(old) }
        onFinished()
    }

    private func flush(last: Bool) { for s in sources { s.flush(last: last) } }

    private func close() { if let f = files.last, f.part.endNs == nil { finish(f) } }

    private func finish(_ f: Open) {
        f.part.endNs = now()
        if !f.samples {  // nothing to analyse in it
            try? f.handle?.close(); try? FileManager.default.removeItem(at: f.part.url); files.removeAll { $0 === f }
        }
        for f in files.dropLast(2) where !f.dirty { try? f.handle?.close(); f.handle = nil }
    }

    private func newPart(carrying: [Chunk] = [], from old: [Epoch: Int64]? = nil, startNs: Int64? = nil) throws {
        let t = now(), stamp = Recorder.utc(t), n = (files.last { $0.head.session == session }.flatMap { Int($0.part.name.dropLast(4).suffix(3)) } ?? 0) + 1
        let u = folder.appendingPathComponent("\(session)_\(String(format: "%03d", n)).skr")
        let head = FileHead(session: session, createdUtc: stamp, source: playing ? "example" : "device", app: "edgehold-ios", streams: current)
        // Where each sensor's own clock stands now. Kept in the file, so that late data finds its part even after the app was killed.
        let from = old ?? offset.mapValues { t - $0 }
        let marks = Json.object(Dictionary(uniqueKeysWithValues: from.map { ("\($0.key.stream)/\($0.key.epoch)", .int($0.value)) }))
        var d = Chunk.magic
        d.append(try Chunk.head(head).encoded())
        if carrying.isEmpty { d.append(try Chunk.event(Event(hostNs: t, kind: .note, data: ["part": .int(Int64(n)), "from_dev_ns": marks])).encoded()) }
        for c in carrying { if case .head = c { continue }; d.append(try c.encoded()) }
        for e in mounts where carrying.isEmpty { d.append(try Chunk.event(e).encoded()) }  // the analysis counts these to know which runs share a mounting
        guard FileManager.default.createFile(atPath: u.path, contents: nil, attributes: Recorder.fileAttributes) else { throw SkrError("cannot create \(u.lastPathComponent)") }
        let h = try FileHandle(forWritingTo: u)
        try h.write(contentsOf: d); try h.synchronize()
        files.append(Open(part: Part(name: u.lastPathComponent, url: u, startNs: startNs ?? t, endNs: nil, size: d.count), head: head, from: from, handle: h))
    }

    #if os(iOS)
    /// Must stay writable while the phone is locked in a pocket.
    static let fileAttributes: [FileAttributeKey: Any]? = [.protectionKey: FileProtectionType.completeUntilFirstUserAuthentication]
    #else
    static let fileAttributes: [FileAttributeKey: Any]? = nil
    #endif

    private static func reopen(_ u: URL) throws -> Open {
        let d = try Data(contentsOf: u), s = try SkrFile(d)
        guard let h = s.head else { throw SkrError("no header") }
        if s.goodLength < d.count { let f = try FileHandle(forWritingTo: u); try f.truncate(atOffset: UInt64(s.goodLength)); try f.synchronize(); try f.close() }
        var from: [Epoch: Int64] = [:], start: Int64 = 0, end: Int64 = 0
        for c in s.chunks {
            switch c {
            case .event(let e):
                if start == 0 { start = e.hostNs }
                end = max(end, e.hostNs)
                if e.kind == .note, case .object(let m)? = e.data["from_dev_ns"] {
                    for (k, v) in m { let p = k.split(separator: "/"); if p.count == 2, let a = UInt8(p[0]), let b = UInt32(p[1]), let t = v.int { from[Epoch(stream: a, epoch: b)] = t } }
                }
            case .imu(let b): end = max(end, b.hostNs ?? 0)
            case .beat(let b): end = max(end, b.hostNs)
            case .fix(let f): end = max(end, f.hostNs)
            default: break
            }
        }
        return Open(part: Part(name: u.lastPathComponent, url: u, startNs: start, endNs: end, size: s.goodLength), head: h, from: from, handle: nil)
    }

    /// Frames of one boot already on disk, for `BootLink.restore`. Block starts are multiples of 13 samples there.
    public func framesOnDisk() -> [UInt32: (device: String, frames: [ClosedRange<Int64>], lastDevNs: Int64)] {
        var out: [UInt32: (device: String, ledger: Ledger, last: Int64)] = [:]
        for f in files where f.part.startNs > now() - 36 * 3600 * 1_000_000_000 {
            guard let s = try? SkrFile(Data(contentsOf: f.part.url)) else { continue }
            let boots = Dictionary(uniqueKeysWithValues: f.head.streams.filter { $0.device.hasPrefix("edgehold-boot ") }.map { ($0.id, $0.device) }), n = UInt64(BootProtocol.samplesPerFrame)
            for case .imu(let b) in s.chunks {
                guard let dev = boots[b.stream], b.index0 % n == 0 else { continue }
                var e = out[b.epoch] ?? (dev, Ledger(), .min)
                let i = Int64(b.index0 / n)
                e.ledger.add(max(0, i - Int64(b.lost) / Int64(n))...i); e.last = max(e.last, b.devNs)
                out[b.epoch] = e
            }
        }
        return out.mapValues { ($0.device, $0.ledger.spans, $0.last) }
    }

    static func utc(_ ns: Int64) -> String { ISO8601DateFormatter().string(from: Date(timeIntervalSince1970: Double(ns) / 1e9)) }
    static func day(_ ns: Int64) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd"
        return f.string(from: Date(timeIntervalSince1970: Double(ns) / 1e9))
    }
}
