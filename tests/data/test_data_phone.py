import json

import numpy as np
import pytest

from edgehold.data import manifest, phone
from edgehold.recording import read_skr


def made_up(path, n=60, skip=()):
    """Level phone turning left at 0.5 rad/s. Vectors as text in the order z, y, x."""
    rows = ["time,TotalAcceleration,Accelerometer,Gyroscope,Gravity,Behavior,Status"]
    for k in range(n):
        if k in skip:
            continue
        mark = {5: "left,START", 20: "left,STOP", 21: "right,START", 40: "right,STOP"}.get(k, ",")
        rows.append(f'2024-02-17 15:00:{k // 10:02d}.{k % 10}00,"[9.8, 2.0, 1.0]","[0.0, 0.0, 0.0]","[0.5, 0.2, 0.1]","[9.8, 0, 0]",{mark}')
    path.write_text("\n".join(rows) + "\n")


def test_axes_are_put_back_in_order(tmp_path):
    made_up(tmp_path / "a.csv")
    phone.write_run(tmp_path / "a.csv", "X-1", tmp_path)
    s = read_skr(tmp_path / "X-1.skr").stream("none", "body")
    assert s.acc[0] == pytest.approx([1.0, 2.0, 9.8], abs=0.002) and s.gyro[0] == pytest.approx([0.1, 0.2, 0.5], abs=0.001)


def test_labels_and_gap(tmp_path):
    made_up(tmp_path / "a.csv", skip=range(25, 35))
    f = phone.write_run(tmp_path / "a.csv", "X-1", tmp_path)
    assert json.loads((tmp_path / "X-1.labels.json").read_text())["turns"] == [dict(t=0.5, dir="left", t_end=2.0), dict(t=2.1, dir="right", t_end=4.0)]
    s = read_skr(tmp_path / "X-1.skr").streams[0]
    assert len(s.segments()) == 2 and s.t[-1] == pytest.approx(5.9) and f["turns"] == 2


@pytest.mark.data
def test_real_open_half():
    items = manifest.load("phone")
    lock = set(manifest.manifest()["sets"]["phone"]["lock"]["names"])
    assert len(items) == 49 and not lock & {i.name for i in items} and sum(len(i.labels["turns"]) for i in items) == 883


@pytest.mark.data
def test_real_frame_is_right_handed_after_reordering():
    """d(up)/dt = -w x up holds only in a right-handed frame. In the order the files use, the sign is wrong in every recording."""
    import pandas as pd
    f = manifest.manifest()["sets"]["phone"]["files"]
    for rel in [k for k, h in f.items() if not phone.is_locked(h)]:
        d = pd.read_csv(manifest.raw_path(rel))
        up, w = phone.vectors(d["Gravity"]), phone.vectors(d["Gyroscope"])
        up /= np.linalg.norm(up, axis=1, keepdims=True)
        fit = lambda a, b: np.corrcoef(-np.cross(b, a)[:-1].ravel(), np.diff(a, axis=0).ravel())[0, 1]
        assert fit(up, w) > 0.2 > -0.2 > fit(up[:, ::-1], w[:, ::-1]), rel
