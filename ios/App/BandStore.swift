// UNCOMPILED: written on Linux without Apple's SDK. Never built, never run on an iPhone.
import Foundation
import Security
import EdgeholdCore

/// Which band is on which boot. The names are ordinary settings; the login keys stay in this iPhone's Keychain and are never shown, logged or exported.
struct SavedBand: Codable, Identifiable, Equatable { var id: UUID, name: String, side: String }

enum BandStore {
    static var bands: [SavedBand] {
        get { UserDefaults.standard.data(forKey: "bands").flatMap { try? JSONDecoder().decode([SavedBand].self, from: $0) } ?? [] }
        set { UserDefaults.standard.set(try? JSONEncoder().encode(newValue), forKey: "bands") }
    }

    /// One band per boot: a new one replaces the old one on that side.
    static func save(_ b: SavedBand, key: Data) {
        for old in bands where old.id == b.id || old.side == b.side { SecItemDelete(query(old.id) as CFDictionary) }
        var item = query(b.id)
        item[kSecValueData as String] = key
        item[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        SecItemAdd(item as CFDictionary, nil)
        bands = bands.filter { $0.id != b.id && $0.side != b.side } + [b]
    }

    static func remove(_ b: SavedBand) { SecItemDelete(query(b.id) as CFDictionary); bands = bands.filter { $0.id != b.id } }

    static func forRadio() -> [BandBluetooth.Band] {
        bands.compactMap { b in
            var q = query(b.id), out: CFTypeRef?
            q[kSecReturnData as String] = true
            guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess, let key = out as? Data else { return nil }
            return .init(id: b.id, name: b.name, side: b.side == "left" ? .left : .right, keys: [key])
        }
    }

    private static func query(_ id: UUID) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "edgehold.band", kSecAttrAccount as String: id.uuidString]
    }

    /// 32 hexadecimal digits, spaces and 0x allowed.
    static func parseKey(_ s: String) -> Data? {
        var h = s.lowercased().filter { !$0.isWhitespace }
        if h.hasPrefix("0x") { h.removeFirst(2) }
        let c = Array(h)
        guard c.count == 32 else { return nil }
        let b = stride(from: 0, to: 32, by: 2).compactMap { UInt8(String(c[$0...$0 + 1]), radix: 16) }
        return b.count == 16 ? Data(b) : nil
    }
}
