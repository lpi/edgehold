import Foundation

/// SHA-256, HMAC, HKDF, AES-128 with CTR and CCM: what the band's login needs. Plain Swift, so that the same code runs in the tests on Linux and on the iPhone.
/// Checked against independent libraries (ios/make_band_vectors.py). Slow and not hardened against timing attacks: fit for 10 kB/s from one's own band, for nothing else.
enum BandCrypto {
    private static let k: [UInt32] = {
        // Fractional parts of the cube roots of the first 64 primes, worked out in integers: floor(cbrt(p) * 2^32) mod 2^32.
        var primes: [UInt64] = [], n: UInt64 = 2
        while primes.count < 64 { if !primes.contains(where: { n % $0 == 0 }) { primes.append(n) }; n += 1 }
        return primes.map { root($0, power: 3) }
    }()
    private static let h0: [UInt32] = [2, 3, 5, 7, 11, 13, 17, 19].map { root($0, power: 2) }

    /// floor(p^(1/power) * 2^32) mod 2^32 by bisection with exact 192-bit products.
    private static func root(_ p: UInt64, power: Int) -> UInt32 {
        func atMost(_ x: UInt64) -> Bool {  // x^power <= p * 2^(32 * power)
            var a: [UInt32] = [1]
            for _ in 0..<power { a = times(a, x) }
            var b = [UInt32](repeating: 0, count: power); b.append(UInt32(p))
            while a.count < b.count { a.append(0) }; while b.count < a.count { b.append(0) }
            for i in a.indices.reversed() where a[i] != b[i] { return a[i] < b[i] }
            return true
        }
        var lo: UInt64 = 1 << 32, hi: UInt64 = 32 << 32
        while hi - lo > 1 { let m = (lo + hi) / 2; if atMost(m) { lo = m } else { hi = m } }
        return UInt32(truncatingIfNeeded: lo)
    }
    private static func times(_ a: [UInt32], _ x: UInt64) -> [UInt32] {
        var out = [UInt32](repeating: 0, count: a.count + 2)
        for (j, w) in [UInt32(truncatingIfNeeded: x), UInt32(x >> 32)].enumerated() {
            var carry: UInt64 = 0
            for i in a.indices { let t = UInt64(a[i]) * UInt64(w) + UInt64(out[i + j]) + carry; out[i + j] = UInt32(truncatingIfNeeded: t); carry = t >> 32 }
            var i = a.count + j
            while carry > 0 && i < out.count { let t = UInt64(out[i]) + carry; out[i] = UInt32(truncatingIfNeeded: t); carry = t >> 32; i += 1 }
        }
        return out
    }

    static func sha256(_ d: Data) -> Data {
        var m = [UInt8](d), h = h0
        let bits = UInt64(m.count) * 8
        m.append(0x80)
        while m.count % 64 != 56 { m.append(0) }
        for s in stride(from: 56, through: 0, by: -8) { m.append(UInt8(truncatingIfNeeded: bits >> UInt64(s))) }
        func r(_ x: UInt32, _ n: UInt32) -> UInt32 { x >> n | x << (32 - n) }
        var w = [UInt32](repeating: 0, count: 64)
        for at in stride(from: 0, to: m.count, by: 64) {
            for i in 0..<16 { w[i] = UInt32(m[at + 4 * i]) << 24 | UInt32(m[at + 4 * i + 1]) << 16 | UInt32(m[at + 4 * i + 2]) << 8 | UInt32(m[at + 4 * i + 3]) }
            for i in 16..<64 {
                let a = r(w[i - 15], 7) ^ r(w[i - 15], 18) ^ w[i - 15] >> 3, b = r(w[i - 2], 17) ^ r(w[i - 2], 19) ^ w[i - 2] >> 10
                w[i] = w[i - 16] &+ a &+ w[i - 7] &+ b
            }
            var v = h
            for i in 0..<64 {
                let s1 = r(v[4], 6) ^ r(v[4], 11) ^ r(v[4], 25), ch = v[4] & v[5] ^ ~v[4] & v[6]
                let t1 = v[7] &+ s1 &+ ch &+ k[i] &+ w[i]
                let s0 = r(v[0], 2) ^ r(v[0], 13) ^ r(v[0], 22), maj = v[0] & v[1] ^ v[0] & v[2] ^ v[1] & v[2]
                v = [t1 &+ s0 &+ maj, v[0], v[1], v[2], v[3] &+ t1, v[4], v[5], v[6]]
            }
            for i in 0..<8 { h[i] = h[i] &+ v[i] }
        }
        return Data(h.flatMap { [UInt8($0 >> 24), UInt8($0 >> 16 & 255), UInt8($0 >> 8 & 255), UInt8($0 & 255)] })
    }

    static func hmac(_ key: Data, _ d: Data) -> Data {
        var k = [UInt8](key.count > 64 ? sha256(key) : key)
        k += [UInt8](repeating: 0, count: 64 - k.count)
        return sha256(Data(k.map { $0 ^ 0x5C }) + sha256(Data(k.map { $0 ^ 0x36 }) + d))
    }

    static func hkdf(_ secret: Data, salt: Data, info: Data, count: Int) -> Data {
        let prk = hmac(salt, secret)
        var out = Data(), t = Data(), i: UInt8 = 1
        while out.count < count { t = hmac(prk, t + info + Data([i])); out += t; i += 1 }
        return out.prefix(count)
    }

    // MARK: AES-128, encryption only: both modes need nothing else

    private static let sbox: [UInt8] = {
        var s = [UInt8](repeating: 0, count: 256), p: UInt8 = 1, q: UInt8 = 1
        func rot(_ x: UInt8, _ n: UInt8) -> UInt8 { x << n | x >> (8 - n) }
        repeat {  // p runs through the field by 3, q is always its inverse
            p = p ^ p << 1 ^ (p & 0x80 != 0 ? 0x1B : 0)
            q ^= q << 1; q ^= q << 2; q ^= q << 4
            if q & 0x80 != 0 { q ^= 0x09 }
            s[Int(p)] = q ^ rot(q, 1) ^ rot(q, 2) ^ rot(q, 3) ^ rot(q, 4) ^ 0x63
        } while p != 1
        s[0] = 0x63
        return s
    }()

    struct Aes {
        private var round: [UInt8]
        init(_ key: Data) {
            precondition(key.count == 16)
            round = [UInt8](key)
            var c: UInt8 = 1
            for i in 4..<44 {
                var t = Array(round[(4 * i - 4)..<(4 * i)])
                if i % 4 == 0 {
                    t = [sbox[Int(t[1])] ^ c, sbox[Int(t[2])], sbox[Int(t[3])], sbox[Int(t[0])]]
                    c = c << 1 ^ (c & 0x80 != 0 ? 0x1B : 0)
                }
                for j in 0..<4 { round.append(round[4 * i - 16 + j] ^ t[j]) }
            }
        }
        func block(_ b: [UInt8]) -> [UInt8] {
            var s = b, t = b
            for i in 0..<16 { s[i] ^= round[i] }
            for n in 1...10 {
                for i in 0..<16 { t[i] = sbox[Int(s[(i + 4 * (i % 4)) % 16])] }  // bytes and rows
                if n < 10 {
                    for c in stride(from: 0, to: 16, by: 4) {
                        let all = t[c] ^ t[c + 1] ^ t[c + 2] ^ t[c + 3], first = t[c]
                        for i in 0..<4 {
                            let x = t[c + i] ^ (i == 3 ? first : t[c + i + 1])
                            s[c + i] = t[c + i] ^ all ^ (x << 1 ^ (x & 0x80 != 0 ? 0x1B : 0))
                        }
                    }
                } else { s = t }
                for i in 0..<16 { s[i] ^= round[16 * n + i] }
            }
            return s
        }
    }

    /// The band's channel cipher: AES-CTR, the key itself as the first counter block, starting again for every message.
    static func ctr(_ key: Data, _ d: Data) -> Data {
        let aes = Aes(key)
        var c = [UInt8](key), out = [UInt8](d)
        for at in stride(from: 0, to: out.count, by: 16) {
            let s = aes.block(c)
            for i in at..<min(at + 16, out.count) { out[i] ^= s[i - at] }
            for i in (0..<16).reversed() { c[i] &+= 1; if c[i] != 0 { break } }
        }
        return Data(out)
    }

    /// AES-CCM with a 12 byte nonce, a 4 byte tag and no associated data. Gives ciphertext, then tag.
    static func ccm(_ key: Data, nonce: Data, _ d: Data) -> Data {
        precondition(nonce.count == 12)
        let aes = Aes(key), p = [UInt8](d), n = p.count
        func counter(_ i: Int) -> [UInt8] { [2] + nonce + [UInt8(i >> 16 & 255), UInt8(i >> 8 & 255), UInt8(i & 255)] }
        var mac = aes.block([UInt8(1 << 3 | 2)] + nonce + [UInt8(n >> 16 & 255), UInt8(n >> 8 & 255), UInt8(n & 255)]), out = p
        for (b, at) in stride(from: 0, to: n, by: 16).enumerated() {
            let s = aes.block(counter(b + 1))
            for i in at..<min(at + 16, n) { mac[i - at] ^= p[i]; out[i] ^= s[i - at] }
            mac = aes.block(mac)
        }
        let s0 = aes.block(counter(0))
        return Data(out + (0..<4).map { mac[$0] ^ s0[$0] })
    }
}
