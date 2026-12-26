import Foundation

/// Which sample is which, and when was it measured? From the band's jittery time stamps to sample numbers with the lost ones counted.
///
/// THE SAME ALGORITHM IS IN PYTHON: bandtool/bandtool/timeline.py, which also explains it. Both must give the same numbers to the last bit, because both programs must write
/// the same file from the same stream (bandtool/vectors/same_file.json). So: the same loops in the same order, only + - * / and floor. Change both or neither.
struct Timeline {
    static let loss = 7.0, lossHint = 1.0       // price of one loss; the second where something else than the stamps speaks for it
    static let lagBatches = 12, lagSamples = 100  // a decision is final when so much more has been seen
    static let window = 1000, glance = 300, finalists = 10, memory = 2000.0, keep = 12, plain = 1.6, pause: Int64 = 1_000_000_000

    /// One message with a number and a time for each of its samples.
    struct Placed {
        var tag: Int, epoch: UInt32
        var index: [Int], tNs: [Int64]  // fitted time on the band's clock
        var lateNs: [Int64]             // stamp minus fitted time; one entry when the message has one stamp
        var periodNs: Double, afterPause: Bool
    }

    private struct State { var k: Int, cost: Double, from: Int }
    private struct Seen { var x: Double, n: Int, price: Double }
    private struct Waiting { var tag: Int, stamps: [Int64], many: Int, missing: Int }

    private struct Line {
        var a: Double, p: Double, n = 0.0, mk = 0.0, mx = 0.0, skk = 0.0, skx = 0.0
        init(_ a: Double, _ p: Double) { self.a = a; self.p = p }
        mutating func add(_ k: Double, _ x0: Double, _ weight: Double) {
            var g = 1 - weight / Timeline.memory, x = x0
            if g < 0.5 { g = 0.5 }
            let r = x - (a + p * k)
            if r > p { x = a + p * k + p } else if r < -p { x = a + p * k - p }  // one stamp far off must not bend the line
            n = n * g + 1
            let dk = k - mk, dx = x - mx
            mk += dk / n
            mx += dx / n
            skk = skk * g + dk * (k - mk)
            skx = skx * g + dk * (x - mx)
        }
        mutating func solve() {
            if skk > 0 {
                let q = skx / skk
                if q > 0.5 * p && q < 2 * p && q > 1e5 { p = q }
            }
            a = mx - p * mk
        }
    }

    private(set) var period: Double?
    private(set) var lost = 0, losses = 0, longest = 0, pauses = 0, rubbish = 0, pauseNs: Int64 = 0
    private var epoch: UInt32 = 0, last: Int64?, offset = 0, usual = 0, end: (index: Int, tNs: Int64)?
    private var wait: [Waiting] = [], obs: [Seen] = [], layers: [[State]] = [], tip: [State] = []
    private var zero: Int64?, line: Line?, sigma = 0.0, scale = 1.0, fresh = true, seen = 0, used = 0, afterPause = false

    private mutating func clear(_ after: Bool) {
        wait = []; obs = []; layers = []; tip = []; zero = nil; line = nil; sigma = 0; scale = 1; fresh = true; seen = 0; used = 0; afterPause = after
    }

    private static func rough(_ x: Double) -> Int { Int((x + 0.5).rounded(.down)) }
    private static func pain(_ v: Double) -> Double { let r = v < 0 ? -v : v; return r < 2 ? r * r / 2 : 2 * r - 2 }
    private static func oneStamp(_ s: [Int64]) -> Bool { s.count > 1 && s.first! == s.last! }

    /// Messages in the order of arrival. Returns those that are settled. `missing`: radio messages missing just before it.
    mutating func add(_ tag: Int, _ stamps: [Int64], missing: Int) -> [Placed] {
        guard let s0 = stamps.first, let s1 = stamps.last else { return [] }
        var out: [Placed] = []
        let low = stamps.min()!, high = stamps.max()!
        if low < 0 || high > 1 << 62 || high - low > 60_000_000_000 { rubbish += 1; return out }
        let length = Timeline.oneStamp(stamps) ? Double(stamps.count) * (period ?? 4e7) : 0
        if let l = last {
            if s1 < l - Timeline.pause {
                out += finish()
                epoch &+= 1; offset = 0; end = nil
                clear(false)
            } else if Double(s0 - l) > Double(Timeline.pause) + length {
                out += finish()
                clear(true)
            }
        }
        last = s1
        if zero == nil { zero = s0 }
        let first = obs.count
        observe(stamps, missing)
        wait.append(Waiting(tag: tag, stamps: stamps, many: obs.count - first, missing: missing))
        seen += stamps.count
        if line == nil {
            if seen >= Timeline.window && wait.count >= Timeline.lagBatches { begin(); return out + settle(false) }
            return out
        }
        for j in first..<obs.count { step(j) }
        return out + settle(false)
    }

    /// The end, or a long silence: settles everything.
    mutating func finish() -> [Placed] {
        if !wait.isEmpty && line == nil { begin() }
        return settle(true)
    }

    /// Settles everything now if the period is known already; `add` goes on afterwards. For closing a file in the middle of a stream.
    mutating func hurry() -> [Placed] { settle(true) }

    private mutating func observe(_ stamps: [Int64], _ missing: Int) {
        let short = stamps.count < usual
        if Timeline.oneStamp(stamps) {
            obs.append(Seen(x: Double(stamps.last! - zero!), n: stamps.count, price: missing > 0 || short ? Timeline.lossHint : Timeline.loss))
        } else {
            for (i, s) in stamps.enumerated() { obs.append(Seen(x: Double(s - zero!), n: 1, price: short || (missing > 0 && i == 0) ? Timeline.lossHint : Timeline.loss)) }
        }
    }

    // MARK: the search

    private func next(_ layer: [State], _ o: Seen, _ a: Double, _ p: Double) -> [State] {
        let price = o.price * scale, x = o.x, n = o.n, m = Timeline.rough((x - a) / p)
        if layer.isEmpty { return (m - 2...m + 2).map { State(k: $0, cost: Timeline.pain((x - a - p * Double($0)) / sigma), from: 0) } }
        let low = layer[0].k + n
        var ks = layer.map { $0.k + n }
        for k in m - 2...m + 2 where k > low && !ks.contains(k) { ks.append(k) }
        ks.sort()
        var out: [State] = [], i = 0, best: Double?, at = 0
        out.reserveCapacity(ks.count)
        for k in ks {
            while i < layer.count && layer[i].k + n < k {
                if best == nil || layer[i].cost < best! { best = layer[i].cost; at = i }
                i += 1
            }
            var c: Double?, b = 0
            if i < layer.count && layer[i].k + n == k { c = layer[i].cost; b = i }
            if let q = best, c == nil || q + price < c! { c = q + price; b = at }
            out.append(State(k: k, cost: c! + Timeline.pain((x - a - p * Double(k)) / sigma), from: b))
        }
        if out.count > Timeline.keep {
            let limit = out.map(\.cost).sorted()[Timeline.keep - 1]
            out = Array(out.filter { $0.cost <= limit }.prefix(Timeline.keep))
        }
        return out
    }

    private static func cheapest(_ l: [State]) -> Int {
        var i = 0
        for j in l.indices.dropFirst() where l[j].cost < l[i].cost { i = j }
        return i
    }

    private func spread(_ which: [Int], _ p: Double) -> Double {
        let d = which.map { abs(obs[$0].x - obs[$0 - 1].x - Double(obs[$0].n) * p) }.sorted()
        return d.isEmpty ? 0 : d[d.count / 2] * 1.05
    }

    private func run(_ a: Double, _ p: Double, _ many: Int, _ limit: Double? = nil) -> (cost: Double, ks: [Int])? {
        var all: [[State]] = [], layer: [State] = []
        all.reserveCapacity(many)
        for o in obs.prefix(many) {
            layer = next(layer, o, a, p)
            all.append(layer)
            if let q = limit, layer.map(\.cost).min()! >= q { return nil }
        }
        var i = Timeline.cheapest(layer), ks = [Int](repeating: 0, count: all.count)
        let cost = layer[i].cost
        for j in all.indices.reversed() { ks[j] = all[j][i].k; i = all[j][i].from }
        return (cost, ks)
    }

    private func fit(_ ks: [Int], _ a: Double, _ p: Double, _ rigid: Bool) -> Line {
        var l = Line(a, p)
        for (o, k) in zip(obs, ks) { l.add(Double(k), o.x, 0) }
        if rigid { l.skk = 0; l.skx = 0 }
        l.solve()
        return l
    }

    /// Finds period and phase from the messages waiting.
    private mutating func begin() {
        let sizes = wait.map(\.stamps.count).sorted()
        usual = sizes[sizes.count / 2]
        obs = []
        for w in wait { observe(w.stamps, w.missing) }  // again, now that the usual size is known
        var count: [Int] = [], total = 0
        for o in obs { total += o.n; count.append(total) }
        let known = period != nil && seen < Timeline.window
        var guess = period ?? 1e7
        let each = wait.map(\.many).sorted()[wait.count / 2], m = min(each > 1 ? max(10, each) : 1, (obs.count + 1) / 2)
        if obs.count > m && !known {
            let s = (0..<obs.count - m).map { (obs[$0 + m].x - obs[$0].x) / Double(count[$0 + m] - count[$0]) }.sorted(), v = s[s.count * 7 / 20]
            if v > 1e5 { guess = v }
        }
        var starts = Set<Int>(), at = 0
        for w in wait { starts.insert(at); at += w.many }
        let rest = Array(1..<max(1, obs.count)), inside = spread(rest.filter { !starts.contains($0) }, guess), across = spread(rest.filter { starts.contains($0) }, guess)
        sigma = min(max(max(inside, across), 0.05 * guess), 0.5 * guess)
        let alike = across > inside && across > 0.05 * guess ? 1 - inside * inside / (across * across) : 0
        scale = alike > 0.25 ? 1 + Double(each - 1) * alike : 1
        let rigid = known || obs.count < 20
        // Nothing lost at all? If the radio gives no sign of a loss and this explains the stamps about as well as their own scatter allows, look no further.
        var slope = rigid ? guess : (obs.last!.x - obs[0].x) / Double(count.last! - count[0])
        slope = slope > 1e5 ? slope : guess
        let whole = fit(count, obs[0].x - slope * Double(count[0]), slope, rigid), off = zip(obs, count).map { abs($0.x - whole.a - whole.p * Double($1)) }.sorted()
        if off[off.count / 2] * 1.483 <= Timeline.plain * sigma && !wait.dropLast().contains(where: { $0.missing > 0 || $0.stamps.count < usual }) { return start(whole) }
        var look = 0
        while look < obs.count && (look < 8 || count[look] <= Timeline.glance) { look += 1 }
        var found: [(cost: Double, a: Double, p: Double)] = []
        for p in rigid ? [guess] : (-37...12).map({ guess * (1 + 0.004 * Double($0)) }) {
            var best: (cost: Double, a: Double, p: Double)?
            for q in 0..<4 {
                let a = obs[0].x + p * 0.25 * Double(q)
                if let r = run(a, p, look, best?.cost), best == nil || r.cost < best!.cost { best = (r.cost, a, p) }
            }
            found.append(best!)
        }
        found.sort { ($0.cost, $0.a, $0.p) < ($1.cost, $1.a, $1.p) }
        var best: (cost: Double, line: Line)?
        var lines = [whole]
        for f in found.prefix(Timeline.finalists) {
            var l = fit(run(f.a, f.p, look)!.ks, f.a, f.p, rigid), many = look
            while many * 3 / 2 < obs.count {  // step by step into the whole window: a line good for 300 samples may be a period off after 1000
                many = many * 3 / 2
                l = fit(run(l.a, l.p, many)!.ks, l.a, l.p, rigid)
            }
            lines.append(l)
        }
        for first in lines {
            var l = first, was: [Int]?, cost: Double?
            for _ in 0..<8 {  // numbers from line, line from numbers, until nothing changes
                let r = run(l.a, l.p, obs.count, best.map { 1.5 * $0.cost + 50 })
                cost = r?.cost
                guard let r, r.ks != was else { break }  // hopeless, or settled
                was = r.ks; l = fit(r.ks, l.a, l.p, rigid)
            }
            if let c = cost, best == nil || c < best!.cost { best = (c, l) }
        }
        start(best!.line)
    }

    private mutating func start(_ l: Line) {
        line = l; used = obs.count
        for j in obs.indices { step(j) }
    }

    private mutating func step(_ j: Int) { layers.append(next(layers.last ?? tip, obs[j], line!.a, line!.p)) }

    // MARK: decisions

    private mutating func settle(_ everything: Bool) -> [Placed] {
        var out: [Placed] = []
        guard line != nil else { return out }
        while !wait.isEmpty {
            if !everything && (wait.count <= Timeline.lagBatches || wait.dropFirst().reduce(0, { $0 + $1.stamps.count }) < Timeline.lagSamples) { break }
            let now = everything ? wait : [wait[0]], upto = now.reduce(0) { $0 + $1.many }, ks = trace(upto)
            var at = 0
            for w in now { out.append(place(w, Array(ks[at..<at + w.many]), Array(obs[at..<at + w.many]))); at += w.many }
            wait.removeFirst(now.count); obs.removeFirst(upto); layers.removeFirst(upto)
            tip = [State(k: ks.last!, cost: 0, from: 0)]
        }
        return out
    }

    /// Numbers of the first observations on the best path. Paths that disagree with it end here.
    private mutating func trace(_ upto: Int) -> [Int] {
        let top = layers.count - 1
        var i = Timeline.cheapest(layers[top]), way = [Int](repeating: 0, count: top + 1)
        for j in stride(from: top, through: 0, by: -1) { way[j] = i; i = layers[j][i].from }
        let ks = (0..<upto).map { layers[$0][way[$0]].k }
        var alive: Set<Int> = [way[upto - 1]], j = upto
        while j <= top {
            var kept: [State] = [], new: [Int: Int] = [:]
            for (q, s) in layers[j].enumerated() where alive.contains(s.from) { new[q] = kept.count; kept.append(s) }
            if kept.count == layers[j].count { break }
            layers[j] = kept
            if j + 1 <= top { for q in layers[j + 1].indices { layers[j + 1][q].from = new[layers[j + 1][q].from] ?? -1 } }
            alive = Set(kept.indices)
            j += 1
        }
        return ks
    }

    private mutating func place(_ w: Waiting, _ ks: [Int], _ seen: [Seen]) -> Placed {
        let n = w.stamps.count, each = w.many == n, numbers = each ? ks : (0..<n).map { ks[0] - (n - 1 - $0) }
        if used > 0 { used -= w.many } else {
            for (k, o) in zip(ks, seen) { line!.add(Double(k), o.x, Double(o.n)) }
            line!.solve()
        }
        let l = line!
        period = l.p
        let t = numbers.map { zero! + Int64(Timeline.rough(l.a + l.p * Double($0))) }
        if fresh {  // the first message of a stretch: join it to what came before
            fresh = false
            if let e = end {
                offset = e.index + max(1, Timeline.rough(Double(t[0] - e.tNs) / l.p)) - numbers[0]
                pauses += 1; pauseNs += t[0] - e.tNs
            } else { offset = -numbers[0] }
        }
        let index = numbers.map { $0 + offset }, pause = afterPause
        afterPause = false
        var before = end?.index ?? index[0] - 1
        for i in 0..<n {
            let hole = index[i] - before - 1
            before = index[i]
            if hole > 0 && !(pause && i == 0) { lost += hole; losses += 1; longest = max(longest, hole) }
        }
        end = (index[n - 1], t[n - 1])
        return Placed(tag: w.tag, epoch: epoch, index: index, tNs: t, lateNs: each ? zip(w.stamps, t).map { $0 - $1 } : [w.stamps[n - 1] - t[n - 1]], periodNs: l.p, afterPause: pause)
    }
}
