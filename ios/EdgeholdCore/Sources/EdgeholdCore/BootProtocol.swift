import Foundation

/// Bytes of the boot recorder protocol, version 1: firmware/PROTOCOL.md. No radio and no Apple code here, so all of it is tested on a computer.
public enum BootProtocol {
    public static let service = "36931C8D-B708-41A2-AE12-4BC92A294CD3"
    public static let info = "36931C8E-B708-41A2-AE12-4BC92A294CD3"
    public static let live = "36931C8F-B708-41A2-AE12-4BC92A294CD3"
    public static let stored = "36931C90-B708-41A2-AE12-4BC92A294CD3"
    public static let beat = "36931C91-B708-41A2-AE12-4BC92A294CD3"
    public static let control = "36931C92-B708-41A2-AE12-4BC92A294CD3"
    public static let frameBytes = 180, samplesPerFrame = 13

    /// Datasheet scales, not range / 32768 (PROTOCOL.md says why).
    static let rates: [UInt8: Double] = [3: 52, 4: 104, 5: 208, 6: 416]
    static let acc: [(g: Double, mg: Double)] = [(2, 0.061), (16, 0.488), (4, 0.122), (8, 0.244)]
    static let gyro: [(dps: Double, mdps: Double)] = [(245, 8.75), (500, 17.5), (1000, 35), (2000, 70)]

    public static func head(id: UInt8, side: StreamHead.Side, device: String, cfg: UInt8) throws -> StreamHead {
        guard let rate = rates[cfg & 15] else { throw SkrError("the boot reports a sample rate this app does not know") }
        let a = acc[Int(cfg >> 4 & 3)], g = gyro[Int(cfg >> 6)]
        return StreamHead(id: id, side: side, place: .cuff, device: device, rateHz: rate, accRangeG: a.g, accScale: a.mg * 9.80665e-3, gyroRangeDps: g.dps, gyroScale: g.mdps * 1e-3 * (.pi / 180), resolutionNs: 1e9 / 32768)
    }

    public static func list() -> Data { Data([1]) }
    public static func send(boot: UInt32, first: UInt32, count: UInt32) -> Data { var d = Data([2]); d.put(boot); d.put24(first); d.put24(count); return d }
    public static func ack(boot: UInt32, upTo: UInt32) -> Data { var d = Data([3]); d.put(boot); d.put24(upTo); return d }
    public static func stop() -> Data { Data([4]) }
}

public struct BootInfo: Equatable {
    public var side: StreamHead.Side, cfg: UInt8, firmware: UInt8, bootId: UInt32, deviceId: String, flashFrames: UInt16
    public init(_ d: Data) throws {
        guard d.count == 20 else { throw SkrError("the boot's description has the wrong size") }
        guard d.at(0, UInt8.self) == 1 else { throw SkrError("the boot speaks a newer protocol than this app") }
        side = [.none, .left, .right][min(Int(d.at(1, UInt8.self)), 2)]
        cfg = d.at(2); firmware = d.at(3); bootId = d.at(4); flashFrames = d.at(16)
        deviceId = d.sub(8, 8).map { String(format: "%02x", $0) }.joined()
    }
}

public struct BootFrame: Equatable {
    public var cfg: UInt8, flags: UInt8, tempC: Float, bootId: UInt32, tick: UInt32, period: UInt16, index: UInt32, lost: UInt32
    public var counts: [Int16]  // accelerometer first, as in .skr; the frame has the gyro first

    public init?(_ d: Data) {
        guard d.count == BootProtocol.frameBytes, d.at(176, UInt32.self) == crc32(d.sub(0, 176)) else { return nil }
        let v: UInt8 = d.at(0), n = Int(v & 15)
        guard v >> 4 == 1, (1...BootProtocol.samplesPerFrame).contains(n) else { return nil }
        cfg = d.at(1); flags = d.at(2, UInt8.self) >> 4; tempC = 25 + Float(d.at(3, Int8.self)) / 2
        bootId = d.at(4); tick = d.at(8); period = d.at(12); index = d.u24(14); lost = d.u24(17)
        guard period > 0 else { return nil }
        counts = []
        counts.reserveCapacity(6 * n)
        for s in 0..<n { for k in [3, 4, 5, 0, 1, 2] { counts.append(d.at(20 + 12 * s + 2 * k)) } }
    }
}

public struct BootBeat: Equatable {
    public var bootId: UInt32, tick: UInt32, nextIndex: UInt32, ahead: UInt8, batteryMv: UInt16, tempC: Float, flags: UInt8
    public init?(_ d: Data) {
        guard d.count == 16 else { return nil }
        bootId = d.at(0); tick = d.at(4); nextIndex = d.u24(8); ahead = d.at(11); batteryMv = d.at(12); tempC = 25 + Float(d.at(14, Int8.self)) / 2; flags = d.at(15)
    }
    /// What the skier should know, if anything. Never suggests charging a cold battery.
    public var warning: String? {
        let low = flags & 4 != 0, cold = flags & 8 != 0
        if low && cold { return "Battery low. Warm the box up indoors before charging." }
        if flags & 16 != 0 { return "The sensor stopped working. Switch it off and on." }
        if flags & 2 != 0 { return "The sensor cannot store data. Keep the phone close." }
        if flags & 1 != 0 { return "The sensor's memory is full. Bring the phone close." }
        return low ? "Battery low." : nil
    }
}

/// Counter that wraps after `bits`: the value nearest to the last one seen.
public struct Unwrap {
    let bits: Int
    var last: Int64?
    public init(bits: Int) { self.bits = bits }
    public mutating func callAsFunction(_ raw: UInt32) -> Int64 {
        let v = peek(raw)
        if v > last ?? -1 { last = v }
        return v
    }
    public func peek(_ raw: UInt32) -> Int64 {
        guard let l = last else { return Int64(raw) }
        let m = Int64(1) << bits
        var d = (Int64(raw) - l) % m
        if d < 0 { d += m }
        if d >= m / 2 { d -= m }
        return l + d  // may be negative for a frame from before the first one seen
    }
}

/// Device time in ns from 32768 Hz ticks, in whole numbers as the reference importer does.
public func tickNs(_ t: Int64) -> Int64 { (t * 1_953_125 + 32) / 64 }
