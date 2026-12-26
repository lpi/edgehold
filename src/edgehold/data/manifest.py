"""python -m edgehold data check | convert SET [--locked] | table

check     hashes, duplicate files, clipping, true sample rates, licence rule (no unlicensed bytes in git), locked sets untouched. Any FAIL: exit 1.
convert   raw files -> DATA/derived/SET/NAME.skr + NAME.labels.json + index.json. Sets: leg, boots, beuken, hrasko, phone.
table     what each set can and cannot test.

In code:  from edgehold.data.manifest import load
          for r in load("leg"): r.name, r.recording, r.labels, r.meta
Development data only. Locked files need load(SET, locked=True) inside `validate --locked SET` (CRITERIA.md section 3). Once that one scoring is on record the
set is seen data: load(SET, seen=True) gives the same files, marked meta["seen"] = True. Nothing scored on them may be called held out.
Facts about each set are in data/manifest.json, for people in data/SOURCES.md."""
from __future__ import annotations

import argparse
import hashlib
import importlib
import io
import json
import os
import pathlib
import re
import subprocess
import tempfile
import tokenize
import zipfile
from dataclasses import dataclass, field

import numpy as np

from ..recording import SkrWriter, read_skr, stream_head
from . import DATA

ROOT = pathlib.Path(__file__).resolve().parents[3]
CONVERTERS = {"leg": "leg.convert", "boots": "leg.convert_boots", "beuken": "beuken.convert", "hrasko": "hrasko.convert", "phone": "phone.convert"}
RATE_TOL = 0.005  # a declared rate further than this from the measured one is an error: 1 % took a turn detector's score to zero (#101)
CLIP_LIMIT = 0.01  # CRITERIA.md rung 5: positions with more than 1 % clipped samples are dropped
G = 9.80665


def manifest():
    return json.loads((ROOT / "data/manifest.json").read_text())


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


# ---------------------------------------------------------------- loading

@dataclass
class Item:
    name: str
    recording: object  # edgehold.recording.Recording
    labels: dict | None  # {"turns": [{"t": s, "dir": "left"}], "source": ...} on the host clock, or None
    meta: dict = field(default_factory=dict)  # facts about this recording, from index.json
    path: pathlib.Path | None = None


def _module(name):
    if name not in CONVERTERS:
        raise KeyError(f"no converter for {name}; there are {', '.join(CONVERTERS)}")
    return importlib.import_module(f"{__package__}.{CONVERTERS[name].split('.')[0]}")


def folder(name, locked=False):
    return DATA / "derived" / name / ("locked" if locked else "")


def scored(name):
    """Recorded results of the one locked run of this set. If there are any, its files have been seen."""
    from ..validate.api import CRITERIA, RECORD
    return sorted(f.name for i, c in CRITERIA.items() if c.get("lock") == name for f in RECORD.glob(f"{i}.*locked.json"))


def _open_lock(name, locked, seen=False):
    if seen and not scored(name):
        from ..validate.api import LockedError
        raise LockedError(f"{name} has no recorded locked result, so its locked files are not seen data")
    if locked and not seen:
        from ..validate.api import require_unlocked
        require_unlocked(name)


def load(name, only=None, locked=False, seen=False):
    """List of Item. Converts first if the files are missing or were made by another version of the converter. only: one recording name.
    seen: the files that used to be locked, after their one scoring is on record."""
    _open_lock(name, locked, seen)
    d = folder(name, locked or seen)
    p = d / "index.json"
    ix = json.loads(p.read_text()) if p.exists() else {}
    if ix.get("code") != _version(name):
        ix = convert(name, locked, seen)
    out = []
    for m in ix["recordings"]:
        if only is None or m["name"] == only:
            lab = d / f"{m['name']}.labels.json"
            m = m | dict(seen=True) if seen else m
            out.append(Item(m["name"], read_skr(d / f"{m['name']}.skr"), json.loads(lab.read_text()) if lab.exists() else None, m, d / f"{m['name']}.skr"))
    if only is not None and not out:
        raise KeyError(f"{name} has no recording {only}; there are {[m['name'] for m in ix['recordings']]}")
    return out


# ---------------------------------------------------------------- converting

OUR_NAMES = re.compile(r"\b(skicoach|sidecut|edgehold)\b")


def code_of(text):
    """Python source without what cannot change a number: comments, docstrings, line breaks, and the name of this package."""
    out, fresh, skip = [], True, False
    toks = [t for t in tokenize.generate_tokens(io.StringIO(text).readline) if t.type not in (tokenize.COMMENT, tokenize.NL)]
    for t, after in zip(toks, toks[1:] + [None]):
        if skip:  # the end of the docstring's line
            skip, fresh = False, True
            continue
        skip = fresh and t.type == tokenize.STRING and after is not None and after.type == tokenize.NEWLINE
        fresh = t.type in (tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT)
        if not skip:
            out.append(tokenize.tok_name[t.type] if t.type in (tokenize.INDENT, tokenize.DEDENT, tokenize.NEWLINE) else OUR_NAMES.sub("PACKAGE", t.string))
    return "\n".join(out)


def _version(name):
    """Changes only with what the converter does. So worktrees at different commits do not keep redoing each other's files, and a new package name or comment changes nothing."""
    return hashlib.sha256(code_of(pathlib.Path(_module(name).__file__).read_text()).encode()).hexdigest()[:12]


def convert(name, locked=False, seen=False):
    """Each converter module offers convert(out_dir, locked) -> list of facts per recording, each with a unique "name"."""
    _open_lock(name, locked, seen)
    locked = locked or seen
    out = folder(name, locked)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:  # other streams may be reading: replace whole files, index last
        tmp = pathlib.Path(tmp)
        rec = getattr(_module(name), CONVERTERS[name].split(".")[1])(tmp, locked)
        ix = dict(set=name, split="locked" if locked else "dev", code=_version(name), converter=sha256(_module(name).__file__)[:12], licence=manifest()["sets"][name]["licence"], recordings=rec)
        (tmp / "index.json").write_text(json.dumps(ix, indent=1))
        for p in sorted(tmp.iterdir(), key=lambda p: p.name == "index.json"):
            os.replace(p, out / p.name)
    return ix


def counts(x, scale):
    """SI values -> signed 16-bit counts, clipped to the range as the sensor would have done."""
    return np.clip(np.round(np.asarray(x, float) / scale), -32768, 32767).astype(np.int16)


def write_labels(path, turns, source, **extra):
    path.write_text(json.dumps(dict(turns=turns, source=source, **extra), indent=1))


# ---------------------------------------------------------------- checking

def measured_rate(s):
    """Samples per host second of a stream, from block arrivals; without arrivals, per device second. Longest epoch only."""
    ep = np.bincount(s.epoch).argmax()
    m = s.epoch == ep
    i, t = s.index[m].astype(float), s.t[m]
    if len(t) < 100:
        return float("nan")
    per = np.polyfit(i - i[0], t - t[0], 1)[0]
    h = s.host_pairs[s.host_pairs[:, 0] == ep] if len(s.host_pairs) else np.empty((0, 3))
    if len(h) > 10:
        per *= np.polyfit(h[:, 1] - h[0, 1], h[:, 2] - h[0, 2], 1)[0]
    return 1 / per


def check_recording(path):
    """Messages (level, text) about one .skr: damage, wrong declared rate, clipping."""
    r, out = read_skr(path), []
    if r.bad_bytes:
        out.append(("FAIL", f"{path.name}: {r.bad_bytes} damaged bytes"))
    for s in r.streams:
        f, d = measured_rate(s), s.head["rate_hz"]
        who = f"{path.name} stream {s.head['id']} ({s.side} {s.head['place']}{', x %+.2f m' % s.head['x_m'] if 'x_m' in s.head else ''})"
        if np.isfinite(f) and abs(f / d - 1) > RATE_TOL:
            out.append(("FAIL", f"{who}: declares {d:.2f} Hz but runs at {f:.2f} Hz"))
        c = s.clipped.mean() if len(s.t) else 0
        if c > CLIP_LIMIT:
            out.append(("WARN", f"{who}: {100 * c:.1f} % of samples clipped, over the 1 % limit for scoring"))
    return out


def duplicates(files):
    """Groups of names with the same bytes. files: {name: sha256}"""
    g = {}
    for n, h in files.items():
        g.setdefault(h, []).append(n)
    return [sorted(v) for v in g.values() if len(v) > 1]


def zip_hashes(path):
    """{name: key} for a zip. Only members that share size and CRC-32 with another are read in full."""
    with zipfile.ZipFile(path) as z:
        inf = [i for i in z.infolist() if not i.is_dir() and i.file_size]
        n = {}
        for i in inf:
            n[i.file_size, i.CRC] = n.get((i.file_size, i.CRC), 0) + 1
        out = {}
        for i in inf:
            if n[i.file_size, i.CRC] > 1:
                with z.open(i) as f:
                    out[i.filename] = hashlib.file_digest(f, "sha256").hexdigest()
            else:
                out[i.filename] = f"{i.file_size}-{i.CRC}"
        return out


NUMERIC = re.compile(rb"^[^A-Za-z#]*\d[^A-Za-z#]*[,;\t][^A-Za-z#]*[,;\t][^A-Za-z#]*$")


def unlicensed_in_git(repo, raw_files, names=()):
    """Tracked files that hold bytes of local-only data: whole copies, copied lines of numbers, or a recording that names such a set as its source."""
    t = subprocess.run(["git", "-C", str(repo), "ls-files", "-z"], capture_output=True, check=True).stdout.decode().split("\0")
    tracked = [pathlib.Path(repo) / x for x in t if x and (pathlib.Path(repo) / x).is_file()]
    sizes, lines, bad = {}, {}, {}
    for p in tracked:
        b = p.read_bytes()
        sizes.setdefault(len(b), []).append((p, hashlib.sha256(b).hexdigest()))
        if b[:4] == b"SKR1":
            src = read_skr(b).head.get("source", "").lower()
            if any(n.lower() in src for n in names):
                bad[p] = f"recording made from {src}"
        elif b"\0" not in b[:4096]:
            for ln in b.splitlines():
                if len(ln) >= 14 and NUMERIC.match(ln):
                    lines.setdefault(ln.strip(), set()).add(p)
    hits = {}
    for r in raw_files:
        r = pathlib.Path(r)
        n = r.stat().st_size
        if n in sizes:
            h = sha256(r)
            for p, q in sizes[n]:
                if q == h:
                    bad[p] = f"is a copy of {r.name}"
        if r.suffix == ".mat":  # binary: has no lines of numbers to copy
            continue
        with open(r, "rb") as f:
            for ln in f:
                for p in lines.get(ln.strip(), ()):
                    hits.setdefault((p, r), set()).add(ln.strip())
    for (p, r), k in hits.items():
        if len(k) >= 3:
            bad.setdefault(p, f"holds {len(k)} lines of {r.name}")
    return [(str(p.relative_to(repo)), why) for p, why in bad.items()]


def raw_path(rel):
    return DATA / rel


def check(only=None, repo=ROOT):
    """List of (level, set, message). level is ok, WARN or FAIL."""
    m, out = manifest(), []
    say = lambda lv, s, t: out.append((lv, s, t))
    all_hashes = {}
    for name, s in m["sets"].items():
        if only and name != only:
            continue
        if not s.get("licence"):
            say("FAIL", name, "no licence stated; write 'none' and local_only if there is none")
        missing, changed = [], []
        for rel, h in s["files"].items():
            p = raw_path(rel)
            if not p.exists():
                missing.append(rel)
            elif (got := sha256(p)) != h:
                changed.append(rel)
            else:
                all_hashes[rel] = got
        if shut := [raw_path(r) for r in s.get("sealed", ()) if raw_path(r).exists()]:  # held-out files that nobody may open yet: looked at from outside only
            loose = [p.name for p in shut if os.stat(p).st_mode & 0o444]
            say("FAIL" if loose else "ok", name, f"locked files can be read, close them again (chmod 000): {loose}" if loose else f"{len(shut)} locked files are closed and were not opened")
        if changed:
            say("FAIL", name, f"changed since it was recorded: {changed}")
        if missing:
            say("WARN" if s.get("optional") else "FAIL", name, f"missing: {missing[:5]}{' and more' if len(missing) > 5 else ''}")
        if not changed and not missing:
            say("ok", name, f"{len(s['files'])} files match their hashes")
        for z in (r for r in s["files"] if r.endswith(".zip") and s.get("zip_members")):
            if raw_path(z).exists():
                known = [sorted(g) for g in s.get("known_duplicates", [])]
                used = set(s.get("used", []))
                for g in duplicates(zip_hashes(raw_path(z))):
                    if len(used & set(g)) > 1:
                        say("FAIL", name, f"the same recording is used twice: {g}")
                    elif g not in known:
                        say("FAIL", name, f"unknown duplicate: {g}")
                    else:
                        say("ok", name, f"known duplicate, used at most once: {[pathlib.PurePath(x).name for x in g]}")
    known = [sorted(g) for s in m["sets"].values() for g in s.get("known_duplicates", [])]
    for g in duplicates(all_hashes):
        say("ok" if g in known else "FAIL", "all", f"{'known' if g in known else 'unknown'} duplicate files: {g}")
    listed = {pathlib.PurePath(r).parts[0] for s in m["sets"].values() for r in s["files"]} | set(m["not_data"])
    if not only and DATA.exists():
        for d in sorted(p.name for p in DATA.iterdir() if p.is_dir()):
            if d not in listed:
                say("WARN", "all", f"{d}/ is not in data/manifest.json: source and licence unknown, do not use")
        local = {n: s for n, s in m["sets"].items() if s.get("local_only")}
        raws = [raw_path(r) for s in local.values() for r in s["files"] if raw_path(r).exists()]
        bad = unlicensed_in_git(repo, raws, [w for s in local.values() for w in s["source_names"]])
        for f, why in bad:
            say("FAIL", "licence", f"{f} {why}: this data has no licence and must not be in git")
        if not bad:
            say("ok", "licence", f"no bytes of {', '.join(local)} in git")
    for name in CONVERTERS:
        if only and name != only:
            continue
        d = folder(name)
        if not (d / "index.json").exists():
            say("WARN", name, f"not converted yet: python -m edgehold data convert {name}")
            continue
        ix = json.loads((d / "index.json").read_text())
        if ix.get("code") != _version(name):
            say("WARN", name, f"converted by other code than today's; load() will redo it, or run: python -m edgehold data convert {name}")
        k = 0
        for r in ix["recordings"]:
            for lv, t in check_recording(d / f"{r['name']}.skr"):
                k += lv == "FAIL"
                say(lv, name, t)
        if not k:
            say("ok", name, f"{len(ix['recordings'])} converted recordings run at the rate they declare")
        locks(name, ix, say)
    return out


def locks(name, ix, say):
    lock = manifest()["sets"][name].get("lock")
    if not lock:
        return
    if leak := [r["name"] for r in ix["recordings"] if r["name"] in lock["names"]]:
        say("FAIL", name, f"locked recordings among the development files: {leak}")
    d, log = folder(name, True), ROOT / f"validation/locklog/{name}.md"
    if d.exists() and any(d.iterdir()) and not log.exists():
        say("FAIL", name, f"locked files were converted but validation/locklog/{name}.md does not exist")
    elif not leak:
        say("ok", name, "locked files untouched" if not d.exists() else "locked files opened, and there is a lock log")


def table():
    rows = [f"{n:10s} {s['licence'][:22]:22s} | CAN: {s['can']} | CANNOT: {s['cannot']}" for n, s in manifest()["sets"].items()]
    return "\n".join(rows)


def main(argv):
    p = argparse.ArgumentParser(prog="edgehold data", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("set", nargs="?")
    v = sub.add_parser("convert")
    v.add_argument("set", choices=CONVERTERS)
    v.add_argument("--locked", action="store_true", help="convert the held-out files; needs a committed validation/locklog/SET.md, like the scoring run")
    v.add_argument("--seen", action="store_true", help="convert the files that used to be locked; only after their one scoring is on record")
    sub.add_parser("table")
    a = p.parse_args(argv)
    if a.cmd == "table":
        print(table())
        return 0
    if a.cmd == "check":
        rows = check(a.set)
        for r in rows:
            print(f"{r[0]:4s} {r[1]:9s} {r[2]}")
        return int(any(r[0] == "FAIL" for r in rows))
    if a.locked:
        from ..validate import api
        api.check_lock(a.set)
        api.UNLOCKED.add(a.set)
    ix = convert(a.set, a.locked, a.seen)
    print(f"{folder(a.set, a.locked or a.seen)}: {len(ix['recordings'])} recordings")
    for r in ix["recordings"]:
        print("  " + ", ".join(f"{k} {v}" for k, v in r.items() if not isinstance(v, (dict, list)))[:220])
    return 0


__all__ = ["load", "scored", "convert", "check", "folder", "manifest", "sha256", "counts", "write_labels", "SkrWriter", "stream_head", "raw_path", "G"]
