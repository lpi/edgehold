import XCTest
@testable import EdgeholdCore

func hex(_ x: String) -> Data { let s = Array(x.utf8); func v(_ c: UInt8) -> UInt8 { c < 58 ? c - 48 : c - 87 }; return Data(stride(from: 0, to: s.count, by: 2).map { v(s[$0]) << 4 | v(s[$0 + 1]) }) }

/// Jitter, losses, a session that starts over, and one file for both programs. The band is made up; no real one has been connected.
final class SameFileTests: XCTestCase {

    /// bandtool/vectors/same_file.json: the radio's pieces of three hard streams, and the file that bandtool makes of each. The same bytes must come out here.
    func testSameFileAsPython() throws {
        let all = try JSONDecoder().decode([String: [String: [[String]]]].self, from: fixture("bandtool/vectors/same_file.json"))
        XCTAssertEqual(all.count, 3)
        for (name, v) in all {
            let info = Dictionary(uniqueKeysWithValues: v["info"]!.map { ($0[0], $0[1]) }), found = Dictionary(uniqueKeysWithValues: v["found"]!.map { ($0[0], $0[1]) })
            var t = Int64(info["started"]!)!
            let s = BandTests.Sink(), l = BandLink(name: "x", side: .left, keys: [hex(info["key"]!)], now: { t }, nonce: { hex(info["phone_nonce"]!) })
            l.start(s); l.connected()
            for m in v["to_phone"]! { while Int64(m[0])! - t > 100_000_000 { t += 100_000_000; l.step() }; t = Int64(m[0])!; l.received(hex(m[1]), hostNs: t); l.step() }
            l.flush(last: true)
            var head = try XCTUnwrap(s.head, name); head.id = 0
            var mine = Chunk.magic
            mine.append(try Chunk.head(FileHead(session: "same", createdUtc: "2026-12-26T00:00:00Z", source: "test", app: "both", notes: name, streams: [head])).encoded())
            for var b in s.blocks { b.stream = 0; mine.append(try Chunk.imu(b).encoded()) }
            let want = hex(v["skr"]![0][0])
            XCTAssertEqual(mine.count, want.count, name)
            XCTAssertTrue(mine == want, "\(name): first difference at byte \(zip(mine, want).enumerated().first { $0.element.0 != $0.element.1 }?.offset ?? -1)")
            XCTAssertEqual(String(l.stats.acc), found["samples"], name); XCTAssertEqual(String(l.stats.lost), found["lost"], name); XCTAssertEqual(String(l.stats.gaps), found["places"], name)
            XCTAssertEqual(l.stats.sessions, name.hasPrefix("starts_over") ? 1 : 0)
        }
    }

    /// review/r-fw/ReviewTests.swift: sample k has stamp k periods; `keep` says which ones the band sends.
    func stream(rate: Double = 100, per: Int = 10, oneStamp: Bool = false, seconds: Double = 60, jitterMs: Double = 0, keep: (Int) -> Bool = { _ in true }) -> (BandTests.Sink, BandLink, [Int]) {
        var t: Int64 = 0, sent: [Int] = [], dice = Rng(s: 11)
        let s = BandTests.Sink(), l = BandLink(name: "x", side: .left, keys: [Data(0..<16)], now: { t })
        l.start(s)
        let band = FakeBand(key: Data(0..<16), unit: 1e3); var q: [(Data, Int64)] = []
        l.write = { band.write($0) }; band.send = { q.append(($0, $1)) }
        func pump() { while !q.isEmpty { let (d, h) = q.removeFirst(); l.received(d, hostNs: h) } }
        band.silent = true; band.connect(); l.connected(); pump()
        for _ in 0..<20 { t += 100_000_000; band.t = t; l.step(); pump() }
        for b in 0..<Int(seconds * rate) / per {
            t += Int64(Double(per) / rate * 1e9); band.t = t
            let k = Array(b * per ..< (b + 1) * per).filter(keep)
            sent += k
            func bell() -> Double { (0..<12).reduce(-6.0) { a, _ in a + Double.random(in: 0..<1, using: &dice) } }
            let at = k.map { i in UInt64((1e10 + Double(oneStamp ? (b + 1) * per - 1 : i) * 1e9 / rate + bell() * jitterMs * 1e6) / 1e3) }
            var m = Proto()
            for f in [5, 6] { for (i, j) in k.enumerated() { m = m.with(f, Proto().with(1, oneStamp ? at[0] : at[i]).withFloat(2, Float(j % 1000) / 100).withFloat(3, 0).withFloat(4, 1)) } }
            if !k.isEmpty { band.command(Proto().with(1, 8).with(2, 53).with(10, Proto().with(15, m)).data) }
            l.step(); pump()
        }
        l.flush(last: true)
        return (s, l, sent)
    }
    func numbers(_ s: BandTests.Sink) -> [Int] { s.blocks.flatMap { b in (0..<b.samples).map { Int(b.index0) + $0 } } }

    func testHolesInsideAMessageAreCounted() {
        for (n, keep) in [("none", { _ in true }), ("every 50th", { $0 % 50 != 7 }), ("two side by side", { $0 % 100 != 7 && $0 % 100 != 8 }), ("five", { !(3...7).contains($0 % 100) }), ("between messages", { $0 % 100 != 9 && $0 % 100 != 10 })] as [(String, (Int) -> Bool)] {
            let (s, l, sent) = stream(keep: keep)
            XCTAssertEqual(numbers(s), sent, n); XCTAssertEqual(l.stats.lost, sent.last! + 1 - sent.count, n); XCTAssertEqual(s.blocks.reduce(0) { $0 + Int($1.lost) }, l.stats.lost, n)
        }
    }

    func testNoGoodSampleIsThrownAwayAtAnyRate() {
        for (r, p) in [(50.0, 10), (98, 10), (104, 10), (104, 25), (104, 50), (120, 10), (200, 10)] {
            let (s, l, sent) = stream(rate: r, per: p, oneStamp: true)
            XCTAssertEqual(numbers(s), sent, "\(r) Hz, \(p) each"); XCTAssertEqual(l.stats.lost, 0); XCTAssertEqual(1e9 / s.blocks.last!.periodNs, r, accuracy: r * 1e-4)
        }
        XCTAssertEqual(stream(rate: 120, oneStamp: true).0.head!.rateHz, 120)
    }

    func testJitterIsNoLoss() {
        for ms in [4.0] {
            for r in [50.0, 100, 104, 120] {
                let (s, l, sent) = stream(rate: r, jitterMs: ms)
                XCTAssertLessThanOrEqual(l.stats.lost, 2, "\(ms) ms at \(r) Hz"); XCTAssertEqual(numbers(s).count, sent.count)
                let (_, m, some) = stream(rate: r, jitterMs: ms, keep: { $0 % 100 != 41 && ($0 / 10) % 40 != 17 }), gone = some.last! + 1 - some.count
                XCTAssertEqual(Double(m.stats.lost), Double(gone), accuracy: 0.05 * Double(gone), "\(ms) ms at \(r) Hz")
            }
        }
    }

    /// Whatever stamps come, the app must go on: no trap, numbers only go up, every accepted message comes out once.
    func testOddStampsDoNotStopTheApp() {
        var g = Rng(s: 3)
        for round in 0..<25 {
            var l = Timeline(), t: Int64 = Int64.random(in: 0...1 << 50, using: &g), out: [Timeline.Placed] = [], sent = 0
            for tag in 0..<Int.random(in: 1...220, using: &g) {
                let n = Int.random(in: 1...20, using: &g), kind = Int.random(in: 0..<40, using: &g)
                var s = (0..<n).map { t + Int64($0) * 10_000_000 + (round % 3 == 0 ? 0 : Int64.random(in: -9_000_000...9_000_000, using: &g)) }
                if round % 5 == 4 { s = [Int64](repeating: s[n - 1], count: n) }
                switch kind {
                case 0: s = s.map { _ in Int64.random(in: .min ... .max, using: &g) }
                case 1: s.reverse()
                case 2: s = s.map { _ in t }
                case 3: s[n / 2] += Int64.random(in: 0...50_000_000_000, using: &g)
                case 4: t = Int64.random(in: 0...1 << 61, using: &g)
                case 5: t += Int64.random(in: -900_000_000...3_000_000_000, using: &g)
                default: break
                }
                t = max(0, t + Int64(n) * 10_000_000)
                let bad = l.rubbish
                out += l.add(tag, s, missing: kind == 6 ? 200 : 0)
                if l.rubbish == bad { sent += 1 }
                if kind == 7 { out += l.hurry() }
            }
            out += l.finish()
            XCTAssertEqual(out.count, sent); XCTAssertEqual(out.map(\.tag), out.map(\.tag).sorted())
            for (a, b) in zip(out, out.dropFirst()) where a.epoch == b.epoch { XCTAssertGreaterThan(b.index.first!, a.index.last!) }
            for p in out { XCTAssertTrue(zip(p.index, p.index.dropFirst()).allSatisfy { $0 < $1 }); XCTAssertGreaterThan(p.periodNs, 0) }
        }
    }

    /// The band starts the session anew in the middle of the stream and has forgotten the keys. Before: ignored, 26 s without data.
    func testSessionThatStartsOver() {
        let b = FakeBand(key: Data(0..<16), unit: 1), s = BandTests.Sink(), l = BandLink(name: "x", side: .left, keys: [Data(0..<16)], now: { b.t })
        var q: [(Data, Int64)] = [], dropped = 0
        func pump() { while !q.isEmpty { let (d, h) = q.removeFirst(); l.received(d, hostNs: h) } }
        func again() { b.session = nil; b.login = nil; b.open = false; b.out(BandWire.frame(.session, 0, Data([2]))) }
        l.write = { b.write($0) }; b.send = { q.append(($0, $1)) }; l.reconnect = { dropped += 1 }
        l.start(s); b.connect(); l.connected()
        for _ in 0..<200 { b.step(); pump(); l.step(); pump() }
        XCTAssertEqual(l.stage, .streaming)
        let t0 = b.t; again(); pump()
        while l.stage != .streaming && b.t - t0 < 30_000_000_000 { b.step(); pump(); l.step(); pump() }
        XCTAssertEqual(l.stage, .streaming); XCTAssertLessThan(b.t - t0, 1_500_000_000); XCTAssertEqual(l.stats.sessions, 1); XCTAssertEqual(dropped, 0)
        for _ in 0..<200 { b.step(); pump(); l.step(); pump() }
        l.flush(last: true)
        XCTAssertEqual(Set(s.blocks.map(\.epoch)).count, 1, "the same clock goes on")
        // Without end: the first greeting and three more, then a new connection.
        for _ in 0..<2 { again(); pump(); for _ in 0..<10 { b.step(); pump(); l.step(); pump() } }
        XCTAssertEqual(dropped, 0); again(); pump()
        XCTAssertEqual(dropped, 1); XCTAssertEqual(l.stage, .off)
    }

    /// Review closes a file in the middle of the stream: nothing may be missing or twice.
    func testReviewInTheMiddle() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("edgehold-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: folder) }
        let b = FakeBand(key: Data(0..<16), unit: 1e3), l = BandLink(name: "x", side: .left, keys: [Data(0..<16)], now: { b.t })
        b.t = 1_790_000_000_000_000_000
        var q: [(Data, Int64)] = []
        l.write = { b.write($0) }; b.send = { q.append(($0, $1)) }
        func go(_ n: Int) { for _ in 0..<n { b.step(); while !q.isEmpty { let (d, h) = q.removeFirst(); l.received(d, hostNs: h) }; l.step(); while !q.isEmpty { let (d, h) = q.removeFirst(); l.received(d, hostNs: h) } } }
        let r = try Recorder(folder: folder, now: { b.t }); try r.startDay(); r.add(l)
        b.connect(); l.connected(); go(200); r.review()
        let first = try Data(contentsOf: r.finished().last!.part.url)
        go(200); XCTAssertEqual(try Data(contentsOf: r.finished().first!.part.url), first, "the finished file does not grow afterwards")
        r.stopDay()
        let all = try r.finished().flatMap { try SkrFile(Data(contentsOf: $0.part.url)).chunks.compactMap { c -> ImuBlock? in if case .imu(let x) = c { return x } else { return nil } } }
        XCTAssertEqual(all.flatMap { x in (0..<x.samples).map { Int(x.index0) + $0 } }, Array(0..<b.made))
        XCTAssertTrue(try r.finished().allSatisfy { try SkrFile(Data(contentsOf: $0.part.url)).head!.source == "device" })
    }

    /// A played example is marked, ends when a real sensor comes, and never shares a file with it.
    func testExampleIsMarkedAndGivesWay() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("edgehold-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: folder) }
        var t: Int64 = 1_790_000_000_000_000_000
        final class Real: SensorSource { let name = "real", owesData = false; func start(_ s: SensorSink) {}; func stop() {}; func persisted() {} }
        let r = try Recorder(folder: folder, now: { t }), p = try ReplaySource(fixture("fixtures/linked_turns.skr"), now: { t }), real = Real()
        try r.startDay(); r.add(p)
        for _ in 0..<50 { t += 100_000_000; p.step(); r.tick() }
        r.add(real)
        XCTAssertTrue(p.finished)
        let h = StreamHead(id: 0, side: .left, device: "d", rateHz: 100, accRangeG: 16, accScale: 0.005, gyroRangeDps: 2000, gyroScale: 0.001, resolutionNs: 1000), id = r.attach(h, from: real)
        for i in 0..<20 as Range<UInt64> { t += 100_000_000; XCTAssertTrue(r.imu(ImuBlock(stream: id, epoch: 1, index0: i * 10, devNs: Int64(i) * 100_000_000, periodNs: 1e7, hostNs: t, counts: [Int16](repeating: 1, count: 60)))); r.tick() }
        r.add(try ReplaySource(fixture("fixtures/linked_turns.skr"), now: { t }))  // refused beside a real sensor
        r.stopDay()
        let heads = try r.finished().map { try SkrFile(Data(contentsOf: $0.part.url)).head! }
        XCTAssertEqual(heads.map(\.source), ["example", "device"]); XCTAssertEqual(heads.map(\.streams.count), [2, 1]); XCTAssertEqual(heads[1].streams[0].device, "d")
        // The app is opened again on the same day: the example's sensors stay out of the real files.
        let again = try Recorder(folder: folder, now: { t }); again.add(Real()); try again.startDay()
        XCTAssertEqual(again.files.last!.head.streams.map(\.device), ["d"])
    }
}
