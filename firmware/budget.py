#!/usr/bin/env python3
"""Bytes, link time and battery of one boot. Each number says where it comes from: D datasheet or standard, C computed from D, M measured on this PC, G guess.
Nothing has been measured on a device. SPDX-License-Identifier: Apache-2.0"""
FRAME, N, PER_SECTOR, SECTORS = 180, 13, 22, 504
CELL = 350  # mAh, the cell in docs/buying.md
print("| Rate | Frames/s (C) | Stored and sent, B/s (C) | Flash lasts without a phone (C) | Catch up after 20 min away at 3 / 8 / 20 kB/s (C; link speeds G) | Sector erases per 8 h (C) |")
print("|---|---|---|---|---|---|")
for hz in (52, 104, 208, 416):
    f = hz / N
    b, ring = f * FRAME, SECTORS * PER_SECTOR / f
    away = min(1200, ring) * b
    t = [away / ((v - b) * 13 / 15) / 60 if v > b else 1e9 for v in (3000, 8000, 20000)]  # live frames first, stored ones in what is left
    catch = " / ".join("never" if m > 1e6 else f"{m / 60:.1f} h" if m > 90 else f"{m:.0f} min" for m in t)
    print(f"| {hz} Hz | {f:.0f} | {b:.0f} | {ring / 60:.0f} min | {catch} | {28800 / ring:.0f} |")
print("\nStored frames pause 2 s in every 15 s, which is included. If the flash holds less than 20 min, only what it holds is counted.\n")
print("| Current, mA | 104 Hz | 416 Hz | Basis |")
print("|---|---|---|---|")
rows = [("Sensor, both parts, high performance", lambda f: 0.90, "D: datasheet table 4, typical, stated at 1.6 kHz"),
        ("Radio data, +8 dBm", lambda f: f * (FRAME + 21) * 8 / 1e6 * 16.4 + f * 2 * 80e-6 * 6.26, "C from D: 16.40 mA sending, 6.26 mA receiving, no repeats"),
        ("Radio beats and empty connection events", lambda f: 0.15, "G"),
        ("Flash writing and erasing", lambda f: f * 1.7 * 2.5e-3 * 2.5 + 0.008 * 2.5 * f / PER_SECTOR, "C from D: typical times and currents"),
        ("Flash interface switched on", lambda f: 0.6, "G: may be much of the total, measure it first"),
        ("Processor", lambda f: 0.1 + 0.01 * f, "G"),
        ("Board: regulator, divider, LED", lambda f: 0.1, "G")]
tot, guess = [0, 0], [0, 0]
for name, fn, why in rows:
    v = [fn(104 / N), fn(416 / N)]
    tot = [a + x for a, x in zip(tot, v)]
    guess = [a + x * why.startswith("G") for a, x in zip(guess, v)]
    print(f"| {name} | {v[0]:.2f} | {v[1]:.2f} | {why} |")
print(f"| **Sum** | **{tot[0]:.1f}** | **{tot[1]:.1f}** | {guess[0] / tot[0]:.0%} and {guess[1] / tot[1]:.0%} of it guessed |")
print(f"| Hours from {CELL} mAh at 60 % (cold, ageing: G) | {CELL * .6 / tot[0]:.0f} | {CELL * .6 / tot[1]:.0f} | |")
