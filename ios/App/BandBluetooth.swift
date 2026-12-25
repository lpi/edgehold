// UNCOMPILED: written on Linux without Apple's SDK. Never built, never run on an iPhone. No band has been connected.
import CoreBluetooth
import Foundation
import EdgeholdCore

/// The radio side of the Xiaomi bands. All decisions are in EdgeholdCore.BandLink, which is tested against a made-up band. Runs on the recorder's queue.
final class BandBluetooth: NSObject, CBCentralManagerDelegate, CBPeripheralDelegate {
    struct Band { var id: UUID, name: String, side: StreamHead.Side, keys: [Data] }

    var onFound: (UUID, String) -> Void = { _, _ in }  // for the list on the screen
    private let queue: DispatchQueue, clock: HostClock, recorder: Recorder?, bands: [Band], logs: URL?
    private var central: CBCentralManager?, peers: [UUID: Peer] = [:], timer: DispatchSourceTimer?, seen: [UUID: CBPeripheral] = [:]
    private static let service = CBUUID(string: BandWire.service), rx = CBUUID(string: BandWire.fromBand), tx = CBUUID(string: BandWire.toBand)

    private final class Peer {
        let band: Band, link: BandLink, log: RawLog?
        var device: CBPeripheral?, tx: CBCharacteristic?, out: [Data] = []
        init(_ b: Band, _ l: BandLink, _ r: RawLog?) { band = b; link = l; log = r }
    }

    /// Without a recorder it only looks for bands, for the setup screen.
    init(queue: DispatchQueue, clock: HostClock, recorder: Recorder?, bands: [Band], logs: URL?) {
        self.queue = queue; self.clock = clock; self.recorder = recorder; self.bands = bands; self.logs = logs
    }

    func start() {
        let c = clock
        for b in bands {
            let l = BandLink(name: b.side == .left ? "Left band" : "Right band", side: b.side, keys: b.keys, now: { c.now() })
            let p = Peer(b, l, logs.flatMap { RawLog(folder: $0, side: b.side.rawValue, now: c.now()) })
            l.write = { [weak self, weak p] d in guard let self, let p else { return }; p.out.append(contentsOf: self.cut(d, p)); self.pump(p) }
            l.reconnect = { [weak self, weak p] in
                guard let self, let d = p?.device else { return }
                self.central?.cancelPeripheralConnection(d)  // didDisconnect connects again
            }
            if let log = p.log { l.raw = { log.add($0) } }
            peers[b.id] = p
            recorder?.add(l)
        }
        central = CBCentralManager(delegate: self, queue: queue, options: nil)
        let t = DispatchSource.makeTimerSource(queue: queue)
        t.schedule(deadline: .now() + 3, repeating: 3)
        t.setEventHandler { [weak self] in self?.look() }
        t.resume()
        timer = t
    }

    /// Ten times a second, from the recorder's timer.
    func step() { for p in peers.values { p.link.step() } }
    func flush() { for p in peers.values { p.log?.flush() } }
    var reports: [(String, String)] { peers.values.map { ($0.link.name, $0.link.stats.report) }.sorted { $0.0 < $1.0 } }

    /// The band gets half a second between "pause" and "finished", then the connection ends. Keeps itself alive for that long.
    func stop() {
        timer?.cancel(); timer = nil
        for p in peers.values { recorder?.remove(p.link) }
        queue.asyncAfter(deadline: .now() + 0.6) { [self] in
            for p in peers.values { p.link.finish(); p.log?.close(report: p.link.stats.report) }
            queue.asyncAfter(deadline: .now() + 0.4) { [self] in
                central?.stopScan()
                for p in peers.values { if let d = p.device { central?.cancelPeripheralConnection(d) } }
                peers = [:]; central = nil
            }
        }
    }

    // MARK: finding

    func centralManagerDidUpdateState(_ c: CBCentralManager) {
        guard c.state == .poweredOn else {
            for p in peers.values { p.tx = nil; p.out = []; p.link.disconnected() }
            recorder?.onStatus("Bluetooth", c.state == .unauthorized ? "Not allowed. Settings, Edgehold, Bluetooth." : c.state == .poweredOff ? "Switched off" : "Not ready")
            return
        }
        recorder?.onStatus("Bluetooth", "On")
        look()
        c.scanForPeripherals(withServices: [Self.service])
    }

    /// A band that is paired with this iPhone does not advertise: iOS already holds the connection, and other apps get it from this list.
    private func look() {
        guard let c = central, c.state == .poweredOn else { return }
        for d in c.retrieveConnectedPeripherals(withServices: [Self.service]) { found(d) }
        for d in c.retrievePeripherals(withIdentifiers: Array(peers.keys)) { found(d) }
    }

    func centralManager(_ c: CBCentralManager, didDiscover d: CBPeripheral, advertisementData: [String: Any], rssi: NSNumber) { found(d) }

    private func found(_ d: CBPeripheral) {
        if seen[d.identifier] == nil { seen[d.identifier] = d; onFound(d.identifier, d.name ?? "Unnamed device") }
        guard let p = peers[d.identifier], p.device == nil, let c = central else { return }
        p.device = d
        d.delegate = self
        c.connect(d)  // waits as long as it takes
    }

    func centralManager(_ c: CBCentralManager, willRestoreState state: [String: Any]) {}
    func centralManager(_ c: CBCentralManager, didConnect d: CBPeripheral) { d.discoverServices([Self.service]) }
    func centralManager(_ c: CBCentralManager, didFailToConnect d: CBPeripheral, error: Error?) { again(d) }
    func centralManager(_ c: CBCentralManager, didDisconnectPeripheral d: CBPeripheral, error: Error?) {
        if let p = peers[d.identifier] { p.tx = nil; p.out = []; p.link.disconnected() }
        again(d)
    }
    private func again(_ d: CBPeripheral) {
        guard peers[d.identifier] != nil, timer != nil else { return }
        queue.asyncAfter(deadline: .now() + 2) { [weak self] in self?.central?.connect(d) }
    }

    // MARK: talking

    func peripheral(_ d: CBPeripheral, didDiscoverServices error: Error?) {
        guard let s = d.services?.first(where: { $0.uuid == Self.service }) else { return missing(d) }
        d.discoverCharacteristics([Self.rx, Self.tx], for: s)
    }
    func peripheral(_ d: CBPeripheral, didModifyServices gone: [CBService]) { d.discoverServices([Self.service]) }

    func peripheral(_ d: CBPeripheral, didDiscoverCharacteristicsFor s: CBService, error: Error?) {
        let all = s.characteristics ?? []
        guard let p = peers[d.identifier], let rx = all.first(where: { $0.uuid == Self.rx }), let tx = all.first(where: { $0.uuid == Self.tx }) else { return missing(d) }
        p.tx = tx
        d.setNotifyValue(true, for: rx)
    }

    private func missing(_ d: CBPeripheral) {
        if let p = peers[d.identifier] { recorder?.onStatus(p.link.name, "This device does not have the channel of a Smart Band 9 or 10.") }
    }

    func peripheral(_ d: CBPeripheral, didUpdateNotificationStateFor c: CBCharacteristic, error: Error?) {
        guard let p = peers[d.identifier], c.uuid == Self.rx else { return }
        if c.isNotifying { p.link.connected() } else if error != nil { recorder?.onStatus(p.link.name, "The band did not open its channel. Close Mi Fitness completely.") }
    }

    func peripheral(_ d: CBPeripheral, didUpdateValueFor c: CBCharacteristic, error: Error?) {
        let t = clock.now()  // before anything else: the arrival time
        guard error == nil, c.uuid == Self.rx, let v = c.value, let p = peers[d.identifier] else { return }
        p.link.received(v, hostNs: t)
    }

    func peripheral(_ d: CBPeripheral, didWriteValueFor c: CBCharacteristic, error: Error?) {}

    private func cut(_ d: Data, _ p: Peer) -> [Data] {
        let n = max(20, p.device?.maximumWriteValueLength(for: .withoutResponse) ?? 20)
        return stride(from: 0, to: d.count, by: n).map { Data(d.dropFirst($0).prefix(n)) }
    }

    private func pump(_ p: Peer) {
        guard let d = p.device, let c = p.tx else { return }
        while !p.out.isEmpty, d.canSendWriteWithoutResponse { d.writeValue(p.out.removeFirst(), for: c, type: .withoutResponse) }
    }
    func peripheralIsReady(toSendWriteWithoutResponse d: CBPeripheral) { if let p = peers[d.identifier] { pump(p) } }
}

/// Every sample exactly as the band sent it, for the first tests: arrival (phone clock, ns), a or g, the band's own stamp, x, y, z.
final class RawLog {
    let url: URL
    private var handle: FileHandle?, buffer = ""
    init?(folder: URL, side: String, now: Int64) {
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        url = folder.appendingPathComponent("band_\(now / 1_000_000_000)_\(side).csv")
        guard FileManager.default.createFile(atPath: url.path, contents: Data("arrival_ns,sensor,band_stamp,x,y,z\n".utf8)) else { return nil }
        handle = try? FileHandle(forWritingTo: url)
        _ = try? handle?.seekToEnd()
    }
    func add(_ line: String) { buffer += line; if buffer.utf8.count > 65536 { flush() } }
    func flush() { if !buffer.isEmpty { try? handle?.write(contentsOf: Data(buffer.utf8)); buffer = "" } }
    func close(report: String) {
        flush(); try? handle?.close(); handle = nil
        try? Data(report.utf8).write(to: url.deletingPathExtension().appendingPathExtension("txt"))
    }
}
