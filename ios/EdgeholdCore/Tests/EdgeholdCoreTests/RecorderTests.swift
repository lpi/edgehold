import XCTest
@testable import EdgeholdCore

final class RecorderTests: XCTestCase {
    var folder: URL!, t: Int64 = 1_790_000_000_000_000_000
    override func setUp() { folder = FileManager.default.temporaryDirectory.appendingPathComponent("edgehold-\(UUID().uuidString)") }
    override func tearDown() { try? FileManager.default.removeItem(at: folder) }
    final class Dummy: SensorSource { let name = "d"; var owesData = false, saved = 0; func start(_ s: SensorSink) {}; func stop() {}; func persisted() { saved += 1 } }
    let head = StreamHead(id: 0, side: .left, device: "d", rateHz: 100, accRangeG: 16, accScale: 0.005, gyroRangeDps: 2000, gyroScale: 0.001, resolutionNs: 1000)
    func block(_ s: UInt8, _ i: UInt64, live: Bool = true, epoch: UInt32 = 1) -> ImuBlock {
        ImuBlock(stream: s, epoch: epoch, index0: i * 10, devNs: Int64(i) * 100_000_000, periodNs: 1e7, hostNs: live ? t : nil, counts: [Int16](repeating: Int16(i), count: 60))
    }
    func indexes(_ r: Recorder, _ part: Int) throws -> [UInt64] { try SkrFile(Data(contentsOf: r.files[part].part.url)).chunks.compactMap { if case .imu(let b) = $0 { return b.index0 / 10 } else { return nil } } }

    func testReviewSplitsAndLateDataGoesHome() throws {
        var r = try Recorder(folder: folder, now: { self.t }); let d = Dummy()
        r.add(d); try r.startDay()
        let s = r.attach(head, from: d)
        r.event(Event(hostNs: t, kind: .mountChanged))
        for i in 0..<100 as Range<UInt64> { t += 100_000_000; if !(40..<50).contains(i) { r.imu(block(s, i)) } }
        r.tick(); d.owesData = true; r.review()
        XCTAssertEqual(r.finished().count, 1); XCTAssertTrue(r.finished()[0].incomplete)
        for i in 100..<150 as Range<UInt64> { t += 100_000_000; r.imu(block(s, i)) }
        var told = 0; r.onFinished = { told += 1 }
        for i in 40..<45 as Range<UInt64> { r.imu(block(s, i, live: false)) }
        r.tick(); XCTAssertEqual(told, 1, "the page must hear that a finished part grew")
        XCTAssertEqual(try indexes(r, 0).sorted(), Array(0..<40) + Array(40..<45) + Array(50..<100)); XCTAssertEqual(try indexes(r, 1), Array(100..<150))

        // The app is killed and starts again on the same day: late data still finds its part, and the mounting is remembered.
        r = try Recorder(folder: folder, now: { self.t }); r.add(d); try r.startDay()
        XCTAssertEqual(r.attach(head, from: d), s); XCTAssertEqual(r.files.count, 3)
        for i in 45..<50 as Range<UInt64> { r.imu(block(s, i, live: false)) }
        r.imu(block(s, 120, live: false)); r.imu(block(s, 0, epoch: 2))
        XCTAssertEqual(try indexes(r, 0).count, 100); XCTAssertEqual(try indexes(r, 1).count, 51); XCTAssertEqual(try indexes(r, 2), [0])
        for f in r.files { XCTAssertEqual(try SkrFile(Data(contentsOf: f.part.url)).chunks.filter { if case .event(let e) = $0 { return e.kind == .mountChanged } else { return false } }.count, 1) }
        d.owesData = false; XCTAssertFalse(r.finished().contains { $0.incomplete })
        r.delete([r.files[0].part.name, r.files[2].part.name])
        XCTAssertEqual(r.files.count, 2, "the part being written cannot be deleted")
    }

    func testNewSensorNeedsANewFileAndOldOnesKeepTheirNumber() throws {
        let r = try Recorder(folder: folder, now: { self.t }), d = Dummy()
        try r.startDay(); r.add(d)
        let a = r.attach(head, from: d); var other = head; other.side = .right
        let b = r.attach(other, from: d)
        XCTAssertNotEqual(a, b); XCTAssertEqual(r.attach(head, from: d), a)
        XCTAssertEqual(r.files.last!.head.streams.count, 2)
        other.accRangeG = 8; XCTAssertEqual(r.attach(other, from: d), 2)
        XCTAssertFalse(r.imu(block(9, 1)), "a stream nobody announced")
    }

    func testSecondBootJoinsTheYoungFile() throws {
        let r = try Recorder(folder: folder, now: { self.t }), d = Dummy()
        r.add(d); try r.startDay(); let a = r.attach(head, from: d); r.event(Event(hostNs: t, kind: .mountChanged))
        for i in 0..<30 as Range<UInt64> { t += 100_000_000; r.imu(block(a, i)) }
        var h = head; h.side = .right; let b = r.attach(h, from: d)
        for i in 30..<40 as Range<UInt64> { t += 100_000_000; r.imu(block(a, i)); r.imu(block(b, i, epoch: 9)) }
        XCTAssertEqual(r.files.count, 1); XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: folder.path).count, 1)
        let c = try SkrFile(Data(contentsOf: r.files[0].part.url)).chunks
        XCTAssertEqual(try indexes(r, 0).count, 50); XCTAssertEqual(c.filter { if case .event(let e) = $0 { return e.kind == .mountChanged } else { return false } }.count, 1)
        t += 300_000_000_000; h.accRangeG = 8; _ = r.attach(h, from: d)  // later: an ordinary new part
        XCTAssertEqual(r.files.count, 2); XCTAssertEqual(try indexes(r, 0).count, 50)
    }

    func testLongRecordingsAreCutWhileStandingStill() throws {
        let r = try Recorder(folder: folder, now: { self.t }), d = Dummy()
        r.add(d); try r.startDay(); let s = r.attach(head, from: d); r.imu(block(s, 0)); let n = r.files.count
        func ski(_ seconds: Int, _ v: Float) { for _ in 0..<seconds { t += 1_000_000_000; r.fix(Fix(hostNs: t, lat: 0, lon: 0, speed: v)); r.tick() } }
        ski(300, 0.2); XCTAssertEqual(r.files.count, n); ski(400, 10); XCTAssertEqual(r.files.count, n)
        ski(35, 0.2); XCTAssertEqual(r.files.count, n + 1); ski(1790, 10); XCTAssertEqual(r.files.count, n + 1); ski(20, 10); XCTAssertEqual(r.files.count, n + 2)
    }

    func testNoAcknowledgementWithoutASync() throws {
        let r = try Recorder(folder: folder, now: { self.t }), d = Dummy()
        r.add(d); try r.startDay(); let s = r.attach(head, from: d)
        r.imu(block(s, 0)); XCTAssertEqual(d.saved, 0); r.tick(); XCTAssertEqual(d.saved, 1)
        r.imu(block(s, 1)); try r.files.last!.handle!.close()  // the disk goes away
        r.tick(); XCTAssertEqual(d.saved, 1); XCTAssertNotNil(r.failure); XCTAssertFalse(r.imu(block(s, 2)))
        r.files.last!.handle = nil; XCTAssertTrue(r.imu(block(s, 2))); r.tick(); XCTAssertEqual(d.saved, 2); XCTAssertNil(r.failure)
        XCTAssertEqual(try indexes(r, r.files.count - 1), [0, 1, 2])
    }

    func testReplay() throws {
        let d = try fixture("fixtures/linked_turns.skr"), r = try Recorder(folder: folder, now: { self.t }), p = try ReplaySource(d, now: { self.t })
        try r.startDay(); r.add(p)
        while !p.finished { t += 50_000_000; p.step(); r.tick() }
        r.stopDay()
        let was = try SkrFile(d).chunks.filter { if case .imu = $0 { return true } else { return false } }.count
        XCTAssertEqual(try indexes(r, r.files.count - 1).count, was)
    }
}
