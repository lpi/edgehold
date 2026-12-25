"""The tiny shared fixture: 16 s of drawn, linked turns seen by two ideal 104 Hz boot sensors, one of them missing a block.
fixtures/linked_turns.skr is what an estimator may read; fixtures/linked_turns.motion.npz is the truth; review_card.json and run_report.json are examples."""
import pathlib

import numpy as np

from .motion import ideal_imu, linked_turns
from .recording import SkrWriter, stream_head
from .report import Change, Level, Metric, ReviewCard, RunReport, Trace, Turn, to_json

DIR = pathlib.Path(__file__).resolve().parents[2] / "fixtures"
RATE, BLOCK, LOST = 104.0, 13, 60  # block 60 of the right boot never arrives


def record(m, path, place="cuff"):
    """Write an ideal recording of a motion whose sample rate is a multiple of 104 Hz. Host clock = true time; device clocks start elsewhere."""
    step = round(1 / (RATE * (m.t[1] - m.t[0])))
    heads = [stream_head(i, s, RATE, place, device="fixture") for i, s in enumerate(("left", "right"))]
    with SkrWriter(path, dict(format="SKR1", session="fixture", created_utc="2026-12-25T00:00:00Z", source="fixture", app="edgehold", streams=heads, notes="")) as f:
        imu = [np.hstack(ideal_imu(m, i))[::step] for i in (0, 1)]
        t0 = (5_000_000_000, 90_000_000_000)
        for k in range(len(imu[0]) // BLOCK):
            for i in (0, 1):
                if i == 1 and k == LOST:
                    continue
                c = np.rint(imu[i][k * BLOCK:(k + 1) * BLOCK] / np.r_[[heads[i]["acc"]["scale"]] * 3, [heads[i]["gyro"]["scale"]] * 3])
                t = k * BLOCK / RATE
                f.imu(i, t0[i] + round(t * 1e9), 1e9 / RATE, c, k * BLOCK, epoch=7 + i, lost=BLOCK if i == 1 and k == LOST + 1 else 0,
                      temp_c=-5.0, t_host_ns=round((t + BLOCK / RATE + 0.02) * 1e9))
            f.beat(0, t0[0] + round(t * 1e9), round((t + 0.003) * 1e9), 7)
            f.beat(1, t0[1] + round(t * 1e9), round((t + 0.003) * 1e9), 8)
        f.event(0, "run_start")


def main(argv=()):
    DIR.mkdir(exist_ok=True)
    m = linked_turns()
    m.save(DIR / "linked_turns.motion.npz")
    record(m, DIR / "linked_turns.skr")
    k = slice(None, None, 21)
    e = np.degrees(m.edge)
    turns = [Turn(i, t["t0"], t["t1"], t["dir"], dict(turn_duration_s=Metric(t["t1"] - t["t0"]), edge_travel_deg=Metric(45.0))) for i, t in enumerate(m.turns)]
    rep = RunReport("fixture", "2026-12-25T00:00:00Z", float(m.t[-1]), 0.996, "boot", True,
                    dict(turn_count=Metric(len(turns), n=len(turns)), turn_duration_s=Metric(2.0, n=len(turns), sd=0.0), rhythm_cv=Metric(0.0, n=len(turns)),
                         edge_travel_deg=Metric(45.0, n=len(turns), sd=0.0), lr_edge_diff_deg=Metric(None, False, "No flat reference today")),
                    turns, [Trace(s, np.round(m.t[k], 3).tolist(), np.round(e[k, i], 1).tolist()) for i, s in enumerate(("left", "right"))],
                    [[LOST * BLOCK / RATE, (LOST + 1) * BLOCK / RATE, "right"]], ["Example only: drawn turns, not skiing."],
                    changes=dict(rhythm_cv=Change("same", 0.01, 0.10, ["fixture-0"]), edge_travel_deg=Change("unknown", reason="This is the first run to compare with.")),
                    levels=dict(boot_lag_s=Level("unknown", reason="Needs 3 similar runs."), wedge_deg=Level("unknown", reason="Needs a flat reference today")))
    (DIR / "run_report.json").write_text(to_json(rep, indent=1))
    (DIR / "review_card.json").write_text(to_json(ReviewCard("fixture", "steady", "steady", "Same rhythm as your last run.", "7 turns, about 2.0 s each.",
                                                             trace_mode="paired", focus_turn=3, footer="Recorded 7 turns. One short gap on the right boot."), indent=1))
    print("wrote", ", ".join(sorted(p.name for p in DIR.iterdir())))


if __name__ == "__main__":
    main()
