import Foundation

/// One Xiaomi Smart Band 10, without any radio: login, opening the raw stream, keeping it open, and turning samples into `.skr` blocks.
/// UNTESTED ON HARDWARE. The tests play the band's part from the same notes, so they cannot show that a real band agrees.
///
/// The band keeps nothing: what is not received is gone. So there is nothing to acknowledge, and gaps stay gaps.
public final class BandLink: SensorSource {
    public let name: String
    public let owesData = false
    public var write: (Data) -> Void = { _ in }
    public var reconnect: () -> Void = {}          // the conversation is stuck: drop the connection and start over
    public var raw: ((String) -> Void)?            // every sample as the band sent it, one CSV line each
    public private(set) var stats = BandStats()

    public enum Stage: Equatable { case off, session, login, ready, closing, opening, streaming }
    public private(set) var stage = Stage.off

    private let side: StreamHead.Side, keys: [Data], now: () -> Int64, nonce: () -> Data
    private weak var sink: SensorSink?
    private var keyIndex = 0, wrongKeys = false
    private var pieces = BandWire.Assembler(), seq: UInt8 = 0, sent: [UInt8: Data] = [:], login: BandLogin?, session: BandLogin.Session?
    private var since: Int64 = 0, keptAt: Int64 = 0, heard: Int64 = 0, shown: Int64 = 0, tries = 0, asking: Int64?
    private var stream: UInt8?, clock = BandClock(), early: [(BandBatch, Int64)] = [], epoch: UInt32?, index: UInt64 = 0, last: Int64?
    static let rate = 100.0, accRange = 32.0, gyroRange = 4000.0  // the band's range is NOT known. Chosen wide, so that the file never clips before the sensor; 1 mg steps are finer than the noise

    /// `keys`: 16 bytes each. Mi Fitness can keep an old key beside the new one, so several may be given.
    public init(name: String, side: StreamHead.Side, keys: [Data], now: @escaping () -> Int64, nonce: @escaping () -> Data = { Data((0..<16).map { _ in UInt8.random(in: 0...255) }) }) {
        self.name = name; self.side = side; self.keys = keys.filter { $0.count == 16 }; self.now = now; self.nonce = nonce
    }

    var head: StreamHead {
        StreamHead(id: 0, side: side, place: .cuff, device: "xiaomi smart band 10", rateHz: Self.rate, accRangeG: Self.accRange, accScale: Self.accRange * 9.80665 / 32768,
                   gyroRangeDps: Self.gyroRange, gyroScale: Self.gyroRange * .pi / 180 / 32768, resolutionNs: clock.unitNs ?? 1000)
    }

    public func start(_ s: SensorSink) { sink = s; say("Searching") }
    public func persisted() {}

    /// Ends the workout on the band. The radio wrapper waits half a second, calls `finish()` and then disconnects.
    public func stop() { if stage == .streaming || stage == .opening { command(workout(.paused)) }; if stage != .off { stage = .ready } }
    public func finish() { if stage == .ready, session != nil { command(workout(.finished)) } }

    // MARK: connection

    /// Notifications are on: begin.
    public func connected() {
        pieces = .init(); seq = 0; sent = [:]; session = nil; login = nil; asking = nil
        guard keyIndex < keys.count else { if !wrongKeys { say("No key for this band yet") }; return }
        go(.session)
        write(BandWire.frame(.session, 0, BandWire.openSession))
        say("Connected, logging in")
    }

    public func disconnected() {
        if stage != .off { stats.drops += 1 }
        stage = .off; session = nil
        if !wrongKeys { say("Connection lost, searching") }
    }

    private func go(_ s: Stage) { stage = s; since = now() }

    /// Call about ten times a second.
    public func step() {
        let t = now(), waited = t - since
        switch stage {
        case .off, .ready: break
        case .login where asking != nil:  // someone has to accept on the band's screen: ask again every 5 s, for 3 minutes
            if t - asking! > 180_000_000_000 { asking = nil; stage = .off; say("Nobody accepted on the band. Trying again."); reconnect() } else if waited > 5_000_000_000 { hello() }
        case .session, .login:
            if waited > 8_000_000_000 { stage = .off; say("The band does not answer. Close Mi Fitness completely, then wait."); reconnect() }
        case .closing:  // a workout left open would block the new one, so it was finished first
            if waited > 500_000_000 { go(.opening); keptAt = t; command(workout(.started)) }
        case .opening, .streaming:
            if t - keptAt > 24_000_000_000 { keptAt = t; command(workout(.started)) }  // without this the band stops by itself
            if t - max(heard, since) > 6_000_000_000 {
                tries += 1; stats.restarts += 1
                if tries > 3 { tries = 0; stage = .off; say("No motion data from the band. Connecting again."); reconnect() } else { say("No motion data. Opening it again."); open() }
            } else if stage == .streaming, t - shown > 2_000_000_000 { shown = t; say(stats.line(t)) }
        }
    }

    private func open() { go(.closing); command(workout(.finished)) }

    private func workout(_ w: BandCommand.Workout) -> Data {
        BandCommand.workout(w, unix: UInt64(max(0, now() / 1_000_000_000)), utcQuarters: TimeZone.current.secondsFromGMT() / 900)
    }

    private func command(_ c: Data) {
        let body = session.map { Data([1, 2]) + BandCrypto.ctr($0.toBand, c) } ?? Data([1, 1]) + c  // channel 1; 1 plain, 2 encrypted
        let f = BandWire.frame(.data, seq, body)
        sent[seq] = f; seq &+= 1
        write(f)
    }

    // MARK: what the band says

    /// Bytes as they arrive, with the time taken in the Bluetooth callback.
    public func received(_ d: Data, hostNs: Int64) {
        guard stage != .off else { return }
        for p in pieces.add(d) {
            switch p.kind {
            case .session: if stage == .session { hello() }
            case .ack: break
            case .nack: for i in 0..<32 as Range<UInt8> where p.seq &+ i != seq { if let f = sent[p.seq &+ i] { write(f) } else { break } }  // from here on again
            case .data:
                write(BandWire.frame(.ack, p.seq))
                guard p.payload.count > 2, p.payload[p.payload.startIndex] & 15 == 1 else { continue }
                var body = Data(p.payload.dropFirst(2))
                if p.payload[p.payload.startIndex + 1] == 2 { guard let s = session else { continue }; body = BandCrypto.ctr(s.fromBand, body) }
                if let c = Proto(body) { handle(c, hostNs) } else { stats.unreadable += 1 }
            }
        }
    }

    private func hello() {
        let l = BandLogin(key: keys[keyIndex], phoneNonce: nonce())
        login = l; go(.login)
        epoch = epoch ?? crc32(l.phoneNonce)  // as random as the nonce, and the same in every implementation that replays one session
        command(l.hello)
    }

    private func handle(_ c: Proto, _ host: Int64) {
        switch (c.number(1) ?? 0, c.number(2) ?? 0) {
        case (1, 26):
            guard stage == .login, session == nil, let l = login else { return }
            guard let v = c.message(3)?.message(31), let n = v.bytes(1), let p = v.bytes(2) else { stage = .off; say("The band refused. Close Mi Fitness completely, then wait."); reconnect(); return }
            guard let a = l.answer(bandNonce: n, bandProof: p, phoneName: "Edgehold") else {
                keyIndex += 1; stage = .off
                if keyIndex < keys.count { reconnect() } else { wrongKeys = true; say("The key does not fit this band. Read it again: pairing the band anew changes it.") }
                return
            }
            command(a.command)  // still plain; everything after the band's yes is encrypted
            session = a.session
        case (1, 16):
            guard stage == .login, session == nil else { return }
            if asking == nil { asking = now(); say("Look at the band and accept the connection there.") }
        case (1, 27):
            guard stage == .login, session != nil else { return }
            if let r = c.message(3), let st = r.number(8), st != 0, r.message(33) == nil { stage = .off; say("The band refused the login (\(st)). Close Mi Fitness completely, then wait."); reconnect(); return }
            go(.ready); say("Logged in, starting the motion stream")
            command(BandCommand.battery)
            tries = 0; open()
        case (2, 1): if let b = c.message(4)?.message(2)?.message(1)?.number(1), b <= 100 { stats.battery = Int(b) }
        case (8, 30): command(BandCommand.agree)
        case (8, 53): if stage == .opening || stage == .streaming, let b = BandBatch(c) { batch(b, host) }
        default: stats.others["\(c.number(1) ?? 0)/\(c.number(2) ?? 0)", default: 0] += 1
        }
    }

    // MARK: samples

    private func batch(_ b: BandBatch, _ host: Int64) {
        if stage == .opening { go(.streaming); tries = 0; say("Receiving") }
        heard = host
        stats.add(b, host)
        if let raw {
            for (k, l) in [("a", b.acc), ("g", b.gyro)] { for s in l { raw("\(host),\(k),\(s.stamp),\(s.x),\(s.y),\(s.z)\n") } }
        }
        // The unit of the band's time stamps is disputed (ns or µs). Compare with the phone's clock for a moment before writing anything.
        if clock.unitNs == nil {
            early.append((b, host))
            guard clock.learn(b.acc, host) else {
                if early.count == 100 { say("The band's time stamps make no sense. Only the raw file is written.") }
                if early.count > 100 { early.removeFirst() }
                return
            }
            stats.unitNs = clock.unitNs
            let e = early; early = []
            for (x, h) in e { store(x, h) }
        } else { store(b, host) }
    }

    private func store(_ b: BandBatch, _ host: Int64) {
        guard let unit = clock.unitNs, let sink, !b.acc.isEmpty else { return }
        let nominal = 1e9 / Self.rate
        var a = b.acc.map { (t: Int64(Double($0.stamp) * unit), s: $0) }
        if a.count > 1, a.first!.t == a.last!.t {  // one stamp for the whole batch: taken as the time of its last sample
            stats.oneStamp += 1
            for i in a.indices { a[i].t -= Int64(Double(a.count - 1 - i) * nominal) }
        }
        if let l = last {
            if a.last!.t < l - 1_000_000_000 { epoch! &+= 1; index = 0; last = nil }  // the band's clock began again
            else { a.removeAll { $0.t <= l } }  // sent twice
        }
        // The gyro sample nearest in time, at most half a period away. An accelerometer sample without one is left out rather than given an invented value.
        let g = b.gyro.map { (t: Int64(Double($0.stamp) * unit), s: $0) }, single = b.gyro.count == b.acc.count && b.gyro.first?.stamp == b.gyro.last?.stamp
        let pairs: [(t: Int64, a: BandSample, g: BandSample)] = a.compactMap { x in
            if single { let i = b.acc.firstIndex(of: x.s)!; return (x.t, x.s, b.gyro[i]) }
            guard let y = g.min(by: { abs($0.t - x.t) < abs($1.t - x.t) }), Double(abs(y.t - x.t)) <= nominal / 2 + 1 else { return nil }
            return (x.t, x.s, y.s)
        }
        stats.unpaired += a.count - pairs.count
        guard let t0 = pairs.first?.t, let t1 = pairs.last?.t else { return }
        if let l = last { let miss = Int64((Double(t0 - l) / nominal).rounded()) - 1; if miss > 2 { index += UInt64(miss); stats.gaps += 1; stats.gapNs += t0 - l } }
        if stream == nil { stream = sink.attach(head, from: self) }
        var counts: [Int16] = []
        func put(_ v: Float, _ scale: Double) { let c = (Double(v) / scale).rounded(); if abs(c) > 32767 { stats.beyond += 1 }; counts.append(Int16(max(-32768, min(32767, c.isFinite ? c : 0)))) }
        for p in pairs { for v in [p.a.x, p.a.y, p.a.z] { put(v, head.accScale) }; for v in [p.g.x, p.g.y, p.g.z] { put(v, head.gyroScale!) } }
        let ok = sink.imu(ImuBlock(stream: stream!, epoch: epoch!, index0: index, devNs: t0, periodNs: pairs.count > 1 ? Double(t1 - t0) / Double(pairs.count - 1) : nominal, hostNs: host, counts: counts,
                                   offsetsUs: pairs.map { Int32(clamping: ($0.t - t0 + 500) / 1000) }))
        if !ok { stats.notStored += pairs.count }
        index += UInt64(pairs.count); last = t1
    }

    private func say(_ t: String) { sink?.status(t, from: self) }
}

/// Finds out whether the band counts in ns, µs or ms, by comparing two seconds of its stamps with the phone's clock.
struct BandClock {
    private(set) var unitNs: Double?
    private var first: (UInt64, Int64)?
    mutating func learn(_ s: [BandSample], _ host: Int64) -> Bool {
        guard let l = s.last?.stamp else { return false }
        guard let f = first, l >= f.0 else { first = (l, host); return false }
        guard host - f.1 > 2_000_000_000, l > f.0 else { return false }
        let r = Double(host - f.1) / Double(l - f.0)
        unitNs = [1, 1e3, 1e6].first { r / $0 > 0.5 && r / $0 < 2 }
        if unitNs == nil { first = (l, host) }
        return unitNs != nil
    }
}

/// What the first test of a real band has to answer.
public struct BandStats {
    public internal(set) var battery: Int?, unitNs: Double?, others: [String: Int] = [:]
    public internal(set) var acc = 0, gyro = 0, batches = 0, drops = 0, restarts = 0, gaps = 0, gapNs: Int64 = 0, unpaired = 0, oneStamp = 0, beyond = 0, unreadable = 0, notStored = 0
    public internal(set) var topAcc: Float = 0, topGyro: Float = 0, atTop = 0
    var t0: Int64?, t1: Int64 = 0, stamp0: UInt64?, stamp1: UInt64 = 0, stamps = 0, recent: [(Int64, Int, Int)] = []

    mutating func add(_ b: BandBatch, _ host: Int64) {
        t0 = t0 ?? host; t1 = host; batches += 1; acc += b.acc.count; gyro += b.gyro.count
        recent.append((host, b.acc.count, b.gyro.count)); recent.removeAll { host - $0.0 > 10_000_000_000 }
        for s in b.acc {
            for v in [abs(s.x), abs(s.y), abs(s.z)] { if v > topAcc { topAcc = v; atTop = 1 } else if v == topAcc { atTop += 1 } }
            if stamp0 == nil { stamp0 = s.stamp }
            if s.stamp > stamp1 { stamp1 = s.stamp; stamps += 1 }
        }
        for s in b.gyro { topGyro = max(topGyro, abs(s.x), abs(s.y), abs(s.z)) }
    }

    func line(_ t: Int64) -> String {
        guard let f = recent.first, t1 > f.0 else { return "Receiving" }
        let s = Double(t1 - f.0) / 1e9, n = recent.dropFirst()
        return String(format: "%.0f acc/s, %.0f gyro/s", Double(n.reduce(0) { $0 + $1.1 }) / s, Double(n.reduce(0) { $0 + $1.2 }) / s) + (battery.map { ", battery \($0) %" } ?? "")
    }

    /// The report the tester sends back. It holds no key and no address.
    public var report: String {
        guard let t0, t1 > t0 else { return "No motion data received yet." }
        let s = Double(t1 - t0) / 1e9
        func f(_ v: Double, _ d: Int = 1) -> String { String(format: "%.\(d)f", v) }
        var l = ["Received for \(f(s, 0)) s", "Accelerometer \(f(Double(acc) / s)) samples/s, gyro \(f(Double(gyro) / s)) samples/s, \(f(Double(batches) / s)) messages/s"]
        l.append("Time stamps count in " + (unitNs == 1 ? "ns" : unitNs == 1e3 ? "µs" : unitNs == 1e6 ? "ms" : "an unknown unit") + (oneStamp > 0 ? ", one stamp per message in \(oneStamp) messages" : ""))
        if let u = unitNs, let a = stamp0, stamps > 1, stamp1 > a { l.append("By the band's own clock \(f(Double(stamps - 1) / (Double(stamp1 - a) * u / 1e9), 2)) samples/s with different stamps") }
        l.append("Gaps: \(gaps), \(f(Double(gapNs) / 1e9)) s in all; lost connections \(drops), stream opened again \(restarts)")
        l.append("Largest accelerometer value \(f(Double(topAcc) / 9.80665, 2)) g, seen \(atTop) times (many times after hard knocks = the sensor's limit)")
        l.append("Largest gyro value \(f(Double(topGyro), 2)) (rad/s: turn the band by hand, about 5 to 10; hundreds would mean degrees)")
        if unpaired + beyond + unreadable + notStored > 0 { l.append("Accelerometer samples without gyro \(unpaired), beyond the file's range \(beyond), unreadable messages \(unreadable), not stored \(notStored)") }
        if !others.isEmpty { l.append("Other messages: " + others.sorted { $0.key < $1.key }.map { "\($0.key) x\($0.value)" }.joined(separator: ", ")) }
        l.append(s >= 600 && Double(acc) / s >= 95 && Double(gyro) / s >= 95 ? "PASS: both sensors at 95/s or more for 10 minutes" : s < 600 ? "Not yet 10 minutes" : "FAIL: below 95 samples/s")
        return l.joined(separator: "\n")
    }
}
