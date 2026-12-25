"""Joint torques of a body made of segments, worked out from a finished run of the reduced body (inverse dynamics, from the boots upwards).

Each leg gets a shank and a thigh of the suit's own length. The ankle is where the simulation has it, the hip sits on the simulated body as it does on the suit's,
and the knee bends in the suit's plane. Segment masses and mass centres are those of inputs.py (de Leva 1996), radii of gyration from the same table.
The segments do not act back on the run: this says what the motion would ask of real joints, it does not limit them. The run itself is limited by the lumped
joint limits of reduced.py."""
import numpy as np

from ...data import gs
from ...frames import G, X, Z, qconj, qmul, qrot
from .inputs import LIMB, _load
from .reduced import ANKLE, SNOW  # noqa: F401

LIMIT = dict(ankle=2.5, knee=3.5, hip=4.0)  # N m/kg, SPEC 4.7 (assumed)
GYR = dict(LowerLeg=0.25, UpperLeg=0.329)  # radius of gyration across the segment / its length, same table


def _unit(x):
    return x / np.linalg.norm(x, axis=-1, keepdims=True)


def torques(R, rep, T):
    """Returns dict joint -> (T,2) size of the torque, N m per kg body mass, and the knee and hip parts that extend the leg (positive = extending)."""
    m, ps, com, n = _load(T.run)
    S, mass, foot = rep["S"], rep["mass"], rep["masses"]["foot"]
    N, dt = len(R["t"]), rep["dt"]
    at = lambda k: ps["pos"][:, ps["names"].index(k)]
    k = np.clip(int(round(T.meta["t0"] * 240)) + (R["tau"] * 240).astype(int), 0, n - 1)
    fs = 1 / dt
    d2 = lambda x: np.gradient(np.gradient(gs.lowpass(x, 15.0, fs), dt, axis=0), dt, axis=0)
    n3 = lambda e: np.broadcast_to(e, (N, 3))
    out = {j: np.zeros((N, 2)) for j in ("ankle", "knee", "hip", "knee_ext", "hip_ext")}
    up = np.array([0, 0, G])
    q_suit = ps["quat"][k, ps["names"].index("Pelvis")]
    turn = qmul(R["q"][:, 0], qconj(q_suit))  # simulated trunk attitude from the suit's pelvis
    for i, side in enumerate(("Left", "Right")):
        o = 6 + 6 * i
        q, w, dw = R["q"][:, 1 + i], R["v"][:, o + 3:o + 6], R["a"][:, o + 3:o + 6]
        c = 0.10 * qrot(q, n3(Z))
        fb = foot * (R["a"][:, o:o + 3] + np.cross(dw, c) + np.cross(w, np.cross(w, c)) + up)
        F = fb - R["sole"][:, i]  # leg on boot at the ankle
        arm = ANKLE * qrot(q, n3(Z))
        M = np.cross(c, fb) - R["mom"][:, i] - np.cross(arm, F)  # leg torque on boot about the ankle; the boot's own rolling inertia is below 1 N m
        ank = R["x"][:, o:o + 3] + arm
        hip = R["x"][:, :3] + qrot(turn, (at(side + "UpperLeg") - com)[k])
        l1 = np.median(np.linalg.norm(at(side + "UpperLeg")[:n] - at(side + "LowerLeg")[:n], axis=1))
        l2 = np.median(np.linalg.norm(at(side + "LowerLeg")[:n] - at(side + "Foot")[:n], axis=1))
        line = ank - hip
        L = np.minimum(np.linalg.norm(line, axis=1), 0.999 * (l1 + l2))
        u = _unit(line)
        bend = qrot(turn, (at(side + "LowerLeg") - at(side + "UpperLeg"))[k])
        bend = _unit(bend - (bend * u).sum(1, keepdims=True) * u)
        h = (l1 ** 2 - l2 ** 2 + L ** 2) / (2 * L)
        knee = hip + h[:, None] * u + np.sqrt(np.maximum(0, l1 ** 2 - h ** 2))[:, None] * bend
        axis = np.cross(bend, u)  # a loaded knee is held straight by a torque about -axis, a hip in front of its knee by one about +axis
        for name, a, b, top in (("LowerLeg", knee, ank, "knee"), ("UpperLeg", hip, knee, "hip")):
            ms, _, f = LIMB[name]
            g = a + f * (b - a)
            seg = b - a
            I = ms * mass * (GYR[name] * np.linalg.norm(seg, axis=1)) ** 2
            e = _unit(seg)
            alpha = np.cross(e, d2(e))
            acc = ms * mass * (d2(g) + up)
            F2 = F + acc  # upper neighbour on this segment at a
            M2 = M + np.cross(b - g, F) + np.cross(g - a, F2) + I[:, None] * alpha
            if top == "knee":
                out["ankle"][:, i] = np.linalg.norm(M, axis=1) / mass
            out[top][:, i] = np.linalg.norm(M2, axis=1) / mass
            out[top + "_ext"][:, i] = (M2 * axis).sum(1) / mass * (-1 if top == "knee" else 1)
            F, M = F2, M2
    return out


def report(R, rep, T, settle=0.5):
    """99 % torques and the share of steps with any joint above the SPEC limits, after the first moments of the run."""
    s = R["t"] > settle
    t = torques(R, rep, T)
    over = {j: (t[j][s] > LIMIT[j]).any(1) for j in LIMIT}
    return dict(p99={j: round(float(np.percentile(t[j][s], 99)), 2) for j in LIMIT}, median={j: round(float(np.median(t[j][s].max(1))), 2) for j in LIMIT},
                knee_ext_p99=round(float(np.percentile(np.abs(t["knee_ext"][s]), 99)), 2), over={j: round(float(x.mean()), 3) for j, x in over.items()},
                over_any=round(float(np.any(list(over.values()), 0).mean()), 3))
