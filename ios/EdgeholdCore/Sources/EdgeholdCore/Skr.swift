import Foundation

/// SKR1, the recording format. SPEC.md section 5 and src/edgehold/recording.py are the reference; the tests compare bytes with the Python writer.
public struct StreamHead: Equatable {
    public enum Side: String { case left, right, none }
    public enum Place: String { case cuff, shell, ski, leg, body }
    public var id: UInt8, side: Side, place: Place, device: String, rateHz: Double
    public var accRangeG: Double, accScale: Double        // m/s² per count
    public var gyroRangeDps: Double?, gyroScale: Double?  // rad/s per count; nil = no gyro
    public var resolutionNs: Double, errorPpm: Double?
    public var xM: Double?                                // only for a sensor on a ski

    public init(id: UInt8, side: Side, place: Place = .cuff, device: String, rateHz: Double, accRangeG: Double, accScale: Double,
                gyroRangeDps: Double?, gyroScale: Double?, resolutionNs: Double, errorPpm: Double? = nil, xM: Double? = nil) {
        self.id = id; self.side = side; self.place = place; self.device = device; self.rateHz = rateHz
        self.accRangeG = accRangeG; self.accScale = accScale; self.gyroRangeDps = gyroRangeDps; self.gyroScale = gyroScale
        self.resolutionNs = resolutionNs; self.errorPpm = errorPpm; self.xM = xM
    }

    public var axes: Int { gyroScale == nil ? 3 : 6 }

    var json: Json {
        var o: [String: Json] = [
            "id": .int(Int64(id)), "side": .string(side.rawValue), "place": .string(place.rawValue), "device": .string(device), "rate_hz": .double(rateHz),
            "acc": .object(["range_g": .double(accRangeG), "scale": .double(accScale)]), "gyro": .null,
            "clock": .object(["resolution_ns": .double(resolutionNs), "error_ppm": errorPpm.map(Json.double) ?? .null])]
        if let r = gyroRangeDps, let s = gyroScale { o["gyro"] = .object(["range_dps": .double(r), "scale": .double(s)]) }
        if let x = xM { o["x_m"] = .double(x) }
        return .object(o)
    }

    init(_ j: Json) throws {
        func need<T>(_ v: T?, _ what: String) throws -> T { if let v { return v } else { throw SkrError("bad stream header: \(what)") } }
        guard case .object(let o) = j, Set(o.keys).subtracting(["x_m"]) == ["id", "side", "place", "device", "rate_hz", "acc", "gyro", "clock"] else { throw SkrError("bad stream header: keys") }
        id = try need(j["id"]?.int.flatMap { UInt8(exactly: $0) }, "id")
        side = try need(j["side"]?.string.flatMap(Side.init), "side")
        place = try need(j["place"]?.string.flatMap(Place.init), "place")
        device = try need(j["device"]?.string, "device")
        rateHz = try need(j["rate_hz"]?.number, "rate_hz")
        accRangeG = try need(j["acc"]?["range_g"]?.number, "acc"); accScale = try need(j["acc"]?["scale"]?.number, "acc")
        if j["gyro"] == .null { gyroRangeDps = nil; gyroScale = nil }
        else { gyroRangeDps = try need(j["gyro"]?["range_dps"]?.number, "gyro"); gyroScale = try need(j["gyro"]?["scale"]?.number, "gyro") }
        resolutionNs = try need(j["clock"]?["resolution_ns"]?.number, "clock"); errorPpm = j["clock"]?["error_ppm"]?.number
        xM = j["x_m"]?.number
        guard rateHz > 0, accRangeG > 0, accScale > 0, gyroRangeDps ?? 1 > 0, gyroScale ?? 1 > 0 else { throw SkrError("bad stream header: not positive") }
        if let x = xM, place != .ski || abs(x) >= 1.5 { throw SkrError("bad stream header: x_m") }
    }
}

public struct FileHead: Equatable {
    public var session: String, createdUtc: String, source: String, app: String, notes: String, streams: [StreamHead]
    public init(session: String, createdUtc: String, source: String, app: String, notes: String = "", streams: [StreamHead]) {
        self.session = session; self.createdUtc = createdUtc; self.source = source; self.app = app; self.notes = notes; self.streams = streams
    }
    var json: Json {
        .object(["format": .string("SKR1"), "session": .string(session), "created_utc": .string(createdUtc), "source": .string(source), "app": .string(app),
                 "notes": .string(notes), "streams": .array(streams.map(\.json))])
    }
    init(_ d: Data) throws {
        let j = try Json.parse(d)
        guard case .object(let o) = j, o["format"] == .string("SKR1"), Set(o.keys).isSubset(of: ["format", "session", "created_utc", "source", "app", "streams", "notes"]),
              case .array(let s)? = o["streams"] else { throw SkrError("bad header") }
        session = o["session"]?.string ?? ""; createdUtc = o["created_utc"]?.string ?? ""; source = o["source"]?.string ?? ""
        app = o["app"]?.string ?? ""; notes = o["notes"]?.string ?? ""; streams = try s.map(StreamHead.init)
        guard Set(streams.map(\.id)).count == streams.count else { throw SkrError("bad header: the same stream id twice") }
    }
}

/// One block of samples in the sensor's own counts: accelerometer x y z, then gyro x y z if there is one, sample after sample.
public struct ImuBlock: Equatable {
    public var stream: UInt8, epoch: UInt32, index0: UInt64, devNs: Int64, periodNs: Double, lost: UInt32, tempC: Float
    public var hostNs: Int64?     // arrival on the phone; nil if it says nothing about the clock
    public var axes: Int          // 6, or 3 without a gyro
    public var counts: [Int16]
    public var offsetsUs: [Int32]?, trueTimes: Bool
    public init(stream: UInt8, epoch: UInt32, index0: UInt64, devNs: Int64, periodNs: Double, lost: UInt32 = 0, tempC: Float = .nan, hostNs: Int64?, axes: Int = 6, counts: [Int16],
                offsetsUs: [Int32]? = nil, trueTimes: Bool = false) {
        self.stream = stream; self.epoch = epoch; self.index0 = index0; self.devNs = devNs; self.periodNs = periodNs; self.lost = lost; self.tempC = tempC
        self.hostNs = hostNs; self.axes = axes; self.counts = counts; self.offsetsUs = offsetsUs; self.trueTimes = trueTimes
    }
}

public struct Beat: Equatable {
    public var stream: UInt8, epoch: UInt32, devNs: Int64, hostNs: Int64
    public init(stream: UInt8, epoch: UInt32, devNs: Int64, hostNs: Int64) { self.stream = stream; self.epoch = epoch; self.devNs = devNs; self.hostNs = hostNs }
}

public struct Fix: Equatable {
    public var hostNs: Int64, lat: Double, lon: Double, alt: Float, speed: Float, courseDeg: Float, hAcc: Float, vAcc: Float, speedAcc: Float
    /// NaN where the phone does not know.
    public init(hostNs: Int64, lat: Double, lon: Double, alt: Float = .nan, speed: Float = .nan, courseDeg: Float = .nan, hAcc: Float = .nan, vAcc: Float = .nan, speedAcc: Float = .nan) {
        self.hostNs = hostNs; self.lat = lat; self.lon = lon; self.alt = alt; self.speed = speed; self.courseDeg = courseDeg; self.hAcc = hAcc; self.vAcc = vAcc; self.speedAcc = speedAcc
    }
}

public struct Pressure: Equatable {
    public var hostNs: Int64, pa: Float, tempC: Float
    public init(hostNs: Int64, pa: Float, tempC: Float = .nan) { self.hostNs = hostNs; self.pa = pa; self.tempC = tempC }
}

public struct Event: Equatable {
    public enum Kind: String { case runStart = "run_start", runEnd = "run_end", stomp, still, mountChanged = "mount_changed", note }
    public var hostNs: Int64, kind: Kind, data: [String: Json]
    public init(hostNs: Int64, kind: Kind, data: [String: Json] = [:]) { self.hostNs = hostNs; self.kind = kind; self.data = data }
}

public enum Chunk: Equatable {
    case head(FileHead), imu(ImuBlock), beat(Beat), fix(Fix), pressure(Pressure), event(Event)

    public static let magic = Data([0x53, 0x4B, 0x52, 0x31, 0x0D, 0x0A, 0x1A, 0x0A])
    static let maxPayload = 1 << 20
    static let noHost = Int64.min

    /// The bytes that go into the file: type, length, payload, CRC-32 of all three.
    public func encoded() throws -> Data {
        var p = Data()
        let type: String
        switch self {
        case .head(let h): type = "HEAD"; p = Data(h.json.text(compact: true).utf8)
        case .imu(let b):
            type = "IMU_"
            p.reserveCapacity(52 + 2 * b.counts.count)
            let n = try b.sampleCount()
            p.put(b.stream); p.put(UInt8(b.offsetsUs == nil ? 0 : b.trueTimes ? 3 : 1)); p.put(n); p.put(b.epoch); p.put(b.index0); p.put(b.devNs)
            p.put(b.periodNs); p.put(b.lost); p.put(b.tempC); p.put(b.hostNs ?? Chunk.noHost)
            for o in b.offsetsUs ?? [] { p.put(o) }
            for c in b.counts { p.put(c) }
        case .beat(let b): type = "CLKB"; p.put(b.stream); p.append(contentsOf: [0, 0, 0]); p.put(b.epoch); p.put(b.devNs); p.put(b.hostNs)
        case .fix(let f):
            type = "GNSS"; p.put(f.hostNs); p.put(f.lat); p.put(f.lon)
            for v in [f.alt, f.speed, f.courseDeg, f.hAcc, f.vAcc, f.speedAcc] { p.put(v) }
        case .pressure(let b): type = "BARO"; p.put(b.hostNs); p.put(b.pa); p.put(b.tempC)
        case .event(let e):
            type = "EVNT"
            p = Data(Json.object(e.data.merging(["t_host_ns": .int(e.hostNs), "type": .string(e.kind.rawValue)]) { $1 }).text(compact: false).utf8)
        }
        guard p.count <= Chunk.maxPayload else { throw SkrError("chunk too large") }
        var d = Data(type.utf8)
        d.reserveCapacity(p.count + 12)
        d.put(UInt32(p.count)); d.append(p); d.put(crc32(d))
        return d
    }

    /// nil for a payload that passed its checksum but makes no sense.
    init?(type: String, payload p: Data) {
        switch type {
        case "HEAD": guard let h = try? FileHead(p) else { return nil }; self = .head(h)
        case "IMU_":
            guard p.count >= 48 else { return nil }
            let flags: UInt8 = p.at(1), n = Int(p.at(2, UInt16.self)), body = 48 + (flags & 1 == 1 ? 4 * n : 0), host: Int64 = p.at(40)
            let axes = n == 0 ? 0 : (p.count - body) / (2 * n)
            guard n > 0, axes == 3 || axes == 6, p.count == body + 2 * n * axes else { return nil }
            self = .imu(ImuBlock(stream: p.at(0), epoch: p.at(4), index0: p.at(8), devNs: p.at(16), periodNs: p.f64(24), lost: p.at(32), tempC: p.f32(36), hostNs: host == Chunk.noHost ? nil : host, axes: axes,
                                 counts: (0..<n * axes).map { p.at(body + 2 * $0) }, offsetsUs: flags & 1 == 1 ? (0..<n).map { p.at(48 + 4 * $0) } : nil, trueTimes: flags & 2 == 2))
        case "CLKB": guard p.count == 24 else { return nil }; self = .beat(Beat(stream: p.at(0), epoch: p.at(4), devNs: p.at(8), hostNs: p.at(16)))
        case "GNSS": guard p.count == 48 else { return nil }
            self = .fix(Fix(hostNs: p.at(0), lat: p.f64(8), lon: p.f64(16), alt: p.f32(24), speed: p.f32(28), courseDeg: p.f32(32), hAcc: p.f32(36), vAcc: p.f32(40), speedAcc: p.f32(44)))
        case "BARO": guard p.count == 16 else { return nil }; self = .pressure(Pressure(hostNs: p.at(0), pa: p.f32(8), tempC: p.f32(12)))
        case "EVNT":
            guard let j = try? Json.parse(p), case .object(var o) = j, let t = o.removeValue(forKey: "t_host_ns")?.int, let k = o.removeValue(forKey: "type")?.string.flatMap(Event.Kind.init) else { return nil }
            self = .event(Event(hostNs: t, kind: k, data: o))
        default: return nil
        }
    }
}

extension ImuBlock {
    public var samples: Int { counts.count / axes }

    func sampleCount() throws -> UInt16 {
        guard axes == 3 || axes == 6, periodNs > 0, !counts.isEmpty, counts.count % axes == 0, let n = UInt16(exactly: samples), offsetsUs == nil || offsetsUs!.count == samples else { throw SkrError("bad block") }
        return n
    }
}

public struct SkrFile {
    public var chunks: [Chunk], badBytes: Int
    public var goodLength: Int  // up to the end of the last whole chunk: where writing may go on after a crash

    /// Reads what is whole and skips the rest, searching on byte by byte like the Python reader. Throws only if this is no recording at all.
    public init(_ d: Data) throws {
        guard d.prefix(8) == Chunk.magic else { throw SkrError("not an SKR1 file") }
        let types: Set<String> = ["HEAD", "IMU_", "CLKB", "GNSS", "BARO", "EVNT"], n = d.count
        var i = 8, bad = 0
        chunks = []; goodLength = 8
        while i < n {
            if i + 12 <= n, d[d.startIndex + i] < 0x80, let t = String(data: d.sub(i, 4), encoding: .ascii), types.contains(t) {
                let m = Int(d.at(i + 4, UInt32.self)), e = i + 8 + m
                if m <= Chunk.maxPayload, e + 4 <= n, d.at(e, UInt32.self) == crc32(d.sub(i, 8 + m)) {
                    if let c = Chunk(type: t, payload: d.sub(i + 8, m)) { chunks.append(c) } else { bad += m + 12 }
                    i = e + 4; goodLength = i
                    continue
                }
            }
            i += 1; bad += 1
        }
        badBytes = bad
    }

    public var head: FileHead? { for case .head(let h) in chunks { return h }; return nil }
}

extension Data { func sub(_ o: Int, _ n: Int) -> Data { self[startIndex + o ..< startIndex + o + n] } }
