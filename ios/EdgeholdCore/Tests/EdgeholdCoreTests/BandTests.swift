import XCTest
@testable import EdgeholdCore

/// Plays a Band 10 as the protocol notes describe it. A real one may behave differently.
final class FakeBand {
    let key: Data, unit: Double
    var send: (Data, Int64) -> Void = { _, _ in }, t: Int64 = 0, bootNs: Int64 = 7_000_000_000_000
    var pieces = BandWire.Assembler(), seq: UInt8 = 250, login: BandLogin.Session?, phoneNonce = Data(), session: BandLogin.Session?
    var open = false, asked: Int64 = 0, wantsYes = 0, heard: [String] = [], acks = 0, made = 0, rate = 100.0, gyroLate = 0.0, oneStamp = false, silent = false, sendsTwice = false, n = 0
    init(key: Data, unit: Double) { self.key = key; self.unit = unit }

    func connect() { pieces = .init(); session = nil; login = nil }
    func write(_ d: Data) {
        for p in pieces.add(d) {
            switch p.kind {
            case .session: heard.append("session"); out(BandWire.frame(.session, 0, Data([2])))
            case .ack: acks += 1
            case .nack: break
            case .data:
                out(BandWire.frame(.ack, p.seq))
                var b = Data(p.payload.dropFirst(2))
                if p.payload[p.payload.startIndex + 1] == 2 { b = BandCrypto.ctr(session!.toBand, b) } else { XCTAssertNil(session, "plain command after the login") }
                handle(Proto(b)!)
            }
        }
    }
    func handle(_ c: Proto) {
        switch (c.number(1)!, c.number(2)!) {
        case (1, 26) where wantsYes > 0: wantsYes -= 1; command(Proto().with(1, 1).with(2, 16).data)
        case (1, 26):
            phoneNonce = c.message(3)!.message(30)!.bytes(1)!
            let n = Data(repeating: 9, count: 16), k = BandCrypto.hkdf(key, salt: phoneNonce + n, info: Data("miwear-auth".utf8), count: 64)
            login = .init(fromBand: Data(k.prefix(16)), toBand: Data(k.sub(16, 16)))
            command(Proto().with(1, 1).with(2, 26).with(3, Proto().with(31, Proto().with(1, n).with(2, BandCrypto.hmac(login!.fromBand, n + phoneNonce)))).data)
        case (1, 27):
            XCTAssertEqual(c.message(3)!.message(32)!.bytes(1)!, BandCrypto.hmac(login!.toBand, phoneNonce + Data(repeating: 9, count: 16)))
            session = login; command(Proto().with(1, 1).with(2, 27).data)
        case (2, 1): command(Proto().with(1, 2).with(2, 1).with(4, Proto().with(2, Proto().with(1, Proto().with(1, 87)))).data)
        case (8, 26):
            let s = c.message(10)!.message(20)!
            XCTAssertEqual(s.number(3), 810)
            heard.append("workout \(s.number(4)!)")
            if s.number(4) == 0 { if !open { command(Proto().with(1, 8).with(2, 30).with(10, Proto().with(25, Proto().with(1, 810).with(2, 3))).data) }; open = true; asked = t }
            if s.number(4) == 3 { open = false }
        case (8, 30): heard.append("agree")
        default: XCTFail("unknown command")
        }
    }
    func command(_ d: Data) {
        let b = session.map { Data([1, 2]) + BandCrypto.ctr($0.fromBand, d) } ?? Data([1, 1]) + d
        out(BandWire.frame(.data, seq, b)); seq &+= 1
    }
    /// The radio delivers pieces of 244 bytes, a little late.
    func out(_ d: Data) { var i = 0; while i < d.count { send(Data(d.sub(i, min(244, d.count - i))), t + 15_000_000); i += 244 } }

    /// 0.1 s of life.
    func step() {
        t += 100_000_000
        if t - asked > 30_000_000_000 { open = false }
        guard open, session != nil, !silent else { return }
        var b = Proto()
        let m = 10, stamp = { (i: Int, late: Double) in UInt64((Double(self.bootNs) + Double(self.made + (self.oneStamp ? m - 1 : i)) * 1e9 / self.rate + late) / self.unit) }
        for i in 0..<m { b = b.with(5, Proto().with(1, stamp(i, 0)).withFloat(2, Float(made + i)).withFloat(3, -9.81).withFloat(4, 1)) }
        for i in 0..<m { b = b.with(6, Proto().with(1, stamp(i, gyroLate)).withFloat(2, Float(made + i) / 100).withFloat(3, 0.5).withFloat(4, -1)) }
        made += m
        let c = Proto().with(1, 8).with(2, 53).with(10, Proto().with(15, b)).data
        command(c); if sendsTwice { command(c) }
    }
}

final class BandTests: XCTestCase {
    let key = Data(0..<16)
    final class Sink: SensorSink {
        var head: StreamHead?, blocks: [ImuBlock] = [], said: [String] = []
        func attach(_ h: StreamHead, from: SensorSource) -> UInt8 { head = h; return 4 }
        func imu(_ b: ImuBlock) -> Bool { blocks.append(b); return true }
        func beat(_ b: Beat) {}; func fix(_ f: Fix) {}; func pressure(_ p: Pressure) {}; func event(_ e: Event) {}
        func status(_ t: String, from: SensorSource) { if said.last != t { said.append(t) } }
    }
    func pair(_ b: FakeBand, keys: [Data]? = nil) -> (BandLink, Sink) {
        let s = Sink(), l = BandLink(name: "Left band", side: .left, keys: keys ?? [key], now: { b.t })
        l.write = { b.write($0) }
        // Not from inside write(): the radio answers later.
        var queue: [(Data, Int64)] = []
        b.send = { queue.append(($0, $1)) }
        pump = { while !queue.isEmpty { let (d, t) = queue.removeFirst(); l.received(d, hostNs: t) } }
        l.start(s)
        return (l, s)
    }
    var pump: () -> Void = {}
    func run(_ b: FakeBand, _ l: BandLink, _ seconds: Double) { for _ in 0..<Int(seconds * 10) { b.step(); pump(); l.step(); pump() } }

    func testAgainstIndependentLibraries() throws {
        let v = try JSONDecoder().decode([String: String].self, from: fixture("ios/vectors/band.json"))
        func h(_ n: String) -> Data { let s = Array(v[n]!); return Data(stride(from: 0, to: s.count, by: 2).map { UInt8(String(s[$0...$0 + 1]), radix: 16)! }) }
        let long = Data((0..<1000).map { UInt8($0 * 7 & 255) })
        XCTAssertEqual(BandCrypto.sha256(Data()), h("sha_empty")); XCTAssertEqual(BandCrypto.sha256(long), h("sha_long")); XCTAssertEqual(BandCrypto.hmac(long, Data("x".utf8)), h("hmac_long_key"))
        XCTAssertEqual(BandCrypto.ctr(key, long), h("ctr")); XCTAssertEqual(BandCrypto.ctr(Data(repeating: 255, count: 16), long), h("ctr_ff")); XCTAssertEqual(BandCrypto.ccm(key, nonce: Data(count: 12), long), h("ccm"))
        let l = BandLogin(key: h("key"), phoneNonce: h("phone_nonce"))
        XCTAssertEqual(l.hello, h("hello"))
        let a = try XCTUnwrap(l.answer(bandNonce: h("band_nonce"), bandProof: h("band_proof"), phoneName: "Edgehold"))
        XCTAssertEqual(a.session, .init(fromBand: h("rx"), toBand: h("tx"))); XCTAssertEqual(a.command, h("confirm"))
        XCTAssertNil(BandLogin(key: Data(count: 16), phoneNonce: h("phone_nonce")).answer(bandNonce: h("band_nonce"), bandProof: h("band_proof"), phoneName: "Edgehold"))
        for (n, w) in [("started", BandCommand.Workout.started), ("paused", .paused), ("finished", .finished)] { XCTAssertEqual(BandCommand.workout(w, unix: 1_790_000_000, utcQuarters: -14), h(n)) }
        XCTAssertEqual(BandCommand.agree, h("agree")); XCTAssertEqual(BandCommand.battery, h("battery"))
        XCTAssertEqual(BandWire.frame(.session, 0, BandWire.openSession), h("open_frame"))
        var s = BandWire.Assembler(), got: [BandWire.Packet] = []
        for b in Data([0xA5, 1]) + h("batch_frame") { got += s.add(Data([b])) }  // byte by byte, after rubbish
        XCTAssertEqual(got.count, 1); XCTAssertEqual(got[0].seq, 200)
        let b = try XCTUnwrap(BandBatch(XCTUnwrap(Proto(BandCrypto.ctr(h("rx"), Data(got[0].payload.dropFirst(2)))))))
        XCTAssertEqual(b.acc.count, 10); XCTAssertEqual(b.gyro.count, 10)
        XCTAssertEqual(b.acc[3], BandSample(stamp: 123_456_819_000, x: 1.5, y: -9.75, z: 1.25)); XCTAssertEqual(b.gyro[4], BandSample(stamp: 123_456_829_000, x: -0.25, y: 0.5, z: 2))
    }

    func testStreamInEveryUnit() throws {
        for unit in [1.0, 1e3, 1e6] {
            let b = FakeBand(key: key, unit: unit), (l, s) = pair(b)
            b.gyroLate = unit == 1e6 ? 0 : 1_300_000
            b.connect(); l.connected(); run(b, l, 60); l.flush(last: true)
            XCTAssertEqual(l.stage, .streaming); XCTAssertEqual(l.stats.unitNs, unit)
            XCTAssertEqual(b.heard.prefix(4), ["session", "workout 3", "workout 0", "agree"])
            XCTAssertEqual(b.heard.filter { $0 == "workout 0" }.count, 3, "kept open every 24 s"); XCTAssertEqual(b.heard.filter { $0 == "agree" }.count, 1)
            let n = s.blocks.reduce(0) { $0 + $1.samples }
            XCTAssertEqual(n, b.made, "nothing lost, the first two seconds included"); XCTAssertEqual(l.stats.gaps, 0); XCTAssertEqual(l.stats.battery, 87)
            XCTAssertEqual(s.blocks.map { Int($0.index0) }, Array(stride(from: 0, to: n, by: 10)))
            let k = s.blocks[20], h = s.head!
            XCTAssertEqual(k.stream, 4); XCTAssertEqual(Double(k.devNs), Double(b.bootNs) + 200e7, accuracy: 1e6); XCTAssertEqual(k.periodNs, 1e7, accuracy: 1e3)
            XCTAssertEqual(Double(k.counts[1]) * h.accScale, -9.81, accuracy: h.accScale); XCTAssertEqual(Double(k.counts[3]) * h.gyroScale!, 2.0, accuracy: h.gyroScale!)
            XCTAssertTrue(l.stats.report.contains("100.0 samples/s, gyro 100.0") || l.stats.report.contains("100.2 samples/s"), l.stats.report)
        }
    }

    /// One whole session byte for byte, for other implementations of the client: what came in and when, what went out, which chunks were written.
    /// EDGEHOLD_SESSION_OUT writes the file anew; otherwise it must still fit.
    func testSessionVector() throws {
        let b = FakeBand(key: key, unit: 1e3), s = Sink(), nonce = Data(16..<32), utc = TimeZone.current.secondsFromGMT() / 900
        var i: [[String]] = [], o: [[String]] = [], queue: [(Data, Int64)] = [], g = Rng(s: 7)
        b.t = 1_790_000_000_000_000_000; b.gyroLate = 1_300_000
        func hex(_ d: Data) -> String { d.map { String(format: "%02x", $0) }.joined() }
        let l = BandLink(name: "Left band", side: .left, keys: [key], now: { b.t }, nonce: { nonce })
        l.write = { o.append([String(b.t), hex($0)]); b.write($0) }
        b.send = { queue.append(($0, $1 + Int64.random(in: 0..<9_000_000, using: &g))) }
        l.start(s); b.connect(); l.connected()
        for _ in 0..<45 { while !queue.isEmpty { let (d, t) = queue.removeFirst(); i.append([String(t), hex(d)]); l.received(d, hostNs: t) }; l.step(); b.step() }
        l.flush(last: true)
        XCTAssertGreaterThan(s.blocks.count, 30)
        let skr = try s.blocks.map { hex(try Chunk.imu($0).encoded()) }
        let v: [String: [[String]]] = ["info": [["key", hex(key)], ["phone_nonce", hex(nonce)], ["phone_name", "Edgehold"], ["utc_quarters", String(utc)], ["stream", "4"], ["acc_scale", Json.python(s.head!.accScale)], ["gyro_scale", Json.python(s.head!.gyroScale!)]],
                                       "to_phone": i, "to_band": o, "imu_chunks": skr.map { [$0] }]
        let url = URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("../../../vectors/band_session.json").standardizedFileURL
        if ProcessInfo.processInfo.environment["EDGEHOLD_SESSION_OUT"] != nil {
            let e = JSONEncoder(); e.outputFormatting = [.sortedKeys, .prettyPrinted]; try e.encode(v).write(to: url)
        }
        let was = try JSONDecoder().decode([String: [[String]]].self, from: Data(contentsOf: url))
        XCTAssertEqual(was["to_phone"], i); XCTAssertEqual(was["imu_chunks"], v["imu_chunks"])
        if was["info"]![3] == v["info"]![3] { XCTAssertEqual(was["to_band"], o) }  // the start command holds the local time zone
    }

    func testLostConnectionAndBandRestart() {
        let b = FakeBand(key: key, unit: 1e3), (l, s) = pair(b)
        b.connect(); l.connected(); run(b, l, 10)
        l.disconnected(); b.open = false; for _ in 0..<50 { b.t += 100_000_000; b.made += 10; l.step() }
        b.connect(); l.connected(); run(b, l, 10); l.flush(last: true)
        XCTAssertEqual(l.stats.gaps, 0); XCTAssertEqual(l.stats.pauses, 1); XCTAssertEqual(l.stats.drops, 1); XCTAssertEqual(Set(s.blocks.map(\.epoch)).count, 1)
        for (x, y) in zip(s.blocks, s.blocks.dropFirst()) { XCTAssertEqual(Double(y.devNs - x.devNs) / 1e7, Double(y.index0 - x.index0), accuracy: 0.01) }  // the index jumps by what is missing
        b.bootNs = 0; b.made = 0; run(b, l, 5); l.flush(last: true)
        XCTAssertEqual(Set(s.blocks.map(\.epoch)).count, 2)
    }

    func testRepeatsOneStampAndSilence() {
        var b = FakeBand(key: key, unit: 1e3); var (l, s) = pair(b)
        b.sendsTwice = true; b.connect(); l.connected(); run(b, l, 10); l.flush(last: true)
        XCTAssertEqual(s.blocks.reduce(0) { $0 + $1.samples }, b.made)
        b = FakeBand(key: key, unit: 1e3); (l, s) = pair(b); b.oneStamp = true
        b.connect(); l.connected(); run(b, l, 10); l.flush(last: true)
        XCTAssertEqual(s.blocks.reduce(0) { $0 + $1.samples }, b.made); XCTAssertEqual(s.blocks.last!.periodNs, 1e7, accuracy: 1e3); XCTAssertGreaterThan(l.stats.oneStamp, 50)
        var again = 0; l.reconnect = { again += 1 }
        b.silent = true; run(b, l, 40)
        XCTAssertEqual(l.stats.restarts, 4); XCTAssertEqual(again, 1)
    }

    /// Rehearsal of the whole chain, run by ios/rehearse.py: EDGEHOLD_RADIO_IN holds the radio pieces of two pretend bands on drawn skis, with jitter and losses
    /// (bandtool/vectors/skis.py). They go through login, encryption and the recorder into EDGEHOLD_SKI_OUT. bandtool's file from the same pieces, EDGEHOLD_SKI_PYTHON, must hold the same blocks.
    func testTwoBandsOnSkis() throws {
        let e = ProcessInfo.processInfo.environment
        guard let from = e["EDGEHOLD_RADIO_IN"], let to = e["EDGEHOLD_SKI_OUT"], let python = e["EDGEHOLD_SKI_PYTHON"] else { throw XCTSkip("only for ios/rehearse.py") }
        let talks = try JSONDecoder().decode([String: [String: [[String]]]].self, from: Data(contentsOf: URL(fileURLWithPath: from)))
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("edgehold-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: folder) }
        var t = talks.values.compactMap { Int64($0["to_band"]![0][0]) }.min()!, pieces: [(Int64, BandLink, Data)] = []
        let r = try Recorder(folder: folder, now: { t }); try r.startDay()
        var links: [BandLink] = []
        for (side, v) in talks.sorted(by: { $0.key < $1.key }) {
            let info = Dictionary(uniqueKeysWithValues: v["info"]!.map { ($0[0], $0[1]) })
            let l = BandLink(name: side, side: side == "left" ? .left : .right, keys: [hex(info["key"]!)], now: { t }, nonce: { hex(info["phone_nonce"]!) })
            r.add(l); l.connected(); links.append(l)
            for m in v["to_phone"]! { pieces.append((Int64(m[0])!, l, hex(m[1]))) }
        }
        var ticks = 0
        for (at, l, d) in pieces.enumerated().sorted(by: { ($0.element.0, $0.offset) < ($1.element.0, $1.offset) }).map(\.element) {
            while at - t > 100_000_000 { t += 100_000_000; links.forEach { $0.step() }; ticks += 1; if ticks % 20 == 0 { r.tick() } }
            t = max(t, at); l.received(d, hostNs: at)
        }
        r.stopDay()
        let file = try Data(contentsOf: r.finished().max { $0.part.size < $1.part.size }!.part.url)
        try file.write(to: URL(fileURLWithPath: to))
        func blocks(_ d: Data) throws -> [String: [ImuBlock]] {
            let f = try SkrFile(d), side = Dictionary(uniqueKeysWithValues: f.head!.streams.map { ($0.id, $0.side.rawValue) })
            var out: [String: [ImuBlock]] = [:]
            for case .imu(var b) in f.chunks { let s = side[b.stream]!; b.stream = 0; b.tempC = 0; out[s, default: []].append(b) }
            return out
        }
        XCTAssertEqual(try blocks(file), try blocks(Data(contentsOf: URL(fileURLWithPath: python))), "the app and bandtool wrote different samples")
        for l in links { print(l.stats.report) }
    }
    func testKeys() {
        let wrong = Data(repeating: 1, count: 16), b = FakeBand(key: key, unit: 1)
        var (l, s) = pair(b, keys: [wrong, key]), again = 0
        l.reconnect = { again += 1; l.disconnected(); b.connect(); l.connected() }
        b.connect(); l.connected(); run(b, l, 5)
        XCTAssertEqual(again, 1); XCTAssertEqual(l.stage, .streaming)
        (l, s) = pair(b, keys: [wrong]); b.connect(); l.connected(); run(b, l, 5)
        XCTAssertTrue(s.said.last!.contains("does not fit"))
        (l, s) = pair(b, keys: [Data([1, 2])]); l.connected(); XCTAssertTrue(s.said.last!.contains("No key"))
    }

    func testBandAsksItsOwner() {
        let b = FakeBand(key: key, unit: 1), (l, s) = pair(b)
        b.wantsYes = 3; b.connect(); l.connected(); run(b, l, 12)
        XCTAssertTrue(s.said.last!.contains("accept")); XCTAssertEqual(l.stage, .login)
        run(b, l, 10); XCTAssertEqual(l.stage, .streaming)
    }

    /// A conversation recorded with band-desk's made-up band, written by somebody else in Python: the same samples must come out.
    func testSessionOfAnotherImplementation() throws {
        guard let d = try? fixture("bandtool/vectors/band-desk-session.json") else { throw XCTSkip("bandtool is not merged here") }
        let v = try JSONDecoder().decode([String: [[String]]].self, from: d), info = Dictionary(uniqueKeysWithValues: v["info"]!.map { ($0[0], $0[1]) })
        func h(_ x: String) -> Data { let s = Array(x); return Data(stride(from: 0, to: s.count, by: 2).map { UInt8(String(s[$0...$0 + 1]), radix: 16)! }) }
        var t = Int64(v["to_band"]![0][0])!, rows: [[String]] = []
        let s = Sink(), l = BandLink(name: "x", side: .left, keys: [h(info["key"]!)], now: { t }, nonce: { h(info["phone_nonce"]!) })
        l.raw = { rows.append($0.trimmingCharacters(in: .newlines).components(separatedBy: ",")) }
        l.start(s); l.connected()
        for m in v["to_phone"]! { while Int64(m[0])! - t > 100_000_000 { t += 100_000_000; l.step() }; t = Int64(m[0])!; l.received(h(m[1]), hostNs: t); l.step() }
        l.flush(last: true)
        for (k, n) in [("a", "acc"), ("g", "gyro")] {
            let got = rows.filter { $0[1] == k }, want = v[n]!
            XCTAssertEqual(got.map { $0[2] }, want.map { $0[0] })
            for (x, y) in zip(got, want) { let f = h(y[1]); XCTAssertEqual([Float(x[3])!, Float(x[4])!, Float(x[5])!], [f.f32(0), f.f32(4), f.f32(8)]) }
        }
        XCTAssertGreaterThan(s.blocks.reduce(0) { $0 + $1.samples }, 600)
    }

    func testBandThatNeverAnswers() {
        let b = FakeBand(key: key, unit: 1), (l, s) = pair(b); var again = 0
        l.write = { _ in }; l.reconnect = { again += 1 }
        l.connected(); for _ in 0..<100 { b.t += 100_000_000; l.step() }
        XCTAssertEqual(again, 1); XCTAssertTrue(s.said.last!.contains("Close Mi Fitness"))
    }

    func testRubbishDoesNotCrash() {
        var g = Rng(s: 1)
        let b = FakeBand(key: key, unit: 1), (l, _) = pair(b)
        b.connect(); l.connected(); run(b, l, 5)
        for _ in 0..<3000 {
            var d = Data((0..<Int.random(in: 0..<60, using: &g)).map { _ in UInt8.random(in: 0...255, using: &g) })
            if Bool.random(using: &g) { d = BandWire.frame(.data, 1, Data([1, UInt8.random(in: 1...2, using: &g)]) + d) }
            l.received(d, hostNs: b.t); _ = Proto(d)
        }
        XCTAssertGreaterThan(l.stats.unreadable, 0)
    }

    /// Through the recorder into a file, stop included.
    func testIntoAFile() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("edgehold-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: folder) }
        let b = FakeBand(key: key, unit: 1e3), (l, _) = pair(b)
        b.t = 1_790_000_000_000_000_000
        let r = try Recorder(folder: folder, now: { b.t })
        try r.startDay(); r.add(l)
        var csv = 0; l.raw = { _ in csv += 1 }
        b.connect(); l.connected()
        for i in 0..<300 { run(b, l, 0.1); if i % 20 == 0 { r.tick() } }
        r.remove(l); l.finish(); pump(); r.stopDay()
        XCTAssertEqual(Array(b.heard.suffix(2)), ["workout 1", "workout 3"]); XCTAssertFalse(b.open)
        let f = try SkrFile(Data(contentsOf: r.finished().last!.part.url))
        XCTAssertEqual(f.badBytes, 0); XCTAssertEqual(f.chunks.reduce(0) { if case .imu(let x) = $1 { return $0 + x.samples } else { return $0 } }, b.made); XCTAssertEqual(csv, 2 * b.made)
        if let to = ProcessInfo.processInfo.environment["EDGEHOLD_BAND_OUT"] { try Data(contentsOf: r.finished().last!.part.url).write(to: URL(fileURLWithPath: to)) }
    }
}
