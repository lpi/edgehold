"""band_key.py on made-up Mi Fitness folders. Run by check.sh."""
import importlib.util
import pathlib
import plistlib
import re
import sqlite3
import tempfile
import zipfile

spec = importlib.util.spec_from_file_location("band_key", pathlib.Path(__file__).with_name("band_key.py"))
bk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bk)
K, U = "00112233445566778899aabbccddeeff", plistlib.UID
archive = plistlib.dumps({"$objects": ["$null", {"NS.keys": [U(2), U(3)], "NS.objects": [U(4), U(5)]}, "name", "encryptKey", "Xiaomi Smart Band 10", K]}, fmt=plistlib.FMT_BINARY)
custom = plistlib.dumps({"$objects": ["$null", {"encryptKey": U(2), "name": U(3), "mac": U(4)}, {"NS.data": bytes.fromhex(K)}, "Band", "AA:BB:CC:DD:EE:FF"]}, fmt=plistlib.FMT_BINARY)

with tempfile.TemporaryDirectory() as t:
    for n, (blob, inline) in enumerate([(archive, True), (custom, False), (b'[{"name": "J", "encrypt_key": "0x%s"}]' % K.upper().encode(), True), (b"rubbish", True)]):
        top = pathlib.Path(t) / str(n)
        d = top / "Mi Fitness" / "MHWCahe" / "1" / bk.LIST
        (d / "data").mkdir(parents=True)
        db = sqlite3.connect(d / "manifest.sqlite")
        db.execute("create table manifest (key text, inline_data blob, filename text)")
        db.execute("insert into manifest values ('registerList_de', ?, ?)", (blob if inline else None, "f1"))
        db.commit()
        db.close()
        if not inline:
            (d / "data" / "f1").write_bytes(blob)
        want = [] if n == 3 else [K]
        z = top / "a.zip"
        with zipfile.ZipFile(z, "w") as f:
            for p in (top / "Mi Fitness").rglob("*"):
                f.write(p, p.relative_to(top))
        for way in (top / "Mi Fitness", d / "manifest.sqlite", z):
            assert list(bk.find(way)) == want, (n, way)
print("band_key.py: finds the key in 3 storage forms, as folder, file and zip")

# What the tools and screens tell a person must exist.
app = {p.name: p.read_text() for p in pathlib.Path(__file__).with_name("App").glob("*.swift")}
said = pathlib.Path(__file__).with_name("band_key.py").read_text()
assert "tab Band test, Add a band, Login key" in said and "Set up and test" not in said
assert 'Label("Band test"' in app["EdgeholdApp.swift"] and 'Text("Add a band")' in app["BandScreen.swift"] and '"Login key' in app["BandScreen.swift"]
for name, text in app.items():
    code = "\n".join(line.split("// ")[0] for line in text.splitlines() if not line.strip().startswith("//"))
    assert ".md" not in code, f"{name} sends a phone user to a file in the repository"
    assert not re.search(r'(tell|onStatus)\([^\n;]*\\\((e|error)\b|problem = "[^"]*\\\(', code), f"{name}: a raw error reaches the status line"
assert '"example") as? Bool ?? true' not in app["RecorderModel.swift"]
print("screens: the menus named by band_key.py exist, no repository file is named, no raw error reaches the status line")
