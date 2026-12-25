import Foundation

/// Which frames of one boot start are accounted for: safely received, or known to be gone. It decides what to ask for and what may be acknowledged.
public struct Ledger: Equatable {
    public private(set) var spans: [ClosedRange<Int64>] = []  // sorted, apart from each other
    public var first: Int64 = 0  // the oldest frame the boot still has or ever had; nothing before it is waited for

    public init() {}

    public func has(_ i: Int64) -> Bool { spans.contains { $0.contains(i) } }

    public mutating func add(_ r: ClosedRange<Int64>) {
        var lo = r.lowerBound, hi = r.upperBound, keep: [ClosedRange<Int64>] = []
        for s in spans {
            if s.upperBound < lo - 1 || s.lowerBound > hi + 1 { keep.append(s) } else { lo = min(lo, s.lowerBound); hi = max(hi, s.upperBound) }
        }
        keep.append(lo...hi)
        spans = keep.sorted { $0.lowerBound < $1.lowerBound }
    }

    /// Highest index up to which nothing is missing, or nil.
    public var contiguous: Int64? {
        for s in spans where s.upperBound >= first { return s.lowerBound <= first ? s.upperBound : nil }
        return nil
    }

    /// Holes from `first` up to and including `last`.
    public func missing(through last: Int64) -> [ClosedRange<Int64>] {
        var at = first, out: [ClosedRange<Int64>] = []
        for s in spans where s.upperBound >= first {
            if s.lowerBound > last { break }
            if s.lowerBound > at { out.append(at...min(s.lowerBound - 1, last)) }
            at = max(at, s.upperBound + 1)
        }
        if at <= last { out.append(at...last) }
        return out
    }
}
