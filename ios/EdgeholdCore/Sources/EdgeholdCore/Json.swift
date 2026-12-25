import Foundation

/// JSON written exactly as Python's json.dumps(..., sort_keys=True) writes it, so that files from the phone and from the desk are the same bytes.
public enum Json: Equatable, Codable {
    case null, bool(Bool), int(Int64), double(Double), string(String), array([Json]), object([String: Json])

    public init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let v = try? c.decode(Bool.self) { self = .bool(v) }
        else if let v = try? c.decode(Int64.self) { self = .int(v) }
        else if let v = try? c.decode(Double.self) { self = .double(v) }
        else if let v = try? c.decode(String.self) { self = .string(v) }
        else if let v = try? c.decode([Json].self) { self = .array(v) }
        else { self = .object(try c.decode([String: Json].self)) }
    }

    public func encode(to encoder: Encoder) throws { throw SkrError("use text()") }

    public static func parse(_ d: Data) throws -> Json { try JSONDecoder().decode(Json.self, from: d) }

    public func text(compact: Bool) -> String {
        let comma = compact ? "," : ", ", colon = compact ? ":" : ": "
        switch self {
        case .null: return "null"
        case .bool(let v): return v ? "true" : "false"
        case .int(let v): return String(v)
        case .double(let v): return Json.python(v)
        case .string(let v): return Json.quote(v)
        case .array(let v): return "[" + v.map { $0.text(compact: compact) }.joined(separator: comma) + "]"
        case .object(let v):
            // Python sorts keys by code point, not by the user's language.
            let keys = v.keys.sorted { $0.unicodeScalars.lexicographicallyPrecedes($1.unicodeScalars) }
            return "{" + keys.map { Json.quote($0) + colon + v[$0]!.text(compact: compact) }.joined(separator: comma) + "}"
        }
    }

    public subscript(key: String) -> Json? { if case .object(let o) = self { return o[key] } else { return nil } }
    public var string: String? { if case .string(let v) = self { return v } else { return nil } }
    public var int: Int64? { if case .int(let v) = self { return v } else { return nil } }
    public var number: Double? { switch self { case .int(let v): return Double(v); case .double(let v): return v; default: return nil } }

    /// Python's repr(float): shortest digits that read back the same, exponent form below 1e-4 and from 1e16.
    static func python(_ v: Double) -> String {
        precondition(v.isFinite, "no NaN in a recording's JSON")
        if v == 0 { return v.sign == .minus ? "-0.0" : "0.0" }
        // Swift's description has the same shortest digits; only the layout differs. Take the digits and lay them out again.
        var s = "\(abs(v))", exp = 0
        if let e = s.firstIndex(where: { $0 == "e" || $0 == "E" }) {
            exp = Int(s[s.index(after: e)...])!
            s = String(s[..<e])
        }
        let parts = s.split(separator: ".", omittingEmptySubsequences: false)
        var digits = String(parts[0]) + (parts.count > 1 ? String(parts[1]) : "")
        var point = parts[0].count + exp // the decimal point stands before digits[point]
        while digits.hasPrefix("0") { digits.removeFirst(); point -= 1 }
        while digits.count > 1 && digits.hasSuffix("0") { digits.removeLast() }
        let e10 = point - 1
        var out: String
        if e10 < -4 || e10 >= 16 {
            let rest = digits.dropFirst()
            out = String(digits.first!) + (rest.isEmpty ? "" : "." + rest) + "e" + (e10 < 0 ? "-" : "+") + (abs(e10) < 10 ? "0" : "") + String(abs(e10))
        } else if point <= 0 {
            out = "0." + String(repeating: "0", count: -point) + digits
        } else if digits.count <= point {
            out = digits + String(repeating: "0", count: point - digits.count) + ".0"
        } else {
            out = String(digits.prefix(point)) + "." + digits.dropFirst(point)
        }
        if v < 0 { out = "-" + out }
        return out
    }

    static func quote(_ s: String) -> String {
        var o = "\""
        for u in s.utf16 {
            switch u {
            case 0x22: o += "\\\""
            case 0x5C: o += "\\\\"
            case 0x0A: o += "\\n"
            case 0x0D: o += "\\r"
            case 0x09: o += "\\t"
            case 0x08: o += "\\b"
            case 0x0C: o += "\\f"
            case 0x20...0x7E: o.unicodeScalars.append(Unicode.Scalar(UInt8(u)))
            default: let h = String(u, radix: 16); o += "\\u" + String(repeating: "0", count: 4 - h.count) + h
            }
        }
        return o + "\""
    }
}
