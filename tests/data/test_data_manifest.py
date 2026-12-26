import json
import re
import subprocess

import numpy as np
import pytest

from edgehold.data import manifest as M
from edgehold.recording import SkrWriter, stream_head
from edgehold.validate.api import LockedError


def skr(path, declared=100.0, real=100.0, clip=0.0, source="test"):
    h = stream_head(0, "left", declared, gyro_range_dps=None)
    with SkrWriter(path, dict(format="SKR1", session="x", created_utc="", source=source, app="", notes="", streams=[h])) as w:
        for k in range(40):
            c = np.full((50, 3), 100)
            c[: int(50 * clip)] = 32767
            w.imu(0, k * 50 * 1e7, 1e7, c, k * 50, t_host_ns=(k * 50 + 49) / real * 1e9)


def test_wrong_rate_is_caught(tmp_path):
    skr(tmp_path / "bad.skr", real=98.9)
    skr(tmp_path / "good.skr")
    assert [lv for lv, t in M.check_recording(tmp_path / "bad.skr")] == ["FAIL"]
    assert M.check_recording(tmp_path / "good.skr") == []


def test_clipping_and_damage_are_reported(tmp_path):
    skr(tmp_path / "c.skr", clip=0.1)
    assert [lv for lv, _ in M.check_recording(tmp_path / "c.skr")] == ["WARN"]
    b = bytearray((tmp_path / "c.skr").read_bytes())
    b[-20] ^= 255
    (tmp_path / "d.skr").write_bytes(b)
    assert "FAIL" in [lv for lv, _ in M.check_recording(tmp_path / "d.skr")]


def test_duplicate_is_caught(tmp_path):
    import zipfile
    with zipfile.ZipFile(tmp_path / "z.zip", "w") as z:
        z.writestr("a/run1.txt", "1,2,3\n" * 50)
        z.writestr("dump/data_4.txt", "1,2,3\n" * 50)
        z.writestr("a/run2.txt", "1,2,4\n" * 50)
        z.writestr("empty.txt", "")
    assert M.duplicates(M.zip_hashes(tmp_path / "z.zip")) == [["a/run1.txt", "dump/data_4.txt"]]


def repo(d):
    d.mkdir()
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    return d


def test_unlicensed_bytes_in_git_are_caught(tmp_path):
    raw = tmp_path / "raw.csv"
    raw.write_text("time;X;Y;Z\n" + "".join(f"{k * 0.005:.3f};{-264 + k};-248;{k * k}\n" for k in range(200)))
    r = repo(tmp_path / "r")
    (r / "copy.csv").write_bytes(raw.read_bytes())
    (r / "part.txt").write_text("our notes\n" + "\n".join(raw.read_text().splitlines()[50:55]))
    (r / "fine.csv").write_text("a,b,c\n1.5,2.5,3.5\n")
    skr(r / "made.skr", source="github.com/Someone/Unlicensed")
    skr(r / "ok.skr", source="simulated")
    subprocess.run(["git", "-C", str(r), "add", "."], check=True)
    assert sorted(f for f, _ in M.unlicensed_in_git(r, [raw], ["unlicensed"])) == ["copy.csv", "made.skr", "part.txt"]


def test_locked_files_do_not_open_by_default():
    for name, s in M.manifest()["sets"].items():
        if s.get("lock") and name in M.CONVERTERS:
            with pytest.raises(LockedError):
                M.load(name, locked=True)
            with pytest.raises(LockedError):
                M.convert(name, locked=True)


def test_manifest_and_sources_agree():
    """Every hash and address in the machine copy is also in the page people read."""
    text = (M.ROOT / "data/SOURCES.md").read_text()
    for name, s in M.manifest()["sets"].items():
        assert s["licence"] and s["can"] and s["cannot"], name
        assert all(u in text for u in re.findall(r"https://\S+", s["url"])), name
        if len(s["files"]) < 20:
            assert all(h in text for h in s["files"].values()), name
    assert M.manifest()["sets"]["phone"]["licence"] == M.manifest()["sets"]["hrasko"]["licence"] == "none"


def test_phone_split_follows_the_hash():
    s = M.manifest()["sets"]["phone"]
    locked = {"-".join(k.split("/")[-3:])[:-4] for k, h in s["files"].items() if h[0] in "89abcdef"}
    assert locked == set(s["lock"]["names"]) and 0 < len(locked) < len(s["files"])


def test_sealed_files_are_never_opened(tmp_path, monkeypatch):
    (tmp_path / "a.mat").write_bytes(b"open")
    shut = tmp_path / "b.mat"
    shut.write_bytes(b"secret")
    shut.chmod(0)
    s = dict(licence="none", files={"a.mat": M.sha256(tmp_path / "a.mat")}, sealed={"b.mat": "0" * 64})
    monkeypatch.setattr(M, "DATA", tmp_path)
    monkeypatch.setattr(M, "manifest", lambda: dict(sets=dict(x=s), not_data=[]))
    rows = M.check("x")
    assert [r[0] for r in rows] == ["ok", "ok"] and any("were not opened" in r[2] for r in rows)
    shut.chmod(0o644)
    assert any(r[0] == "FAIL" and "can be read" in r[2] for r in M.check("x"))


@pytest.mark.data
def test_everything_on_this_machine_passes():
    assert [r for r in M.check() if r[0] == "FAIL"] == []


CODE = '"""What it is."""\nfrom .manifest import raw_path\nAPP = "skicoach data convert"  # a name\n\n\ndef convert(out):\n    """Doc."""\n    return 1000 / 32768\n'


def test_a_new_package_name_or_comment_does_not_change_the_version():
    """After the project was renamed `data check` warned on all five sets, although no converter did anything else than before."""
    same = CODE.replace("skicoach", "edgehold").replace("# a name", "# another remark").replace("What it is.", "Longer text.\nMore.").replace('    """Doc."""\n', "").replace("\n\n\ndef", "\n\ndef")
    assert M.code_of(same) == M.code_of(CODE)
    for a, b in (("1000", "2000"), ('" data', '" date'), ("skicoach data", "skicoach dato"), ("return 1000", "return -1000")):
        assert a not in CODE or M.code_of(CODE.replace(a, b)) != M.code_of(CODE), a


def test_locked_files_are_seen_data_only_after_their_scoring_is_on_record(monkeypatch):
    from edgehold.validate import api
    assert M.scored("hrasko") and M.scored("beuken") and M.scored("phone")
    monkeypatch.setattr(api, "RECORD", api.ROOT / "no/such/folder")
    with pytest.raises(LockedError):
        M.load("hrasko", seen=True)
    with pytest.raises(LockedError):
        M.convert("hrasko", seen=True)
