// UNCOMPILED: written on Linux without Apple's SDK. Never built, never run on an iPhone, and no boot sensor exists yet.
import CoreBluetooth
import Foundation
import EdgeholdCore

/// Finds boot sensors and moves bytes. All decisions (what to ask for, what to store, when to acknowledge) are in EdgeholdCore.BootLink, which is tested.
/// Runs on the recorder's queue. Another sensor type gets its own SensorSource and, if it uses Bluetooth, an entry in `kinds`.
final class BootBluetooth: NSObject, CBCentralManagerDelegate, CBPeripheralDelegate {
    private let queue: DispatchQueue, clock: HostClock, recorder: Recorder
    private var central: CBCentralManager?
    private var found: [UUID: Peer] = [:]
    private static let service = CBUUID(string: BootProtocol.service)
    private static let info = CBUUID(string: BootProtocol.info), live = CBUUID(string: BootProtocol.live), stored = CBUUID(string: BootProtocol.stored)
    private static let beat = CBUUID(string: BootProtocol.beat), control = CBUUID(string: BootProtocol.control)

    private final class Peer {
        let device: CBPeripheral, link: BootLink
        var chars: [CBUUID: CBCharacteristic] = [:], infoBytes: Data?, notifying: Set<CBUUID> = [], up = false
        var out: [Data] = [], writing = false  // one command at a time, each with a response
        init(_ d: CBPeripheral, _ l: BootLink) { device = d; link = l }
    }

    init(queue: DispatchQueue, clock: HostClock, recorder: Recorder) { self.queue = queue; self.clock = clock; self.recorder = recorder }

    func start() {
        // The identifier lets iOS hand connections back after it removed the app from memory.
        central = CBCentralManager(delegate: self, queue: queue, options: [CBCentralManagerOptionRestoreIdentifierKey: "edgehold.boots"])
    }

    func stop() {
        central?.stopScan()
        for p in found.values { recorder.remove(p.link); central?.cancelPeripheralConnection(p.device) }
        found = [:]; central = nil
    }

    // MARK: finding and connecting

    func centralManager(_ c: CBCentralManager, willRestoreState state: [String: Any]) {
        for d in state[CBCentralManagerRestoredStatePeripheralsKey] as? [CBPeripheral] ?? [] { adopt(d) }
    }

    func centralManagerDidUpdateState(_ c: CBCentralManager) {
        guard c.state == .poweredOn else {
            for p in found.values where p.up { down(p) }
            recorder.onStatus("Bluetooth", c.state == .unauthorized ? "Not allowed. Settings, Edgehold, Bluetooth." : c.state == .poweredOff ? "Switched off" : "Not ready")
            return
        }
        recorder.onStatus("Bluetooth", "On")
        let known = (UserDefaults.standard.stringArray(forKey: "peers") ?? []).compactMap(UUID.init)
        for d in c.retrievePeripherals(withIdentifiers: known) + c.retrieveConnectedPeripherals(withServices: [Self.service]) { adopt(d) }
        for p in found.values {
            if p.device.state == .connected { p.device.discoverServices([Self.service]) } else { c.connect(p.device) }  // waits as long as it takes, also in the background
        }
        c.scanForPeripherals(withServices: [Self.service])
    }

    func centralManager(_ c: CBCentralManager, didDiscover d: CBPeripheral, advertisementData: [String: Any], rssi: NSNumber) {
        guard found[d.identifier] == nil else { return }
        adopt(d)
        UserDefaults.standard.set(found.keys.map(\.uuidString), forKey: "peers")
        c.connect(d)
    }

    private func adopt(_ d: CBPeripheral) {
        guard found[d.identifier] == nil else { return }
        let l = BootLink(name: d.name ?? "Boot sensor"), p = Peer(d, l)
        for (id, x) in recorder.framesOnDisk() { l.restore(boot: id, frames: x.frames, lastDevNs: x.lastDevNs) }
        l.write = { [weak self, weak p] b in guard let self, let p else { return }; p.out.append(b); self.send(p) }
        d.delegate = self
        found[d.identifier] = p
        recorder.add(l)
    }

    func centralManager(_ c: CBCentralManager, didConnect d: CBPeripheral) { d.discoverServices([Self.service]) }
    func centralManager(_ c: CBCentralManager, didFailToConnect d: CBPeripheral, error: Error?) { c.connect(d) }
    func centralManager(_ c: CBCentralManager, didDisconnectPeripheral d: CBPeripheral, error: Error?) {
        if let p = found[d.identifier] { down(p) }
        c.connect(d)
    }

    private func down(_ p: Peer) {
        p.up = false; p.out = []; p.writing = false; p.chars = [:]; p.notifying = []; p.infoBytes = nil
        p.link.disconnected()
    }

    // MARK: talking

    func peripheral(_ d: CBPeripheral, didDiscoverServices error: Error?) {
        for s in d.services ?? [] where s.uuid == Self.service { d.discoverCharacteristics([Self.info, Self.live, Self.stored, Self.beat, Self.control], for: s) }
    }

    func peripheral(_ d: CBPeripheral, didModifyServices gone: [CBService]) { d.discoverServices([Self.service]) }

    func peripheral(_ d: CBPeripheral, didDiscoverCharacteristicsFor s: CBService, error: Error?) {
        guard let p = found[d.identifier] else { return }
        for c in s.characteristics ?? [] {
            p.chars[c.uuid] = c
            if c.uuid == Self.info { d.readValue(for: c) } else { d.setNotifyValue(true, for: c) }
        }
    }

    func peripheral(_ d: CBPeripheral, didUpdateNotificationStateFor c: CBCharacteristic, error: Error?) {
        guard let p = found[d.identifier] else { return }
        if c.isNotifying { p.notifying.insert(c.uuid) }
        ready(p)
    }

    func peripheral(_ d: CBPeripheral, didUpdateValueFor c: CBCharacteristic, error: Error?) {
        let t = clock.now()  // first of all: this is the arrival time that lines the two boots up
        guard error == nil, let p = found[d.identifier], let v = c.value else { return }
        switch c.uuid {
        case Self.live: p.link.frame(v, live: true, hostNs: t)
        case Self.stored: p.link.frame(v, live: false, hostNs: t)
        case Self.beat: p.link.beat(v, hostNs: t)
        case Self.control: p.link.control(v)
        case Self.info: p.infoBytes = v; ready(p)
        default: break
        }
    }

    private func ready(_ p: Peer) {
        guard !p.up, let i = p.infoBytes, p.notifying.isSuperset(of: [Self.live, Self.stored, Self.beat, Self.control]) else { return }
        p.up = true
        // iOS settles the packet size by itself. Without response, the longest write is the same MTU minus 3.
        p.link.connected(info: i, mtu: p.device.maximumWriteValueLength(for: .withoutResponse) + 3)
    }

    private func send(_ p: Peer) {
        guard p.up, !p.writing, !p.out.isEmpty, let c = p.chars[Self.control] else { return }
        p.writing = true
        p.device.writeValue(p.out.removeFirst(), for: c, type: .withResponse)
    }

    func peripheral(_ d: CBPeripheral, didWriteValueFor c: CBCharacteristic, error: Error?) {
        guard let p = found[d.identifier] else { return }
        p.writing = false
        send(p)
    }
}
