import Foundation

/// The phone's half of the boot protocol, without any radio. A Bluetooth wrapper feeds it bytes and sends the bytes it returns through `write`.
///
/// Order that must never change: frame arrives, frame is written to the file, file is synced, ACK. A frame is in the ledger only after the sink took it, and
/// `persisted()` is the only place that sends ACK.
public final class BootLink: SensorSource {
    public private(set) var name: String
    public var write: (Data) -> Void = { _ in }
    public private(set) var battery: BootBeat?

    struct Boot { var ledger = Ledger(), index = Unwrap(bits: 24), tick = Unwrap(bits: 32), newest: Int64 = -1, last: Int64?, acked: Int64 = -1, stream: UInt8?, listed = false }
    struct Ask: Equatable { var boot: UInt32, range: ClosedRange<Int64>, got = 0 }
    private(set) var boots: [UInt32: Boot] = [:]
    private(set) var asked: [Ask] = [], waiting: [Ask] = []
    private weak var sink: SensorSink?
    private(set) var info: BootInfo?
    private var connected = false
    private var more = false  // LIST had no room for all recordings
    private var diskFailed = false  // stop asking until a sync succeeds; the boot keeps the data
    static let maxAsks = 4, maxAsk: Int64 = 4096  // the boot takes 8 at a time

    public init(name: String) { self.name = name }

    public func start(_ sink: SensorSink) { self.sink = sink }
    public func stop() { if connected { write(BootProtocol.stop()) } }

    /// After an app restart: what the files on disk already hold for this boot start, in frames.
    public func restore(boot: UInt32, frames: [ClosedRange<Int64>], lastDevNs: Int64) {
        var b = boots[boot] ?? Boot()
        for r in frames { b.ledger.add(r); b.newest = max(b.newest, r.upperBound) }
        b.index.last = b.newest; b.tick.last = lastDevNs * 64 / 1_953_125
        boots[boot] = b
    }

    // MARK: connection

    /// Call once INFO is read and the four notifications are on. `mtu` is the largest notification payload plus 3.
    public func connected(info d: Data, mtu: Int) {
        do {
            guard mtu >= BootProtocol.frameBytes + 3 else { throw SkrError("This phone and the sensor cannot agree on a packet size (\(mtu), 183 needed).") }
            let i = try BootInfo(d)
            if i.side == .none { throw SkrError("This sensor has not been set to left or right.") }
            info = i
            name = i.side == .left ? "Left boot" : "Right boot"
            asked = []; waiting = []
            for k in boots.keys { boots[k]!.listed = false; boots[k]!.acked = -1 }  // the last ACK may have been lost with the connection
            connected = true
            sink?.status("Connected", from: self)
            write(BootProtocol.list())
        } catch { connected = false; sink?.status("\(error)", from: self) }
    }

    public func disconnected() {
        connected = false; asked = []; waiting = []
        sink?.status("Searching. The sensor keeps recording by itself.", from: self)
    }

    // MARK: notifications

    public func frame(_ d: Data, live: Bool, hostNs: Int64) {
        guard let info, let sink, let f = BootFrame(d) else { return }  // a damaged frame is asked for again
        var b = boots[f.bootId] ?? Boot()
        let before = b
        let i = b.index(f.index), dev = tickNs(b.tick(f.tick))
        guard i >= 0 else { return }
        func count() { if !live, let k = asked.firstIndex(where: { $0.boot == f.bootId && $0.range.contains(i) }) { asked[k].got += 1 } }
        if b.ledger.has(i) { boots[f.bootId] = b; count(); return }  // sent twice
        if b.stream == nil {
            guard let h = try? BootProtocol.head(id: 0, side: info.side, device: "edgehold-boot \(info.deviceId)", cfg: f.cfg) else { sink.status("The sensor uses settings this app does not know.", from: self); return }
            b.stream = sink.attach(h, from: self)
        }
        // Samples lost may not reach back over frames we have: a wrong count must not hide a gap that can still be filled.
        let below = b.ledger.spans.last { $0.upperBound < i }?.upperBound ?? -1, lost = min(Int64(f.lost), i - below - 1)
        let n = Int64(BootProtocol.samplesPerFrame)
        let ok = sink.imu(ImuBlock(stream: b.stream!, epoch: f.bootId, index0: UInt64(i * n), devNs: dev, periodNs: Double(f.period) * 476.837158203125, lost: UInt32(clamping: lost * n), tempC: f.tempC,
                                   hostNs: live ? hostNs : nil, counts: f.counts))
        guard ok else { var c = before; c.stream = b.stream; boots[f.bootId] = c; diskFailed = true; return }  // not stored: as if it never came
        count()
        b.ledger.add((i - lost)...i)
        b.newest = max(b.newest, i)
        boots[f.bootId] = b
        if live, b.listed { ask(f.bootId, through: i) }
    }

    public func beat(_ d: Data, hostNs: Int64) {
        guard let v = BootBeat(d) else { return }
        battery = v
        if let w = v.warning { sink?.status(w, from: self) }
        guard var b = boots[v.bootId], let s = b.stream else { return }  // no stream yet: the first frame is at most a moment away
        sink?.beat(Beat(stream: s, epoch: v.bootId, devNs: tickNs(b.tick(v.tick)), hostNs: hostNs))
        boots[v.bootId] = b
    }

    public func control(_ d: Data) {
        guard let op = d.first else { return }
        switch op {
        case 0x81 where d.count >= 2 && d.count == 2 + 10 * Int(d.at(1, UInt8.self)):
            more = d.at(1, UInt8.self) == 17
            for k in 0..<Int(d.at(1, UInt8.self)) {
                let id: UInt32 = d.at(2 + 10 * k), firstRaw = d.u24(6 + 10 * k), lastRaw = d.u24(9 + 10 * k)
                var b = boots[id] ?? Boot()
                let last = b.index(lastRaw)
                b.ledger.first = min(max(b.index.peek(firstRaw), 0), last)
                b.newest = max(b.newest, last); b.listed = true
                boots[id] = b
                ask(id, through: last)
            }
            // A sensor just switched on has nothing to list yet. Its first frames may still get lost on the way, so wait for everything from the start:
            // what it no longer has comes back as gone.
            if let id = info?.bootId, boots[id]?.listed != true { boots[id, default: Boot()].listed = true; ask(id, through: boots[id]!.newest) }
        case 0x82 where d.count == 14:
            let id: UInt32 = d.at(1)
            guard var b = boots[id], let k = asked.firstIndex(where: { $0.boot == id && UInt32($0.range.lowerBound & 0xFF_FFFF) == d.u24(5) }) else { return }
            let a = asked.remove(at: k), sent = Int(d.u24(11))
            // Everything the boot still had was sent. Only if all of that arrived is the rest really gone; otherwise ask again.
            if a.got >= sent { for r in b.ledger.missing(through: a.range.upperBound) where r.overlaps(a.range) { b.ledger.add(r.clamped(to: a.range)) } }
            boots[id] = b
            ask(id, through: b.newest)
        case 0xFF where d.count >= 3 && d.at(1, UInt8.self) == 2:  // SEND refused: the boot is busy or no longer has that start. Try again at the next connection.
            if !asked.isEmpty { asked.removeLast() }
        default: break
        }
        pump()
    }

    // MARK: asking and acknowledging

    private func ask(_ id: UInt32, through last: Int64) {
        guard let b = boots[id] else { return }
        waiting.removeAll { $0.boot == id }
        for r in b.ledger.missing(through: last) {
            var lo = r.lowerBound
            while lo <= r.upperBound {
                let part = lo...min(lo + BootLink.maxAsk - 1, r.upperBound)
                if !asked.contains(where: { $0.boot == id && $0.range.overlaps(part) }) { waiting.append(Ask(boot: id, range: part)) }
                lo = part.upperBound + 1
            }
        }
        pump()
    }

    private func pump() {
        while connected, !diskFailed, asked.count < BootLink.maxAsks, !waiting.isEmpty {
            let a = waiting.removeFirst()
            asked.append(a)
            write(BootProtocol.send(boot: a.boot, first: UInt32(a.range.lowerBound & 0xFF_FFFF), count: UInt32(a.range.upperBound - a.range.lowerBound + 1)))
        }
    }

    public func persisted() {
        guard connected else { return }
        if diskFailed { diskFailed = false; for (id, b) in boots where b.listed { ask(id, through: b.newest) } }
        for (id, b) in boots where b.listed {
            if let c = b.ledger.contiguous, c > b.acked { boots[id]!.acked = c; write(BootProtocol.ack(boot: id, upTo: UInt32(c & 0xFF_FFFF))) }
        }
        if more, asked.isEmpty, waiting.isEmpty { more = false; write(BootProtocol.list()) }
    }

    public var owesData: Bool { !connected && info != nil || !asked.isEmpty || !waiting.isEmpty || more }
}
