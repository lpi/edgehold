"""Which sample is which, and when was it measured? From the band's jittery time stamps to sample numbers with the lost ones counted.

THE SAME ALGORITHM IS IN SWIFT: ios/EdgeholdCore/Sources/EdgeholdCore/Timeline.swift. Both must give the same numbers to the last bit, because both programs must write
the same file from the same stream (bandtool/vectors/same_file.json). So: plain loops in a fixed order, only + - * / and floor on doubles, no numpy. Change both or neither.

The idea. Sample number k is measured at a + P k. A stamp may be early or late by a good part of a period and says nothing by itself. A lost sample moves ALL later stamps
by a whole period, and they stay there. So the sequence of numbers is sought that fits the stamps best, where every loss costs LOSS once and numbers never go back: a false
loss would have to be paid for by every later sample. A decision is final only when LAG_BATCHES more messages (and LAG_SAMPLES samples) have been seen.
A missing radio message, or a message shorter than usual, makes a loss at that place likely (LOSS_HINT). The stamps still decide whether anything is gone, and how much:
the missing message may have been about the battery.

What it cannot tell: exactly which of a few neighbouring samples was lost, a loss in the last moment before the end, and samples lost evenly from the first second on, if
nothing but the stamps shows it and the jitter hides the steps. Then a longer period without a loss explains the stamps as well, and the measured rate is lower instead.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import floor

LOSS, LOSS_HINT = 7.0, 1.0  # price of one loss, as a log likelihood; the second where something else than the stamps speaks for it
LAG_BATCHES, LAG_SAMPLES = 12, 100
WINDOW, GLANCE = 1000, 300  # samples for the first look at the period, and for the rough search in it
FINALISTS = 10  # periods that go from the rough search into the whole window
MEMORY = 2000.0  # samples over which the line is fitted
PLAIN = 1.6  # stamps may scatter so many times more round the plain count than they do from one to the next. Losses at random move them much further
KEEP = 12  # numberings followed at the same time
PAUSE = 1e9  # ns: after a longer silence the line starts anew, since the band may start sampling at another instant
RUBBISH, SPREAD = 1 << 62, 60_000_000_000  # ns: no stamp is so large, no message so long
FIRST, LAST = -37, 12  # periods tried, in steps of 0.4 % of a rough guess, which losses make too long


@dataclass
class Placed:
    """One message with a number and a time for each of its samples."""
    tag: object
    epoch: int  # 0, 1, 2 ...: rises when the band's clock starts over
    index: list
    t_ns: list  # fitted, whole nanoseconds on the band's clock
    late_ns: list  # stamp minus fitted time; one entry when the message has one stamp
    period_ns: float
    after_pause: bool


def impossible(stamps):
    return min(stamps) < 0 or max(stamps) > RUBBISH or max(stamps) - min(stamps) > SPREAD


def rough(x):
    return floor(x + 0.5)


def pain(r):
    """Cost of a stamp r standard deviations off: square near the line, straight further out, so that a few very late stamps do not decide."""
    if r < 0:
        r = -r
    return r * r / 2 if r < 2 else 2 * r - 2


class Line:
    """Time against number, older samples counting less and less."""

    def __init__(self, a, p):
        self.n = self.mk = self.mx = self.skk = self.skx = 0.0
        self.a, self.p = a, p

    def add(self, k, x, weight):
        g = 1 - weight / MEMORY
        if g < 0.5:
            g = 0.5
        r = x - (self.a + self.p * k)
        if r > self.p:  # one stamp far off must not bend the line
            x = self.a + self.p * k + self.p
        elif r < -self.p:
            x = self.a + self.p * k - self.p
        self.n = self.n * g + 1
        dk, dx = k - self.mk, x - self.mx
        self.mk += dk / self.n
        self.mx += dx / self.n
        self.skk = self.skk * g + dk * (k - self.mk)
        self.skx = self.skx * g + dk * (x - self.mx)

    def solve(self):
        if self.skk > 0:
            p = self.skx / self.skk
            if p > 0.5 * self.p and p < 2 * self.p and p > 1e5:  # anything else is rubbish in the stamps
                self.p = p
        self.a = self.mx - self.p * self.mk


class Timeline:
    """add() messages in the order of arrival, finish() at the end. Both return the messages that are settled. A message is (tag, stamps in ns, radio messages missing just
    before it). All stamps equal: the band stamps messages, and the stamp is taken as the time of the last sample. hurry() settles what can be settled now."""

    def __init__(self):
        self.epoch, self.last, self.offset = 0, None, 0
        self.usual = 0  # samples in most messages
        self.period = None  # once known, kept for short stretches after a pause
        self.lost = self.losses = self.longest = 0  # samples, places, longest place in samples
        self.pause_ns = self.pauses = 0
        self.rubbish = 0  # messages with impossible stamps
        self._end = None  # (number, fitted ns) of the last settled sample of this epoch
        self._clear(False)

    def _clear(self, after_pause):
        self.wait = []  # messages: (tag, stamps, how many observations)
        self.obs = []  # (x, samples since the one before, price of a loss)
        self.layers = []  # per observation: [(number, cost, place in the layer before)]
        self.tip = []  # the last settled observation, as a layer
        self.zero, self.line, self.sigma, self.fresh, self.seen = None, None, 0.0, True, 0
        self.scale = 1.0  # how many stamps make one independent piece of evidence
        self.used = 0  # observations that are in the line already
        self.after_pause = after_pause

    # input
    def add(self, tag, stamps, missing=0):
        out = []
        if not stamps:
            return out
        if impossible(stamps):
            self.rubbish += 1
            return out
        one = len(stamps) > 1 and stamps[0] == stamps[-1]
        length = len(stamps) * (self.period or 4e7) if one else 0.0  # the stamp is that of the last sample; 25 Hz until the rate is known
        if self.last is not None and stamps[-1] < self.last - PAUSE:
            out += self.finish()
            self.epoch, self.offset, self._end = self.epoch + 1, 0, None
            self._clear(False)
        elif self.last is not None and stamps[0] - self.last > PAUSE + length:
            out += self.finish()
            self._clear(True)
        self.last = stamps[-1]
        if self.zero is None:
            self.zero = stamps[0]
        first = len(self.obs)
        self._observe(stamps, missing)
        self.wait.append((tag, stamps, len(self.obs) - first, missing))
        self.seen += len(stamps)
        if self.line is None:
            if self.seen >= WINDOW and len(self.wait) >= LAG_BATCHES:
                self._begin()
                return out + self._settle(False)
            return out
        for j in range(first, len(self.obs)):
            self._step(j)
        return out + self._settle(False)

    def _observe(self, stamps, missing):
        short = len(stamps) < self.usual
        price = LOSS_HINT if short else LOSS
        if len(stamps) > 1 and stamps[0] == stamps[-1]:
            self.obs.append((float(stamps[-1] - self.zero), len(stamps), LOSS_HINT if missing or short else LOSS))
        else:
            for i, s in enumerate(stamps):
                self.obs.append((float(s - self.zero), 1, LOSS_HINT if missing and i == 0 else price))

    def finish(self):
        """The end, or a long silence: settles everything."""
        if self.wait and self.line is None:
            self._begin()
        return self._settle(True)

    def hurry(self):
        """Settles everything now if the period is known already; add() goes on afterwards. For closing a file in the middle of a stream."""
        return self._settle(True)

    # the search
    def _next(self, layer, x, n, price, a, p):
        sigma = self.sigma
        price *= self.scale
        m = rough((x - a) / p)
        if not layer:
            return [(k, pain((x - a - p * k) / sigma), 0) for k in range(m - 2, m + 3)]
        low, ks = layer[0][0] + n, [s[0] + n for s in layer]
        for k in range(m - 2, m + 3):
            if k > low and k not in ks:
                ks.append(k)
        ks.sort()
        out, i, best, at = [], 0, None, 0
        for k in ks:
            while i < len(layer) and layer[i][0] + n < k:
                if best is None or layer[i][1] < best:
                    best, at = layer[i][1], i
                i += 1
            c, b = None, 0
            if i < len(layer) and layer[i][0] + n == k:
                c, b = layer[i][1], i
            if best is not None and (c is None or best + price < c):
                c, b = best + price, at
            out.append((k, c + pain((x - a - p * k) / sigma), b))
        if len(out) > KEEP:
            limit = sorted(s[1] for s in out)[KEEP - 1]
            out = [s for s in out if s[1] <= limit][:KEEP]
        return out

    def _spread(self, which, p):
        """Standard deviation of a stamp, from the steps that lead to these observations."""
        o = self.obs
        d = sorted(abs(o[i][0] - o[i - 1][0] - o[i][1] * p) for i in which)
        return d[len(d) // 2] * 1.05 if d else 0.0  # median to deviation is 1.483, and two stamps make one step

    def _run(self, a, p, many, limit=None):
        """The best numbering of the first `many` observations for one line: (cost, numbers), or None when it gets dearer than `limit`."""
        layers, layer = [], []
        for x, n, price in self.obs[:many]:
            layer = self._next(layer, x, n, price, a, p)
            layers.append(layer)
            if limit is not None and min(s[1] for s in layer) >= limit:
                return None
        i = self._cheapest(layer)
        cost, ks = layer[i][1], [0] * len(layers)
        for j in range(len(layers) - 1, -1, -1):
            ks[j], i = layers[j][i][0], layers[j][i][2]
        return cost, ks

    @staticmethod
    def _cheapest(layer):
        i = 0
        for j in range(1, len(layer)):
            if layer[j][1] < layer[i][1]:
                i = j
        return i

    def _fit(self, ks, a, p, rigid):
        """Line through the first observations, which have these numbers. rigid: keep the period."""
        l = Line(a, p)
        for (x, _, _), k in zip(self.obs, ks):
            l.add(float(k), x, 0.0)
        if rigid:
            l.skk = l.skx = 0.0
        l.solve()
        return l

    def _begin(self):
        """Finds period and phase from the messages waiting."""
        sizes = sorted(len(w[1]) for w in self.wait)
        self.usual = sizes[len(sizes) // 2]
        self.obs = []
        for w in self.wait:  # again, now that the usual size is known
            self._observe(w[1], w[3])
        o = self.obs
        count, total = [], 0
        for x, n, _ in o:
            total += n
            count.append(total)
        known = self.period is not None and self.seen < WINDOW
        guess = self.period or 1e7
        each = sorted(w[2] for w in self.wait)[len(self.wait) // 2]
        m = min(max(10, each) if each > 1 else 1, (len(o) + 1) // 2)
        if len(o) > m and not known:  # steps over m observations; below their middle they are mostly free of losses
            s = sorted((o[i + m][0] - o[i][0]) / (count[i + m] - count[i]) for i in range(len(o) - m))
            if s[len(s) * 7 // 20] > 1e5:  # 0.1 ms: faster than any sensor meant here
                guess = s[len(s) * 7 // 20]
        first, at = set(), 0  # observations that begin a message
        for w in self.wait:
            first.add(at)
            at += w[2]
        inside = self._spread([i for i in range(1, len(o)) if i not in first], guess)
        across = self._spread([i for i in range(1, len(o)) if i in first], guess)
        self.sigma = min(max(inside, across, 0.05 * guess), 0.5 * guess)
        # Stamps that are late together, message by message, are one piece of evidence and not `each`.
        alike = 1 - inside * inside / (across * across) if across > inside and across > 0.05 * guess else 0.0
        self.scale = 1 + (each - 1) * alike if alike > 0.25 else 1.0
        rigid = known or len(o) < 20
        # Nothing lost at all? If the radio gives no sign of a loss and this explains the stamps about as well as their own scatter allows, look no further.
        slope = (o[-1][0] - o[0][0]) / (count[-1] - count[0]) if not rigid else guess
        slope = slope if slope > 1e5 else guess
        whole = self._fit(count, o[0][0] - slope * count[0], slope, rigid)
        off = sorted(abs(x - whole.a - whole.p * k) for (x, _, _), k in zip(o, count))
        if off[len(off) // 2] * 1.483 <= PLAIN * self.sigma and not any(w[3] > 0 or len(w[1]) < self.usual for w in self.wait[:-1]):
            return self._start(whole)
        glance = 0
        while glance < len(o) and (glance < 8 or count[glance] <= GLANCE):
            glance += 1
        found = []
        for p in [guess] if rigid else [guess * (1 + 0.004 * c) for c in range(FIRST, LAST + 1)]:
            best = None
            for q in range(4):
                a = o[0][0] + p * 0.25 * q
                r = self._run(a, p, glance, best and best[0])
                if r and (best is None or r[0] < best[0]):
                    best = (r[0], a, p)
            found.append(best)
        found.sort()
        best = None
        lines = [whole]
        for _, a, p in found[:FINALISTS]:
            line, many = self._fit(self._run(a, p, glance)[1], a, p, rigid), glance
            while many * 3 // 2 < len(o):  # step by step into the whole window: a line good for 300 samples may be a period off after 1000
                many = many * 3 // 2
                line = self._fit(self._run(line.a, line.p, many)[1], line.a, line.p, rigid)
            lines.append(line)
        for line in lines:
            last, cost = None, None
            for _ in range(8):  # numbers from line, line from numbers, until nothing changes
                r = self._run(line.a, line.p, len(o), best and 1.5 * best[0] + 50)
                if r is None:  # hopeless
                    cost = None
                    break
                cost, ks = r
                if ks == last:
                    break
                last, line = ks, self._fit(ks, line.a, line.p, rigid)
            if cost is not None and (best is None or cost < best[0]):
                best = (cost, line)
        self._start(best[1])

    def _start(self, line):
        self.line, self.used = line, len(self.obs)
        for j in range(len(self.obs)):
            self._step(j)

    def _step(self, j):
        x, n, price = self.obs[j]
        self.layers.append(self._next(self.layers[-1] if self.layers else self.tip, x, n, price, self.line.a, self.line.p))

    # decisions
    def _settle(self, everything):
        out = []
        if self.line is None:
            return out
        while self.wait:
            if not everything and (len(self.wait) <= LAG_BATCHES or sum(len(w[1]) for w in self.wait) - len(self.wait[0][1]) < LAG_SAMPLES):
                break
            now = self.wait if everything else self.wait[:1]
            upto = sum(w[2] for w in now)  # observations to settle
            ks, at = self._trace(upto), 0
            for w in now:
                out.append(self._place(w, ks[at:at + w[2]], self.obs[at:at + w[2]]))
                at += w[2]
            self.wait, self.obs, self.layers = self.wait[len(now):], self.obs[upto:], self.layers[upto:]
            self.tip = [(ks[-1], 0.0, 0)]
        return out

    def _trace(self, upto):
        """Numbers of the first `upto` observations on the best path. Paths that disagree with it end here."""
        top = len(self.layers) - 1
        i = self._cheapest(self.layers[top])
        way = [0] * (top + 1)
        for j in range(top, -1, -1):
            way[j] = i
            i = self.layers[j][i][2]
        ks = [self.layers[j][way[j]][0] for j in range(upto)]
        # which of the others come from the same settled sample?
        alive = {way[upto - 1]}
        for j in range(upto, top + 1):
            kept, new = [], {}
            for q, (k, c, b) in enumerate(self.layers[j]):
                if b in alive:
                    new[q] = len(kept)
                    kept.append((k, c, b))
            if len(kept) == len(self.layers[j]):  # nothing dropped here, and later layers only point to this one
                break
            self.layers[j] = kept
            if j + 1 <= top:
                self.layers[j + 1] = [(k, c, new.get(b, -1)) for k, c, b in self.layers[j + 1]]
            alive = set(range(len(kept)))
        return ks

    def _place(self, w, ks, obs):
        tag, stamps, many, _ = w
        line = self.line
        n = len(stamps)
        numbers = ks if many == n else [ks[0] - (n - 1 - i) for i in range(n)]
        if self.used > 0:
            self.used -= many
        else:
            for k, (x, m, _) in zip(ks, obs):
                line.add(float(k), x, float(m))
            line.solve()
        self.period = line.p
        t = [self.zero + rough(line.a + line.p * k) for k in numbers]
        if self.fresh:  # the first message of a stretch: join it to what came before
            self.fresh = False
            if self._end is None:
                self.offset = -numbers[0]
            else:
                gap = rough((t[0] - self._end[1]) / line.p)
                self.offset = self._end[0] + max(1, gap) - numbers[0]
                self.pauses += 1
                self.pause_ns += t[0] - self._end[1]
        index = [k + self.offset for k in numbers]
        pause, self.after_pause = self.after_pause, False
        before = self._end[0] if self._end else index[0] - 1
        for i in range(n):
            hole = index[i] - before - 1
            before = index[i]
            if hole > 0 and not (pause and i == 0):
                self.lost += hole
                self.losses += 1
                self.longest = max(self.longest, hole)
        self._end = (index[-1], t[-1])
        late = [s - x for s, x in zip(stamps, t)] if many == n else [stamps[-1] - t[-1]]
        return Placed(tag, self.epoch, index, t, late, line.p, pause)

