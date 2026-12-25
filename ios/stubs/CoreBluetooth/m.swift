import Foundation
public struct CBUUID: Hashable { public init(string: String) {} }
public class CBAttribute: NSObject { public var uuid: CBUUID { fatalError() } }
public class CBService: CBAttribute { public var characteristics: [CBCharacteristic]? { nil } }
public class CBCharacteristic: CBAttribute { public var value: Data? { nil }; public var isNotifying: Bool { false } }
public enum CBCharacteristicWriteType { case withResponse, withoutResponse }
public enum CBPeripheralState { case disconnected, connecting, connected, disconnecting }
public enum CBManagerState { case unknown, resetting, unsupported, unauthorized, poweredOff, poweredOn }
public class CBPeripheral: NSObject {
    public var identifier: UUID { UUID() }; public var name: String? { nil }; public weak var delegate: CBPeripheralDelegate?; public var state: CBPeripheralState { .connected }; public var services: [CBService]? { nil }
    public func discoverServices(_ s: [CBUUID]?) {}; public func discoverCharacteristics(_ c: [CBUUID]?, for s: CBService) {}; public func readValue(for c: CBCharacteristic) {}
    public func setNotifyValue(_ e: Bool, for c: CBCharacteristic) {}; public func writeValue(_ d: Data, for c: CBCharacteristic, type: CBCharacteristicWriteType) {}
    public var canSendWriteWithoutResponse: Bool { true }
    public func maximumWriteValueLength(for t: CBCharacteristicWriteType) -> Int { 0 }
}
public let CBCentralManagerOptionRestoreIdentifierKey = "", CBCentralManagerRestoredStatePeripheralsKey = ""
public class CBCentralManager: NSObject {
    public init(delegate: CBCentralManagerDelegate?, queue: DispatchQueue?, options: [String: Any]?) {}
    public var state: CBManagerState { .poweredOn }
    public func scanForPeripherals(withServices s: [CBUUID]?, options: [String: Any]? = nil) {}; public func stopScan() {}; public func connect(_ p: CBPeripheral, options: [String: Any]? = nil) {}
    public func cancelPeripheralConnection(_ p: CBPeripheral) {}; public func retrievePeripherals(withIdentifiers: [UUID]) -> [CBPeripheral] { [] }; public func retrieveConnectedPeripherals(withServices: [CBUUID]) -> [CBPeripheral] { [] }
}
public protocol CBCentralManagerDelegate: NSObjectProtocol {
    func centralManagerDidUpdateState(_ central: CBCentralManager)
    func centralManager(_ central: CBCentralManager, willRestoreState dict: [String: Any])
    func centralManager(_ central: CBCentralManager, didDiscover peripheral: CBPeripheral, advertisementData: [String: Any], rssi RSSI: NSNumber)
    func centralManager(_ central: CBCentralManager, didConnect peripheral: CBPeripheral)
    func centralManager(_ central: CBCentralManager, didFailToConnect peripheral: CBPeripheral, error: Error?)
    func centralManager(_ central: CBCentralManager, didDisconnectPeripheral peripheral: CBPeripheral, error: Error?)
}
public protocol CBPeripheralDelegate: NSObjectProtocol {
    func peripheral(_ peripheral: CBPeripheral, didDiscoverServices error: Error?)
    func peripheral(_ peripheral: CBPeripheral, didModifyServices invalidatedServices: [CBService])
    func peripheral(_ peripheral: CBPeripheral, didDiscoverCharacteristicsFor service: CBService, error: Error?)
    func peripheral(_ peripheral: CBPeripheral, didUpdateNotificationStateFor characteristic: CBCharacteristic, error: Error?)
    func peripheral(_ peripheral: CBPeripheral, didUpdateValueFor characteristic: CBCharacteristic, error: Error?)
    func peripheralIsReady(toSendWriteWithoutResponse peripheral: CBPeripheral)
    func peripheral(_ peripheral: CBPeripheral, didWriteValueFor characteristic: CBCharacteristic, error: Error?)
}
public extension CBPeripheralDelegate { func peripheralIsReady(toSendWriteWithoutResponse peripheral: CBPeripheral) {} }
