import XCTest
@testable import EdgeholdCore

func fixture(_ name: String) throws -> Data {
    let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    return try Data(contentsOf: root.appendingPathComponent(name))
}

final class FormatTests: XCTestCase {
    func rewrite(_ d: Data) throws -> Data { try SkrFile(d).chunks.reduce(into: Chunk.magic) { $0.append(try $1.encoded()) } }

    func testFixtureComesOutWithTheSameBytes() throws {
        let d = try fixture("fixtures/linked_turns.skr")
        XCTAssertEqual(try SkrFile(d).badBytes, 0)
        XCTAssertEqual(try rewrite(d), d)
    }

    /// Written by Python with every kind of chunk: ios/make_vectors.py
    func testEveryChunkKindComesOutWithTheSameBytes() throws {
        let d = try fixture("ios/vectors/all_chunks.skr"), f = try SkrFile(d)
        XCTAssertEqual(f.badBytes, 0)
        XCTAssertEqual(f.chunks.count, 12)
        XCTAssertEqual(try rewrite(d), d)
    }

    /// The same file as Python's, built from plain Swift values and not from what the reader returned.
    func testBuiltFromScratch() throws {
        let g = 9.80665, h = StreamHead(id: 0, side: .left, device: "watch \"é\"", rateHz: 50, accRangeG: 8, accScale: 8 * g / 32768, gyroRangeDps: nil, gyroScale: nil, resolutionNs: 1_000_000, errorPpm: 40.5)
        var o = Chunk.magic
        for c: Chunk in [.head(FileHead(session: "s", createdUtc: "2026-12-25T00:00:00Z", source: "device", app: "edgehold-ios", notes: "a\nb", streams: [h])),
                         .imu(ImuBlock(stream: 0, epoch: 4_000_000_000, index0: 26, devNs: 123_456_789, periodNs: 2e7, lost: 13, tempC: -5.5, hostNs: 1_766_620_800_000_000_123, axes: 3, counts: [1, -2, 3, 32767, -32768, 0])),
                         .imu(ImuBlock(stream: 0, epoch: 4_000_000_000, index0: 28, devNs: 163_456_789, periodNs: 2e7, hostNs: nil, axes: 3, counts: [7, 8, 9], offsetsUs: [-250], trueTimes: true)),
                         .beat(Beat(stream: 0, epoch: 7, devNs: -5, hostNs: 1_766_620_800_000_000_000)), .fix(Fix(hostNs: 5, lat: 46.5, lon: 7.75, speed: 12.5)), .pressure(Pressure(hostNs: 6, pa: 78000.5)),
                         .event(Event(hostNs: 9, kind: .note, data: ["text": .string("ü"), "n": .int(3), "x": .double(0.00001)]))] { o.append(try c.encoded()) }
        XCTAssertEqual(o, try fixture("ios/vectors/scratch.skr"))
    }

    func testNumbersLookLikePython() {
        for (v, s) in [(104.0, "104.0"), (0.1, "0.1"), (1e-5, "1e-05"), (0.0001, "0.0001"), (1.5e-7, "1.5e-07"), (1e15, "1000000000000000.0"), (1e16, "1e+16"), (1.25e22, "1.25e+22"), (-2.5, "-2.5"), (0, "0.0"), (0.0047884033203125, "0.0047884033203125"),
                       (123456789.125, "123456789.125"), (1.7976931348623157e308, "1.7976931348623157e+308"), (9007199254740992, "9007199254740992.0")] { XCTAssertEqual(Json.python(v), s) }
    }

    func testDamage() throws {
        let d = try fixture("fixtures/linked_turns.skr"), all = try SkrFile(d).chunks.count
        XCTAssertThrowsError(try SkrFile(Data()))
        XCTAssertThrowsError(try SkrFile(Data("GIF89a".utf8)))
        XCTAssertNil(try SkrFile(Chunk.magic).head)
        for cut in stride(from: 9, to: d.count, by: 997) { XCTAssertLessThanOrEqual(try SkrFile(d.prefix(cut)).goodLength, cut) }
        var h = d
        for i in 30000..<30400 { h[i] = 0 }
        let f = try SkrFile(h)
        XCTAssertGreaterThan(f.badBytes, 0)
        XCTAssertGreaterThan(f.chunks.count, all - 8)
        // A chunk with a good checksum and a nonsense length is skipped, not a crash.
        var odd = Data("CLKB".utf8); odd.put(UInt32(3)); odd.append(contentsOf: [1, 2, 3]); odd.put(crc32(odd))
        XCTAssertEqual(try SkrFile(Chunk.magic + odd).chunks.count, 0)
    }

    func testBadBlocksAreRefused() {
        let b = ImuBlock(stream: 0, epoch: 0, index0: 0, devNs: 0, periodNs: 1, hostNs: nil, counts: [1, 2, 3, 4])
        XCTAssertThrowsError(try Chunk.imu(b).encoded())
    }
}
