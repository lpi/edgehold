import XCTest
@testable import EdgeholdCore

struct Rng: RandomNumberGenerator { var s: UInt64; mutating func next() -> UInt64 { s &+= 0x9E37_79B9_7F4A_7C15; var z = s; z = (z ^ z >> 30) &* 0xBF58_476D_1CE4_E5B9; z = (z ^ z >> 27) &* 0x94D0_49BB_1331_11EB; return z ^ z >> 31 } }

/// A boot as PROTOCOL.md describes it, for tests: stores first, sends second, forgets only what was acknowledged, drops new frames when full.
final class SimBoot {
    struct Stored { var frame: Data, index: UInt32 }
    var flash: [(boot: UInt32, frames: [Stored])] = [], id: UInt32 = 0, next: UInt32 = 0, lostRun: UInt32 = 0, t = 0.0
    var made: [UInt32: Set<UInt32>] = [:], dropped = 0
    let side: UInt8, room: Int
    var reply: (Data) -> Void = { _ in }, storedOut: (Data) -> Void = { _ in }
    var sends: [(UInt32, UInt32, UInt32)] = []
    init(side: UInt8, room: Int, id: UInt32) { self.side = side; self.room = room; restart(id) }
    var info: Data { var d = Data([1, side, 0xD4, 1]); d.put(id); d.append(contentsOf: [side, 1, 2, 3, 4, 5, 6, 7]); d.put(UInt16(clamping: room)); d.put(UInt16(0)); return d }
    func restart(_ i: UInt32) { id = i; next = 0; lostRun = 0; t = 0; sends = []; flash.append((i, [])) }

    /// Records one frame; returns it if it was stored. Samples say which frame they are from.
    func record() -> Data? {
        defer { next += 1; t += 13 / 104.0 }
        guard flash.reduce(0, { $0 + $1.frames.count }) < room else { lostRun += 1; dropped += 1; return nil }
        var d = Data([0x1D, 0xD4, 0, 0]); d.put(id); d.put(UInt32(t * 32768)); d.put(UInt16(32768.0 / 104 * 64)); d.put24(next); d.put24(lostRun)
        for s in 0..<13 { for k in 0..<6 { d.put(Int16(truncatingIfNeeded: Int(next) * 13 + s + 1000 * k)) } }
        d.put(crc32(d))
        lostRun = 0
        flash[flash.count - 1].frames.append(Stored(frame: d, index: next)); made[id, default: []].insert(next)
        return d
    }
    func beat() -> Data { var d = Data(); d.put(id); d.put(UInt32(t * 32768)); d.put24(next); d.append(0); d.put(UInt16(3900)); d.append(contentsOf: [0, 0]); return d }

    func command(_ c: Data) {
        switch c.first! {
        case 1:
            let l = flash.filter { !$0.frames.isEmpty }
            var d = Data([0x81, UInt8(l.count)])
            for b in l { d.put(b.boot); d.put24(b.frames.first!.index); d.put24(b.frames.last!.index) }
            reply(d)
        case 2: sends.append((c.at(1), c.u24(5), c.u24(8)))
        case 3:
            let b: UInt32 = c.at(1), i = c.u24(5)
            if let k = flash.firstIndex(where: { $0.boot == b }) { flash[k].frames.removeAll { $0.index <= i } }
        default: break
        }
    }
    func serve(_ n: Int, drop: () -> Bool) {
        guard !sends.isEmpty else { return }
        let (b, first, count) = sends[0]
        let all = flash.first { $0.boot == b }?.frames.filter { $0.index >= first && $0.index < first + count } ?? []
        for f in all where !drop() { storedOut(f.frame) }
        sends.removeFirst()
        var d = Data([0x82]); d.put(b); d.put24(first); d.put24(count); d.put24(UInt32(all.count)); reply(d)
    }
}

final class BootTests: XCTestCase {
    var folder: URL!
    override func setUp() { folder = FileManager.default.temporaryDirectory.appendingPathComponent("edgehold-\(UUID().uuidString)") }
    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    func onDisk() throws -> (have: [UInt32: Set<UInt32>], lost: Int, blocks: [ImuBlock]) {
        var have: [UInt32: Set<UInt32>] = [:], lost = 0, all: [ImuBlock] = []
        for u in try FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil) {
            for case .imu(let b) in try SkrFile(Data(contentsOf: u)).chunks {
                XCTAssertTrue(have[b.epoch, default: []].insert(UInt32(b.index0 / 13)).inserted, "stored twice")
                lost += Int(b.lost) / 13; all.append(b)
            }
        }
        return (have, lost, all)
    }

    /// Lost radio packets, lost connections, boot restarts, app kills with a torn write, Review taps. Nothing may disappear without being counted,
    /// and nothing may be acknowledged before it is in a file.
    func hurt(seed: UInt64, room: Int) throws -> (missing: Int, early: Int, dropped: Int, lost: Int) {
        var g = Rng(s: seed), clock: Int64 = 1_790_000_000_000_000_000, missing = 0, early = 0
        func chance(_ p: Double) -> Bool { Double.random(in: 0..<1, using: &g) < p }
        let boot = SimBoot(side: 1, room: room, id: UInt32.random(in: 1...UInt32.max, using: &g))
        var rec = try Recorder(folder: folder, now: { clock }), link = BootLink(name: "?"), up = false
        func wire() throws {
            link = BootLink(name: "?")
            for (id, x) in rec.framesOnDisk() { link.restore(boot: id, frames: x.frames, lastDevNs: x.lastDevNs) }
            link.write = { c in
                if c.first == 3 {  // what is being acknowledged must be in a file by now
                    let id: UInt32 = c.at(1), i = c.u24(5), d = try! self.onDisk().have[id] ?? []
                    early += (boot.flash.first { $0.boot == id }?.frames ?? []).filter { $0.index <= i && !d.contains($0.index) }.count
                }
                boot.command(c)
            }
            boot.reply = { [unowned link] in link.control($0) }
            boot.storedOut = { [unowned link] in link.frame($0, live: false, hostNs: clock) }
            rec.add(link); try rec.startDay()
        }
        try wire()
        for step in 0..<700 {
            clock += 125_000_000
            let f = boot.record(), quiet = step > 600  // the end: a good connection, so that everything can catch up
            if !up, quiet || chance(0.05) { up = true; link.connected(info: boot.info, mtu: 185) }
            else if up, !quiet, chance(0.02) { up = false; boot.sends = []; link.disconnected() }
            if up {
                if var f, !(chance(0.1) && !quiet) { if chance(0.03) && !quiet { f[50] ^= 4 }; link.frame(f, live: true, hostNs: clock + 9_000_000) }
                if chance(0.5) { link.beat(boot.beat(), hostNs: clock + 3_000_000) }
                if chance(0.5) { boot.serve(1) { !quiet && chance(0.05) } }
            }
            if step % 16 == 0 { rec.tick() }
            if chance(0.01) { rec.review() }
            if !quiet, chance(0.004) { boot.restart(UInt32.random(in: 1...UInt32.max, using: &g)); if up { up = false; link.disconnected() } }
            if !quiet, chance(0.004) {  // the app is killed; whatever was being written is torn
                if up { up = false; boot.sends = [] }
                let last = rec.files.last!.part
                let h = try FileHandle(forWritingTo: last.url); try h.seekToEnd()
                try h.write(contentsOf: Data("IMU_".utf8) + Data([200, 0, 0, 0, 1, 2, 3])); try h.close()
                rec = try Recorder(folder: folder, now: { clock }); try wire()
            }
        }
        rec.stopDay()
        let d = try onDisk()
        for (id, m) in boot.made { missing += m.subtracting(d.have[id] ?? []).count }
        for b in d.blocks { XCTAssertEqual(b.counts[0], Int16(truncatingIfNeeded: Int(b.index0) + 3000)); XCTAssertEqual(b.counts[3], Int16(truncatingIfNeeded: Int(b.index0))) }
        return (missing, early, boot.dropped, d.lost)
    }

    func testNothingIsLostSilently() throws {
        for seed in 0..<12 as Range<UInt64> {
            let r = try hurt(seed: seed, room: 100_000)
            XCTAssertEqual(r.missing, 0, "seed \(seed)"); XCTAssertEqual(r.early, 0, "seed \(seed)"); XCTAssertEqual(r.lost, 0)
            try FileManager.default.removeItem(at: folder)
        }
    }

    func testAFullBootIsReported() throws {
        var dropped = 0
        for seed in 20..<26 as Range<UInt64> {
            let r = try hurt(seed: seed, room: 40)
            XCTAssertEqual(r.missing, 0); XCTAssertEqual(r.early, 0)
            XCTAssertLessThanOrEqual(r.lost, r.dropped)  // those just before a restart are never told
            dropped += r.dropped
            try FileManager.default.removeItem(at: folder)
        }
        XCTAssertGreaterThan(dropped, 100, "the test never filled the boot")
    }

    func testAFullPhoneLosesNothing() throws {
        // A sink that refuses for a while, as when the disk is full: the boot must be asked again and must not be told to forget.
        final class Sink: SensorSink {
            var full = false, got = Set<UInt64>()
            func attach(_ h: StreamHead, from: SensorSource) -> UInt8 { 0 }
            func imu(_ b: ImuBlock) -> Bool { if full { return false }; got.insert(b.index0 / 13); return true }
            func beat(_ b: Beat) {}; func fix(_ f: Fix) {}; func pressure(_ p: Pressure) {}; func event(_ e: Event) {}; func status(_ t: String, from: SensorSource) {}
        }
        let s = Sink(), l = BootLink(name: "x"), b = SimBoot(side: 2, room: 999, id: 5)
        b.reply = { [unowned l] in l.control($0) }; b.storedOut = { [unowned l] in l.frame($0, live: false, hostNs: 0) }; l.write = { b.command($0) }
        l.start(s); l.connected(info: b.info, mtu: 517)
        for i in 0..<60 { s.full = (20..<40).contains(i); if let f = b.record() { l.frame(f, live: true, hostNs: Int64(i)) }; b.serve(1) { false }; if !s.full && i % 5 == 0 { l.persisted() } }
        for _ in 0..<5 { b.serve(1) { false }; l.persisted() }
        XCTAssertEqual(s.got.count, 60)
        XCTAssertEqual(b.flash[0].frames.count, 0)
    }

    func testSmallPacketsAndUnsetSideAreRefusedInWords() {
        final class Sink: SensorSink { var said = ""; func attach(_ h: StreamHead, from: SensorSource) -> UInt8 { 0 }; func imu(_ b: ImuBlock) -> Bool { true }; func beat(_ b: Beat) {}; func fix(_ f: Fix) {}; func pressure(_ p: Pressure) {}; func event(_ e: Event) {}; func status(_ t: String, from: SensorSource) { said = t } }
        let s = Sink(), l = BootLink(name: "x"); var wrote = 0
        l.write = { _ in wrote += 1 }; l.start(s)
        l.connected(info: SimBoot(side: 1, room: 9, id: 1).info, mtu: 158); XCTAssertTrue(s.said.contains("183"))
        l.connected(info: SimBoot(side: 0, room: 9, id: 1).info, mtu: 185); XCTAssertTrue(s.said.contains("left or right"))
        XCTAssertEqual(wrote, 0)
    }

    /// Same radio log, once through the firmware's importer in Python and once through this code: the same chunks, byte for byte, and the same scales.
    func testFramesBecomeTheSameChunksAsInPython() throws {
        final class Sink: SensorSink { var h: StreamHead?, b: [ImuBlock] = []; func attach(_ x: StreamHead, from: SensorSource) -> UInt8 { h = x; return 0 }; func imu(_ x: ImuBlock) -> Bool { b.append(x); return true }; func beat(_ b: Beat) {}; func fix(_ f: Fix) {}; func pressure(_ p: Pressure) {}; func event(_ e: Event) {}; func status(_ t: String, from: SensorSource) {} }
        let s = Sink(), l = BootLink(name: "x"), log = try fixture("ios/vectors/frames.rlog"), want = try SkrFile(fixture("ios/vectors/frames.skr"))
        l.start(s); l.connected(info: SimBoot(side: 1, room: 9, id: 1).info, mtu: 185)
        var i = 8
        while i < log.count { let n = Int(log.at(i + 2, UInt16.self)); l.frame(log.sub(i + 12, n), live: log[i] == 1, hostNs: log.at(i + 4)); i += 12 + n }
        XCTAssertEqual(s.b.count, 5)
        XCTAssertEqual(try s.b.map { try Chunk.imu($0).encoded() }, try want.chunks.compactMap { if case .imu = $0 { return try $0.encoded() } else { return nil } })
        var h = want.head!.streams[0]; h.device = s.h!.device
        XCTAssertEqual(s.h, h)
    }

    func testCountersWrap() {
        var u = Unwrap(bits: 24)
        XCTAssertEqual(u(0xFF_FFF0), 0xFF_FFF0); XCTAssertEqual(u(5), 0x100_0005); XCTAssertEqual(u.peek(0xFF_FFFF), 0xFF_FFFF)
        XCTAssertEqual(tickNs(32768), 1_000_000_000)
    }

    func testLedger() {
        var l = Ledger(); l.first = 3
        l.add(5...6); XCTAssertNil(l.contiguous); XCTAssertEqual(l.missing(through: 9), [3...4, 7...9])
        l.add(3...4); XCTAssertEqual(l.contiguous, 6); XCTAssertEqual(l.spans, [3...6])
        l.add(8...8); XCTAssertEqual(l.missing(through: 7), [7...7]); XCTAssertEqual(l.missing(through: 8), [7...7])
    }
}
