# bandtool

Tests one or two Xiaomi Smart Band 10 as motion sensors from a Linux computer with Bluetooth LE. **Untested on hardware: no band has been connected yet.**
The page to follow when a band arrives is [docs/streams/band-desk.md](../docs/streams/band-desk.md).

```
cd bandtool
uv sync
.venv/bin/python -m bandtool bench --fake --fast      # everything with a pretend band, about half a minute
.venv/bin/python -m pytest -q                         # the tests, a few minutes
```

| Command | Does |
|---|---|
| `scan` | lists bands in sight |
| `check` | logs in, reads battery and firmware, leaves. Opens no workout |
| `bench` | walks through the desk test and writes the report. `--long 60` adds an hour for battery and clock |
| `record --minutes 30` | records without steps |
| `close` | ends a workout that a crash left open on the band |
| `report FILES` | the report again, from `.npz`, from `.sbrl` with the key, or from the iPhone app's raw `.csv` |

`--band left=KEYFILE --band right=KEYFILE` uses two bands at once. `python -m fakeband` makes this computer play a band over real Bluetooth, to try the iPhone app
without a band (whether an iPhone connects to it is untested).

| Folder | Holds |
|---|---|
| `bandtool/` | `wire` bytes and login, `allow` the list of messages that may be sent, `link` the conversation, `radio` BlueZ, `run` keeps it going, `rawlog`, `timeline` which sample is which when stamps jitter and samples are lost, `decode` to samples and `.skr`, `measure` and `bench` the report, `keyfile` |
| `fakeband/` | the pretend band. Shares no code with `bandtool` |
| `mac/get_band_key.py` | takes the key out of the Mi Fitness export on a Mac |
| `vectors/` | byte vectors swapped with the iPhone app, and expected values from freeband. `same_file.json`: hard streams and the file both programs must make of them. `skis.py`: two pretend bands on drawn skis |

Files of a run: `left.sbrl` is everything as it crossed the radio, still encrypted (format in `rawlog.py`), `left.npz` the decoded samples, `bench.skr` both bands for the
analysis (fitted sample times; the file's range is 32 g and 4000 deg/s, not the band's), `report.txt` and `report.json`. All are readable by your account only. Do not commit or publish `.sbrl` files: the band's encryption is weak.
