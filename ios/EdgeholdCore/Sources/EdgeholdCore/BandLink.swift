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
    private var stream: UInt8?, clock = BandClock(), early: [(BandBatch, Int64, Int)] = [], epoch: UInt32?
    private var line = Timeline(), kept: [Int: (BandBatch, Int64)] = [:], next = 0, skipped = 0, end: (epoch: UInt32, index: Int)?, rate = 100.0
    private var greetings = 0, stopping = false, lastSeq: UInt8?, recent: [(UInt8, Data)] = [], missing = 0, before: [[BandSample]] = []
    static let accRange = 32.0, gyroRange = 4000.0  // the band's range is NOT known. Chosen wide, so that the file never clips before the sensor; 1 mg steps are finer than the noise

    /// `keys`: 16 bytes each. Mi Fitness can keep an old key beside the new one, so several may be given.
    public init(name: String, side: StreamHead.Side, keys: [Data], now: @escaping () -> Int64, nonce: @escaping () -> Data = { Data((0..<16).map { _ in UInt8.random(in: 0...255) }) }) {
        self.name = name; self.side = side; self.keys = keys.filter { $0.count == 16 }; self.now = now; self.nonce = nonce
    }

    var head: StreamHead {
        StreamHead(id: 0, side: side, place: .cuff, device: "xiaomi smart band 10", rateHz: rate, accRangeG: Self.accRange, accScale: Self.accRange * 9.80665 / 32768,
                   gyroRangeDps: Self.gyroRange, gyroScale: Self.gyroRange * .pi / 180 / 32768, resolutionNs: clock.unitNs ?? 1000)
    }

    public func start(_ s: SensorSink) { sink = s; stopping = false; say("Searching") }
    public func persisted() {}

    /// Ends the workout on the band. The radio wrapper waits half a second, calls `finish()` and then disconnects.
    public func stop() { flush(last: true); stopping = true; if stage == .streaming || stage == .opening { command(workout(.paused)) }; if stage != .off { stage = .ready } }
    public func finish() { if stage == .ready, session != nil { command(workout(.finished)) } }

    // MARK: connection

    /// Notifications are on: begin.
    public func connected() {
        pieces = .init(); asking = nil; greetings = 0
        forget()
        guard keyIndex < keys.count else { if !wrongKeys { say("No key for this band yet") }; return }
        go(.session)
        write(BandWire.frame(.session, 0, BandWire.openSession))
        say("Connected, logging in")
    }

    private func forget() { seq = 0; sent = [:]; session = nil; login = nil; lastSeq = nil; recent = [] }

    /// The band opens a session: the answer to our greeting, or on its own in the middle of the stream. Then it has forgotten the keys, whatever we were doing, and says
    /// nothing until it is greeted again.
    private func opened(_ p: Data) {
        guard p.first == 2, stage != .login, !stopping else { return }  // the same answer can come twice
        greetings += 1
        if greetings > 4 { stage = .off; say("The band keeps starting the connection anew. Connecting again."); reconnect(); return }
        if stage != .session { stats.sessions += 1; say("The band started over, logging in again") }
        forget()
        hello()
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
            case .session: opened(p.payload)
            case .ack: break
            case .nack: for i in 0..<32 as Range<UInt8> where p.seq &+ i != seq { if let f = sent[p.seq &+ i] { write(f) } else { break } }  // from here on again
            case .data:
                write(BandWire.frame(.ack, p.seq))
                guard p.payload.count > 2 else { continue }
                if recent.contains(where: { $0.0 == p.seq && $0.1 == p.payload }) { stats.twice += 1; continue }
                if let l = lastSeq, 1..<128 ~= p.seq &- l { missing += Int(p.seq &- l) - 1; stats.framesMissing += Int(p.seq &- l) - 1 }
                recent.append((p.seq, p.payload)); if recent.count > 32 { recent.removeFirst() }
                lastSeq = p.seq
                guard p.payload[p.payload.startIndex] & 15 == 1 else { continue }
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
        case (8, 53): if session != nil, !stopping, let b = BandBatch(c) { batch(b, host) }
        default: stats.others["\(c.number(1) ?? 0)/\(c.number(2) ?? 0)", default: 0] += 1
        }
    }

    // MARK: samples

    private func batch(_ b: BandBatch, _ host: Int64) {
        if stage == .opening { go(.streaming); tries = 0; say("Receiving") }
        heard = host
        if let raw {
            for (k, l) in [("a", b.acc), ("g", b.gyro)] { for s in l { raw("\(host),\(k),\(s.stamp),\(s.x),\(s.y),\(s.z)\n") } }
        }
        // The band may send one message twice under two numbers.
        let again = !b.acc.isEmpty && before.contains(b.acc)
        if again { stats.twice += 1; return }
        before.append(b.acc); if before.count > 8 { before.removeFirst() }
        stats.add(b, host)
        let hole = missing
        missing = 0
        // The unit of the band's time stamps is disputed (ns or µs). Compare with the phone's clock for a moment before writing anything.
        if clock.unitNs == nil {
            early.append((b, host, hole))
            guard clock.learn(b.acc, host) else {
                if early.count == 100 { say("The band's time stamps make no sense. Only the raw file is written.") }
                if early.count > 100 { early.removeFirst() }
                return
            }
            stats.unitNs = clock.unitNs
            let e = early; early = []
            for (x, h, m) in e { store(x, h, m) }
        } else { store(b, host, hole) }
    }

    /// Same rules as blocks() in bandtool/bandtool/decode.py: the same stream gives the same bytes (bandtool/vectors/same_file.json).
    private func store(_ b: BandBatch, _ host: Int64, _ missing: Int) {
        guard let unit = clock.unitNs else { return }
        if b.acc.isEmpty { skipped += missing; return }
        kept[next] = (b, host)
        next += 1
        let stamps = b.acc.map { BandLink.ns($0.stamp, unit) }, before = line.rubbish
        put(line.add(next - 1, stamps, missing: skipped + missing))
        skipped = 0
        if line.rubbish > before { kept[next - 1] = nil; stats.unreadable += 1 }
    }

    private static func ns(_ stamp: UInt64, _ unit: Double) -> Int64 {
        let r = stamp.multipliedReportingOverflow(by: UInt64(unit))
        return r.overflow || r.partialValue > UInt64(Int64.max) ? .max : Int64(r.partialValue)
    }

    /// Samples whose number and time are settled, as blocks: a new one where samples are missing inside a message.
    private func put(_ settled: [Timeline.Placed]) {
        guard let unit = clock.unitNs, let sink else { return }
        for p in settled {
            guard let (b, host) = kept.removeValue(forKey: p.tag) else { continue }
            if stream == nil { rate = BandLink.declared(p.periodNs); stream = sink.attach(head, from: self) }
            let mate = BandLink.pairs(b.acc.map { BandLink.ns($0.stamp, unit) }, b.gyro.map { BandLink.ns($0.stamp, unit) }, p.periodNs), n = p.index.count
            stats.unpaired += mate.filter { $0 < 0 }.count
            if p.lateNs.count < n { stats.oneStamp += 1 }
            for v in p.lateNs { let x = Double(v); stats.late += x * x; stats.lates += 1 }
            if let e = end, e.epoch != p.epoch { end = nil }
            var k = 0
            while k < n {
                if mate[k] < 0 { k += 1; continue }
                var m = k + 1
                while m < n && mate[m] >= 0 && p.index[m] == p.index[m - 1] + 1 { m += 1 }
                var counts: [Int16] = []
                counts.reserveCapacity(6 * (m - k))
                func add(_ v: Float, _ scale: Double) { let c = (Double(v) / scale).rounded(); if abs(c) > 32767 { stats.beyond += 1 }; counts.append(Int16(max(-32768, min(32767, c.isNaN ? 0 : c)))) }
                for i in k..<m {
                    let a = b.acc[i], g = b.gyro[mate[i]]
                    for v in [a.x, a.y, a.z] { add(v, head.accScale) }
                    for v in [g.x, g.y, g.z] { add(v, head.gyroScale!) }
                }
                let block = ImuBlock(stream: stream!, epoch: epoch! &+ p.epoch, index0: UInt64(p.index[k]), devNs: p.tNs[k], periodNs: p.periodNs,
                                     lost: end.map { UInt32(clamping: p.index[k] - $0.index - 1) } ?? 0, hostNs: host, counts: counts)
                if !sink.imu(block) { stats.notStored += m - k }
                end = (p.epoch, p.index[m - 1])
                k = m
            }
        }
        stats.lost = line.lost; stats.gaps = line.losses; stats.longest = line.longest; stats.pauses = line.pauses; stats.pauseNs = line.pauseNs; stats.periodNs = line.period
    }

    /// For every accelerometer sample the gyro sample that belongs to it, or -1. As many of both: one to one. Otherwise the nearest stamp, at most one period away.
    /// An accelerometer sample without one is left out rather than given an invented value, and counts as missing.
    static func pairs(_ a: [Int64], _ g: [Int64], _ period: Double) -> [Int] {
        if a.count == g.count { return Array(a.indices) }
        return a.map { t in
            guard let j = g.indices.min(by: { (g[$0] - t).magnitude < (g[$1] - t).magnitude }), Double((g[j] - t).magnitude) <= period else { return -1 }
            return j
        }
    }

    /// `rate_hz` of the header: the nearest usual rate, so that it does not change with every start. The measured period stands in every block.
    static func declared(_ periodNs: Double) -> Double {
        let hz = 1e9 / periodNs
        return [25, 50, 100, 104, 120, 200, 208, 400, 416].min { max($0 / hz, hz / $0) < max($1 / hz, hz / $1) }!
    }

    /// The last second of samples waits for the ones after it, because only they show whether a late stamp was a loss.
    public func flush(last: Bool) { put(last ? line.finish() : line.hurry()) }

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
    public internal(set) var acc = 0, gyro = 0, batches = 0, drops = 0, restarts = 0, gaps = 0, lost = 0, longest = 0, pauses = 0, pauseNs: Int64 = 0, sessions = 0, twice = 0, framesMissing = 0, unpaired = 0, oneStamp = 0, beyond = 0, unreadable = 0, notStored = 0
    public internal(set) var topAcc: Float = 0, topGyro: Float = 0, atTop = 0
    var periodNs: Double?, late = 0.0, lates = 0
    var lostPercent: Double { acc + lost > 0 ? 100 * Double(lost) / Double(acc + lost) : 0 }
    var t0: Int64?, t1: Int64 = 0, recent: [(Int64, Int, Int)] = []

    mutating func add(_ b: BandBatch, _ host: Int64) {
        t0 = t0 ?? host; t1 = host; batches += 1; acc += b.acc.count; gyro += b.gyro.count
        recent.append((host, b.acc.count, b.gyro.count)); recent.removeAll { host - $0.0 > 10_000_000_000 }
        for s in b.acc {
            for v in [abs(s.x), abs(s.y), abs(s.z)] { if v > topAcc { topAcc = v; atTop = 1 } else if v == topAcc { atTop += 1 } }
        }
        for s in b.gyro { topGyro = max(topGyro, abs(s.x), abs(s.y), abs(s.z)) }
    }

    func line(_ t: Int64) -> String {
        guard let f = recent.first, t1 > f.0 else { return "Receiving" }
        let s = Double(t1 - f.0) / 1e9, n = recent.dropFirst()
        return String(format: "%.0f acc/s, %.0f gyro/s", Double(n.reduce(0) { $0 + $1.1 }) / s, Double(n.reduce(0) { $0 + $1.2 }) / s) + (lost > 0 ? String(format: ", %.1f %% lost", lostPercent) : "") + (battery.map { ", battery \($0) %" } ?? "")
    }

    /// The report the tester sends back. It holds no key and no address.
    public var report: String {
        guard let t0, t1 > t0 else { return "No motion data received yet." }
        let s = Double(t1 - t0) / 1e9
        func f(_ v: Double, _ d: Int = 1) -> String { String(format: "%.\(d)f", v) }
        var l = ["Received for \(f(s, 0)) s", "Accelerometer \(f(Double(acc) / s)) samples/s, gyro \(f(Double(gyro) / s)) samples/s, \(f(Double(batches) / s)) messages/s"]
        l.append("Time stamps count in " + (unitNs == 1 ? "ns" : unitNs == 1e3 ? "µs" : unitNs == 1e6 ? "ms" : "an unknown unit") + (oneStamp > 0 ? ", one stamp per message in \(oneStamp) messages" : ""))
        if let p = periodNs { l.append("By the band's own clock \(f(1e9 / p, 2)) samples/s") }
        l.append("Lost while connected: \(lost) samples, \(f(lostPercent, 2)) %, in \(gaps) places, the longest \(f(Double(longest) * (periodNs ?? 0) / 1e9, 2)) s")
        l.append("Silences of more than a second: \(pauses), \(f(Double(pauseNs) / 1e9)) s in all; lost connections \(drops), session started over \(sessions), stream opened again \(restarts)")
        l.append("Sent twice and dropped: \(twice) messages; missing by their number: \(framesMissing)" + (lates > 0 ? "; time stamps scatter by \(f((late / Double(lates)).squareRoot() / 1e6)) ms" : ""))
        l.append("Largest accelerometer value \(f(Double(topAcc) / 9.80665, 2)) g, seen \(atTop) times (many times after hard knocks = the sensor's limit)")
        l.append("Largest gyro value \(f(Double(topGyro), 2)) (rad/s: turn the band by hand, about 5 to 10; hundreds would mean degrees)")
        if unpaired + beyond + unreadable + notStored > 0 { l.append("Accelerometer samples without gyro \(unpaired), beyond the file's range \(beyond), unreadable messages \(unreadable), not stored \(notStored)") }
        if !others.isEmpty { l.append("Other messages: " + others.sorted { $0.key < $1.key }.map { "\($0.key) x\($0.value)" }.joined(separator: ", ")) }
        // The same limits as the desk test. Silences count in the rate, because it is taken over the whole time.
        let fast = Double(acc) / s >= 95 && Double(gyro) / s >= 95, whole = lostPercent < 1
        l.append(s < 600 ? "Not yet 10 minutes" : fast && whole ? "PASS: both sensors at 95/s or more for 10 minutes, less than 1 % lost" : "FAIL: " + [fast ? nil : "below 95 samples/s", whole ? nil : "1 % or more lost"].compactMap { $0 }.joined(separator: " and "))
        return l.joined(separator: "\n")
    }
}
