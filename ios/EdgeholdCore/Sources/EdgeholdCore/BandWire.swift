import Foundation

/// Bytes of the Xiaomi band protocol over Bluetooth LE ("V2", service FE95). Written from the facts listed in docs/streams/band-desk.md
/// and from the published findings of freeband (MIT, github.com/cobanov/freeband), which logs in to a Band 10 from an iPhone. No code was copied.
public enum BandWire {
    public static let service = "FE95", fromBand = "005E", toBand = "005F"
    enum Kind: UInt8 { case nack = 0, ack, session, data }
    struct Packet: Equatable { var kind: Kind, seq: UInt8, payload: Data }

    /// Opens a session: version 1.0.0, longest frame 0xFC00, 32 frames without an answer, 10 s of patience. Type, length (u16), value.
    static let openSession = Data([1, 1, 3, 0, 1, 0, 0, 2, 2, 0, 0, 0xFC, 3, 2, 0, 32, 0, 4, 2, 0, 0x10, 0x27])

    static func crc16(_ d: Data) -> UInt16 {
        d.reduce(UInt16(0)) { c, b in (0..<8).reduce(c ^ UInt16(b)) { x, _ in x & 1 == 1 ? x >> 1 ^ 0xA001 : x >> 1 } }
    }

    static func frame(_ kind: Kind, _ seq: UInt8, _ payload: Data = Data()) -> Data {
        var d = Data([0xA5, 0xA5, kind.rawValue, seq])
        d.put(UInt16(payload.count)); d.put(crc16(payload)); d.append(payload)
        return d
    }

    /// Puts frames together again from whatever pieces the radio delivers.
    struct Assembler {
        private var b = Data()
        private(set) var badBytes = 0
        mutating func add(_ d: Data) -> [Packet] {
            b.append(d)
            var out: [Packet] = [], i = 0
            while b.count - i >= 8 {
                let h = b.sub(i, b.count - i), n = Int(h.at(4, UInt16.self))
                guard h.at(0, UInt16.self) == 0xA5A5, let k = Kind(rawValue: h.at(2, UInt8.self) & 15) else { i += 1; badBytes += 1; continue }
                guard h.count >= 8 + n else { break }  // the rest is still on its way
                let p = Data(h.sub(8, n))
                guard crc16(p) == h.at(6, UInt16.self) else { i += 1; badBytes += 1; continue }
                out.append(Packet(kind: k, seq: h.at(3), payload: p))
                i += 8 + n
            }
            b = Data(b.sub(i, b.count - i))
            return out
        }
    }
}

/// The little of protobuf that is needed.
struct Proto {
    enum Value { case number(UInt64), bytes(Data), fixed32(UInt32), fixed64(UInt64) }
    private(set) var fields: [(id: Int, value: Value)] = []
    private(set) var data = Data()

    init() {}
    private mutating func varint(_ v: UInt64) { var v = v; while v > 127 { data.append(UInt8(v & 127 | 128)); v >>= 7 }; data.append(UInt8(v)) }
    func with(_ id: Int, _ v: UInt64) -> Proto { var p = self; p.varint(UInt64(id) << 3); p.varint(v); return p }
    func with(_ id: Int, _ d: Data) -> Proto { var p = self; p.varint(UInt64(id) << 3 | 2); p.varint(UInt64(d.count)); p.data.append(d); return p }
    func with(_ id: Int, _ m: Proto) -> Proto { with(id, m.data) }
    func withFloat(_ id: Int, _ f: Float) -> Proto { var p = self; p.varint(UInt64(id) << 3 | 5); p.data.put(f.bitPattern); return p }
    static func zigzag(_ v: Int) -> UInt64 { UInt64(bitPattern: Int64(v << 1 ^ v >> 63)) }

    init?(_ d: Data) {
        var i = 0
        func number() -> UInt64? {
            var v: UInt64 = 0
            for s in stride(from: 0, to: 70, by: 7) {
                guard i < d.count else { return nil }
                let b: UInt8 = d.at(i); i += 1
                v |= UInt64(b & 127) << UInt64(s)
                if b < 128 { return v }
            }
            return nil
        }
        while i < d.count {
            guard let key = number(), key >> 3 > 0, key >> 3 < 1 << 29 else { return nil }
            let id = Int(key >> 3)
            switch key & 7 {
            case 0: guard let v = number() else { return nil }; fields.append((id, .number(v)))
            case 1: guard d.count - i >= 8 else { return nil }; fields.append((id, .fixed64(d.at(i)))); i += 8
            case 2: guard let n = number(), n <= UInt64(d.count - i) else { return nil }; fields.append((id, .bytes(d.sub(i, Int(n))))); i += Int(n)
            case 5: guard d.count - i >= 4 else { return nil }; fields.append((id, .fixed32(d.at(i)))); i += 4
            default: return nil
            }
        }
    }
    func number(_ id: Int) -> UInt64? { for f in fields.reversed() where f.id == id { if case .number(let v) = f.value { return v } }; return nil }
    func bytes(_ id: Int) -> Data? { for f in fields.reversed() where f.id == id { if case .bytes(let v) = f.value { return v } }; return nil }
    func message(_ id: Int) -> Proto? { bytes(id).flatMap(Proto.init) }
    func all(_ id: Int) -> [Data] { fields.compactMap { if $0.id == id, case .bytes(let v) = $0.value { return v } else { return nil } } }
    func float(_ id: Int) -> Float? { for f in fields where f.id == id { if case .fixed32(let v) = f.value { return Float(bitPattern: v) } }; return nil }
}

/// Login: both sides prove that they know the band's 16 byte key, and agree on two session keys.
struct BandLogin {
    let key: Data, phoneNonce: Data
    struct Session: Equatable { var fromBand: Data, toBand: Data }

    var hello: Data { Proto().with(1, 1).with(2, 26).with(3, Proto().with(30, Proto().with(1, phoneNonce))).data }

    /// The phone's proof and the session keys, or nil if the band's own proof does not fit: then this is not the band's key.
    func answer(bandNonce: Data, bandProof: Data, phoneName: String) -> (command: Data, session: Session)? {
        let k = BandCrypto.hkdf(key, salt: phoneNonce + bandNonce, info: Data("miwear-auth".utf8), count: 64)
        let s = Session(fromBand: Data(k.sub(0, 16)), toBand: Data(k.sub(16, 16)))
        guard BandCrypto.hmac(s.fromBand, bandNonce + phoneNonce) == bandProof else { return nil }
        let phone = Proto().with(1, 1).with(3, Data(phoneName.utf8)).with(4, 0xFFFF_FFFF)  // kind 1 = iPhone
        let proof = Proto().with(1, BandCrypto.hmac(s.toBand, phoneNonce + bandNonce)).with(2, BandCrypto.ccm(s.toBand, nonce: Data(k.sub(36, 4)) + Data(count: 8), phone.data))
        return (Proto().with(1, 1).with(2, 27).with(3, Proto().with(32, proof)).data, s)
    }
}

/// Commands of the "motion-sensing game" workout, during which the band sends raw samples.
enum BandCommand {
    enum Workout: UInt64 { case started = 0, paused = 1, finished = 3 }
    static let game: UInt64 = 810
    static func workout(_ w: Workout, unix: UInt64, utcQuarters: Int) -> Data {
        let s = Proto().with(1, unix).with(2, Proto().with(1, Proto.zigzag(utcQuarters))).with(3, game).with(4, w.rawValue).with(6, 3)
        return Proto().with(1, 8).with(2, 26).with(10, Proto().with(20, s)).data
    }
    static let agree = Proto().with(1, 8).with(2, 30).with(10, Proto().with(26, Proto().with(1, 0).with(2, 2).with(3, 2))).data
    static let battery = Proto().with(1, 2).with(2, 1).data
}

public struct BandSample: Equatable { public var stamp: UInt64, x: Float, y: Float, z: Float }

/// One message with raw samples: field 5 accelerometer in m/s², field 6 gyro, probably in rad/s.
struct BandBatch: Equatable {
    var acc: [BandSample], gyro: [BandSample]
    init?(_ command: Proto) {
        guard let b = command.message(10)?.message(15) else { return nil }
        func read(_ id: Int) -> [BandSample] {
            b.all(id).compactMap { d in
                guard let p = Proto(d), let t = p.number(1) else { return nil }
                return BandSample(stamp: t, x: p.float(2) ?? 0, y: p.float(3) ?? 0, z: p.float(4) ?? 0)
            }
        }
        acc = read(5); gyro = read(6)
        if acc.isEmpty && gyro.isEmpty { return nil }
    }
}
