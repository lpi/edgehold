import Foundation

public struct SkrError: Error, Equatable, CustomStringConvertible {
    public let description: String
    public init(_ d: String) { description = d }
}

/// CRC-32 as in zlib.
public func crc32(_ d: Data) -> UInt32 {
    var c: UInt32 = 0xFFFF_FFFF
    d.withUnsafeBytes { for b in $0 { c = crcTable[Int((c ^ UInt32(b)) & 0xFF)] ^ (c >> 8) } }
    return c ^ 0xFFFF_FFFF
}

private let crcTable: [UInt32] = (0..<256).map { i in (0..<8).reduce(UInt32(i)) { c, _ in c & 1 == 1 ? 0xEDB8_8320 ^ (c >> 1) : c >> 1 } }

extension Data {
    mutating func put<T: FixedWidthInteger>(_ v: T) { Swift.withUnsafeBytes(of: v.littleEndian) { append(contentsOf: $0) } }
    mutating func put(_ v: Double) { put(v.bitPattern) }
    /// Python packs a missing value as the plain quiet NaN. Swift's .nan has the same bits; any other NaN is made the same here.
    mutating func put(_ v: Float) { put((v.isNaN ? Float.nan : v).bitPattern) }
    mutating func put24(_ v: UInt32) { append(UInt8(v & 0xFF)); append(UInt8(v >> 8 & 0xFF)); append(UInt8(v >> 16 & 0xFF)) }

    /// Little-endian value at `o` bytes from the start, whatever slice this is.
    func at<T: FixedWidthInteger>(_ o: Int, _: T.Type = T.self) -> T {
        var v: T = 0
        for i in 0..<MemoryLayout<T>.size { v |= T(truncatingIfNeeded: self[startIndex + o + i]) << (8 * i) }
        return v
    }
    func f32(_ o: Int) -> Float { Float(bitPattern: at(o)) }
    func f64(_ o: Int) -> Double { Double(bitPattern: at(o)) }
    func u24(_ o: Int) -> UInt32 { UInt32(at(o, UInt16.self)) | UInt32(at(o + 2, UInt8.self)) << 16 }
}
