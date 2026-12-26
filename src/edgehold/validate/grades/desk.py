"""How to see on a desk whether a sensor smooths its signal before it thins it out. No ski, no second sensor, no known vibration.

    python -m edgehold.validate.grades.desk          about a minute; SIMULATED drops only, nobody has done this with a real band

The idea. A band that is dropped a finger's width and comes to rest has the same speed before and after: none. So its acceleration, with gravity taken off, adds up to zero over fall and
landing. Low-passing or averaging keeps that sum. Picking every k-th sample does not: the landing lasts about as long as one step of the clock, is hit or missed, and the band seems to end up moving.
What folds down to zero here is the shaking at the sending rate and its multiples. On a ski the same folding tips our edge angle, so the test measures the harm itself.

    leftover = 2 |sum of (a - g)| / sum of |a - g|      0: nothing folded. About 1: the landing was missed altogether

Surface: folded newspaper if the band sends 100 a second, folded towel if it sends 50. The landing must last about one step of the clock or less, or nothing folds even without a filter.

The fall is slow, so a smoothing sensor sees it as well as any other, and the number cannot become small only because the drop was too soft for it. It can become large by
itself if the landing is cut off at the end of the range, as on bare wood. Then something is missing from every landing, so the band always seems to end up falling. Folding goes
either way. So a sitting counts as "not smoothed" only if some drops end up rising."""
import numpy as np

from ...analysis.filters import lowpass

G = 9.80665
HI = 6400  # Hz, how finely a drop is drawn
SMOOTHS, FOLDS = 0.15, 0.25  # median leftover: at or below the first = smoothed first; at or above the second = not smoothed; between = cannot tell, plan for the worse
DROPS = 20  # drops that count
RISING = 3  # of them must end up rising before "not smoothed" is believed
CUT = 0.6  # a drop with a reading above this share of the range is thrown away: the landing may have been cut off, and then nothing adds up to zero


def drop(rng, height=(0.002, 0.0035), touch=(0.005, 0.012), seconds=1.6, hand=0.015):
    """Specific force along the vertical, m/s^2, HI a second: rest in the hand, fall, landing on something soft for `touch` seconds, a few small bounces, ringing, rest.
    hand: m/s (1 SD), how fast the hand still moves when it lets go; it speeds up over the quarter second before."""
    n = int(seconds * HI)
    a, k = np.zeros(n), int(rng.uniform(.55, .65) * HI)
    v, back, push = np.sqrt(2 * G * rng.uniform(*height)), rng.uniform(.05, .4), rng.normal(0, hand)
    a[k - HI // 4:k] = push * 4
    T = rng.uniform(*touch)
    fall = int(v / G * HI)
    a[k:k + fall] = -G
    k += fall
    v = G * fall / HI - push
    while v > 0.01:
        m = max(4, int(T * HI))
        up = back * v
        p = np.sin(np.pi * (np.arange(m) + .5) / m) ** rng.uniform(.8, 1.6)
        a[k:k + m] += p / p.sum() * (v + up) * HI
        k += m
        f = int(2 * up / G * HI)
        a[k:k + f] -= G
        v = G * f / HI - up  # so that every bounce adds up as well
        k += f
    if v > 0:
        a[k:k + 40] += v * HI / 40
    t = np.arange(n) / HI
    for _ in range(3):  # strap and table ring; position and speed end where they began
        w = 2 * np.pi * np.exp(rng.uniform(np.log(60), np.log(600)))
        u = np.maximum(t - k / HI, 0)
        s = np.exp(-rng.uniform(.03, .1) * w * u) * np.sin(w * u) * (1 - np.exp(-u / .002)) ** 3 / w**2
        a += np.gradient(np.gradient(s, 1 / HI), 1 / HI) * rng.uniform(0, 8)
    return a + G


CHAINS = {  # what a band may do between the chip and the radio: (chip's own bandwidth, chip rate, how it gets to the sending rate, smooths?). Bandwidth below 1: share of the sending rate
    "picks every 4th of a 400 Hz chip": (180, 400, "pick", False), "picks every 8th of an 800 Hz chip": (350, 800, "pick", False), "chip at the sending rate, filter left wide": (150, 0, "pick", False),
    "mean of the chip's samples": (180, 400, "mean", True), "sharp low pass, then every 4th": (180, 400, "sharp", True), "chip's filter at a quarter of the sending rate": (.25, 0, "pick", True),
    "chip's filter at half the sending rate": (.5, 0, "pick", None),
}


def sensor(a, rate, chain, rng, noise=0.02, range_g=8.0):
    band, chip, how, _ = CHAINS[chain]
    chip, band, step = chip or rate, band * rate if band < 1 else band, range_g * G / 32768
    f = np.fft.rfftfreq(len(a), 1 / HI)
    s = 1j * f / band
    y = np.fft.irfft(np.fft.rfft(np.clip(a, -range_g * G, range_g * G) - G) / (1 + np.sqrt(2) * s + s**2), len(a)) + G  # second order, as chips have it
    at = np.arange(rng.uniform(0, HI / chip), len(y) - 1, HI / chip).astype(int)
    y = y[at] + rng.normal(0, noise, len(at))
    k = int(round(chip / rate))
    y = y[:len(y) // k * k].reshape(-1, k).mean(1) if how == "mean" else lowpass(y, chip, 0.4 * rate)[::k] if how == "sharp" else y[::k]
    return np.round(y / step) * step


def leftover(up, rate, before=0.12, after=0.45, range_g=8.0):
    """Leftover of one drop with its sign (minus: it seems to end up falling), or None if it does not count. up: readings along the vertical, m/s^2, one drop with at least half a second of rest on both sides, no sample missing.
    The band must lie level before and after, on the same face."""
    up = np.asarray(up, float)
    n = int(0.3 * rate)
    rest = np.r_[up[:n], up[-n:]]
    y = up - np.median(rest)
    far = np.flatnonzero(np.abs(y) > max(0.3 * G, 8 * rest.std()))
    if len(far) == 0 or np.abs(up).max() > CUT * range_g * G or abs(np.median(up[:n]) - np.median(up[-n:])) > 0.2:
        return None
    i, j = far[0] - int(before * rate), far[0] + int(after * rate)
    if i < n // 2 or j > len(y) - n // 2:
        return None
    y = up[i:j] - rest.mean()
    y = np.where(np.abs(y) > 4 * rest.std(), y, 0)  # rest does not count: over half a second its noise would add up to more than a good filter leaves
    return float(2 * y.sum() / np.abs(y).sum())


def verdict(values):
    """(word, median leftover) from the drops of one sitting."""
    v = [x for x in values if x is not None]
    if len(v) < DROPS:
        return "too few good drops", None
    m = float(np.median(np.abs(v)))
    if m >= FOLDS:
        return "NOT smoothed first" if sum(x > 0 for x in v) >= RISING * len(v) / DROPS else "landing too hard, use something softer", m
    return "smoothed first" if m <= SMOOTHS else "cannot tell", m


def sitting(rng, chain, rate, range_g=8.0, **kw):
    v, tries = [], 0
    while len(v) < DROPS and tries < 4 * DROPS:
        tries += 1
        q = leftover(sensor(drop(rng, **kw), rate, chain, rng, range_g=range_g), rate, range_g=range_g)
        v += [] if q is None else [q]
    return verdict(v)


CASES = {  # what the person at the desk does, then what goes wrong on the wrong surface
    "100 a second, folded newspaper (landing 5 to 12 ms)": (100, (.005, .012)), "50 a second, folded towel (12 to 25 ms)": (50, (.012, .025)),
    "check: 100 a second, half the layers (3 to 7 ms)": (100, (.003, .007)), "check: 50 a second, half the layers (6 to 14 ms)": (50, (.006, .014)),
    "WRONG: 100 a second on a towel": (100, (.012, .025)), "WRONG: 100 a second on bare wood (1 to 3 ms)": (100, (.001, .003)), "WRONG: 50 a second on bare wood": (50, (.001, .003)),
}


def main(sittings=40):
    rng = np.random.default_rng(0)
    print(f"Median leftover of {DROPS} drops, 5 / 50 / 95 % of {sittings} sittings. At most {SMOOTHS}: smoothed. At least {FOLDS}: not smoothed. SIMULATED")
    for title, (rate, touch) in CASES.items():
        for range_g in (16.0, 8.0):
            print(f"{title}, range {range_g:g} g")
            for c in CHAINS:
                r = [sitting(rng, c, rate, range_g, touch=touch) for _ in range(sittings)]
                m = [q for _, q in r if q is not None]
                words = [w for w, _ in r]
                print(f"    {c:46s} | " + (" / ".join(f"{x:.2f}" for x in np.percentile(m, (5, 50, 95))) if m else "-") + " | " + ", ".join(f"{w} {words.count(w)}" for w in dict.fromkeys(words)), flush=True)


if __name__ == "__main__":
    main()
