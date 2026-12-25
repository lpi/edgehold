"""The key: only from a private file, never shown. And the script for the Mac, with made-up exports in the shapes other projects describe."""
import json
import os
import pickle
import plistlib
import sqlite3
import subprocess
import sys
import zipfile

import get_band_key as mac
import pytest
from bandtool.keyfile import BandKey, KeyProblem, load

SECRET = "00112233445566778899aabbccddeeff"


def write(p, text, mode=0o600):
    p.write_text(text)
    p.chmod(mode)
    return p


def test_reads_a_private_file(tmp_path):
    k = load(write(tmp_path / "a.key", f"key = {SECRET}\nname = Xiaomi Smart Band 10 AB12\n"))
    assert k.reveal().hex() == SECRET and k.suffix == "AB12"
    assert load(write(tmp_path / "b.key", "0x" + SECRET.upper() + "\n")).reveal().hex() == SECRET


def test_refuses_anything_less_private(tmp_path):
    for mode in (0o640, 0o604, 0o644, 0o660):
        with pytest.raises(KeyProblem, match="Other people"):
            load(write(tmp_path / f"{mode}.key", SECRET, mode))
    write(tmp_path / "real.key", SECRET)
    os.symlink(tmp_path / "real.key", tmp_path / "link.key")
    with pytest.raises(KeyProblem):
        load(tmp_path / "link.key")
    with pytest.raises(KeyProblem):
        load(tmp_path / "missing.key")
    (tmp_path / "repo/.git").mkdir(parents=True)
    with pytest.raises(KeyProblem, match="git"):
        load(write(tmp_path / "repo/x.key", SECRET))


def test_never_shown(tmp_path):
    k = BandKey(bytes.fromhex(SECRET), "n")
    assert SECRET not in f"{k} {k!r} {[k]} {k:}" and "17" not in repr(k)
    with pytest.raises(TypeError):
        pickle.dumps(k)
    with pytest.raises(KeyProblem) as e:
        load(write(tmp_path / "bad.key", SECRET + "00"))
    assert SECRET not in str(e.value)


# the Mac script ------------------------------------------------------------------------------------------------------------------------

def archive(devices):
    """A keyed archive the way iOS writes dictionaries: names and values are references."""
    objects, uid = ["$null"], plistlib.UID

    def put(v):
        objects.append(v)
        return uid(len(objects) - 1)

    rows = [put({"NS.keys": [put(k) for k in d], "NS.objects": [put(v) for v in d.values()]}) for d in devices]
    top = put({"NS.objects": rows})
    return plistlib.dumps({"$version": 100000, "$archiver": "NSKeyedArchiver", "$top": {"root": top}, "$objects": objects}, fmt=plistlib.FMT_BINARY)


def export(tmp_path, value, inline=True, wal=False, region="de"):
    d = tmp_path / "VirtualDevice_registerList"
    (d / "data").mkdir(parents=True)
    db = sqlite3.connect(d / "manifest.sqlite")
    if wal:
        db.execute("pragma journal_mode=wal")
    db.execute("create table manifest (key text, filename text, size integer, inline_data blob, modification_time integer, last_access_time integer, extended_data blob)")
    db.execute("insert into manifest values ('somethingElse', null, 1, x'00', 0, 0, null)")
    db.execute("insert into manifest values (?, ?, ?, ?, 0, 0, null)", (f"registerList_{region}", None if inline else "abc", len(value), value if inline else None))
    db.commit()
    if not inline:
        (d / "data/abc").write_bytes(value)
    return d, db


BAND = {"name": "Xiaomi Smart Band 10", "mac": "AA:BB:CC:DD:AB:12", "encryptKey": SECRET}


@pytest.mark.parametrize("shape", ["archive", "plist", "json", "file", "wal", "region"])
def test_finds_the_key_and_stays_silent(tmp_path, monkeypatch, capsys, shape):
    value = {"plist": lambda: plistlib.dumps({"list": [BAND]}), "json": lambda: json.dumps([{**BAND, "encryptKey": None, "encrypt_key": SECRET.upper()}]).encode()}.get(shape, lambda: archive([BAND]))()
    d, db = export(tmp_path, value, inline=shape != "file", wal=shape == "wal", region="sg" if shape == "region" else "de")
    monkeypatch.chdir(tmp_path)
    assert mac.main([str(d)]) == 0
    db.close()
    out = capsys.readouterr()
    assert SECRET not in (out.out + out.err).lower()
    assert (tmp_path / "left.key").stat().st_mode & 0o777 == 0o600
    k = load(tmp_path / "left.key")  # the server side reads what the Mac side wrote
    assert k.reveal().hex() == SECRET and k.suffix == "AB12"
    assert "exists already" in mac.main([str(d)])


def test_from_a_zip_only_the_one_folder_is_opened(tmp_path, monkeypatch):
    d, db = export(tmp_path, archive([BAND]))
    db.close()
    z = tmp_path / "all.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.write(d / "manifest.sqlite", "Mi Fitness/MHWCahe/1/VirtualDevice_registerList/manifest.sqlite")
        f.writestr("Mi Fitness/health/sleep.sqlite", b"private")
        f.writestr("__MACOSX/VirtualDevice_registerList/manifest.sqlite", b"rubbish")
    opened, real = [], zipfile.ZipFile.read
    monkeypatch.setattr(zipfile.ZipFile, "read", lambda s, n, *a: opened.append(n) or real(s, n, *a))
    monkeypatch.chdir(tmp_path)
    assert mac.main([str(z), "--side", "right"]) == 0
    assert opened == ["Mi Fitness/MHWCahe/1/VirtualDevice_registerList/manifest.sqlite"]
    assert load(tmp_path / "right.key").reveal().hex() == SECRET


def test_several_bands_are_listed_without_keys(tmp_path, monkeypatch, capsys):
    other = {**BAND, "mac": "AA:BB:CC:DD:CD:34", "encryptKey": "ff" * 16}
    d, db = export(tmp_path, archive([BAND, other]))
    db.close()
    monkeypatch.chdir(tmp_path)
    assert mac.main([str(d)]) == 2
    out = capsys.readouterr().out
    assert "AB12" in out and "CD34" in out and SECRET not in out and "ffff" not in out and not (tmp_path / "left.key").exists()
    assert mac.main([str(d), "--band", "2"]) == 0
    assert load(tmp_path / "left.key").suffix == "CD34"


def test_sending_over_ssh_keeps_no_copy_and_hides_the_key_from_the_process_list(tmp_path, monkeypatch, capsys):
    d, db = export(tmp_path, archive([BAND]))
    db.close()
    seen, really = {}, subprocess.run
    monkeypatch.setattr(mac.subprocess, "run", lambda a, input: seen.update(args=a, input=input) or subprocess.CompletedProcess(a, 0))
    monkeypatch.chdir(tmp_path)
    assert mac.main([str(d), "--to", "me@server"]) == 0
    assert SECRET not in " ".join(seen["args"]) and SECRET.encode() in seen["input"] and not list(tmp_path.glob("*.key"))
    home = tmp_path / "home"
    home.mkdir()
    really(["sh", "-c", seen["args"][-1]], input=seen["input"], env={"HOME": str(home), "PATH": os.environ["PATH"]}, check=True)  # what the server would do
    k = home / ".config/bandtool/left.key"
    assert load(k).reveal().hex() == SECRET and k.parent.stat().st_mode & 0o777 == 0o700
    assert "NAME@SERVER" in mac.main([str(d), "--to=-oProxyCommand=x"])


def test_nothing_useful(tmp_path):
    d, db = export(tmp_path, archive([{"name": "x"}]))
    db.close()
    assert "No key" in mac.main([str(d)])
    (tmp_path / "bad.zip").write_bytes(b"no zip")
    assert "cannot be read" in mac.main([str(tmp_path / "bad.zip")])
    r = subprocess.run([sys.executable, mac.__file__, str(tmp_path / "none")], capture_output=True, text=True)
    assert r.returncode == 1 and "There is no" in r.stderr
