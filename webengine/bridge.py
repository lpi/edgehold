"""The one door between the page and the Python analysis. The same function runs on the desk, so both can be compared.

analyse_bytes(data, name, history_json, waiting) -> JSON text, always, whatever is in the file:
  {"ok": true, "reports": [RunReport...], "cards": [ReviewCard...], "message": "", "example": false, "engine": {...}}
  {"ok": false, "error": "one sentence for the skier", "detail": "for a bug report", "engine": {...}}
One file may hold several runs. No runs in a good file is not an error: ok is true, reports is empty and message says why.
history: the skier's other own runs, in any order; only those from before this recording count. waiting: part of the recording is still on its way, so the coach holds its advice.
example: the header says source "example". Such a recording is compared with nothing, and the caller keeps it out of every history.

compare(reports_json, cards_json, start) -> {"ok": true, "reports": [...], "cards": [...]}: all own runs, oldest first. From the run with id start on, each is compared again with the runs
before it, because an older recording came in late or a run got another name. The numbers of a run stay; only changes, levels, steeper and the card are new. Cards that wait go on waiting.
"""
import datetime
import importlib
import json
import sys
import traceback

import numpy as np

from edgehold.analysis import metrics, pipeline, turns
from edgehold.recording import read_skr
from edgehold.report import ReviewCard, run_report, to_json


def _coach():
    """card(report, history) from the coach, or a plain status card until that part exists. A coach that is there but broken is an error, not a reason for a stand-in."""
    try:
        return importlib.import_module("edgehold.coach.cards").card, "edgehold.coach"
    except ModuleNotFoundError as e:
        if e.name != "edgehold.coach.cards":
            raise
        return _plain_card, "none yet"


def _plain_card(report, history=(), *, waiting=False):
    if waiting:
        return ReviewCard(report.run_id, "waiting", "waiting", "Waiting for the rest of this run.", "")
    n, d = report.metrics.get("turn_count"), report.metrics.get("turn_duration_s")
    seen = f"{n.value:.0f} turns" if n and n.valid else ""
    if seen and d and d.valid:
        seen += f", about {d.value:.1f} s each"
    return ReviewCard(report.run_id, "steady", "no_coach", "Your run is ready to look at.", seen + "." if seen else "", trace_mode="paired" if len(report.traces) > 1 else "single" if report.traces else "timing",
                      footer="Advice is not part of this build.")


CARD, COACH = _coach()


def versions():
    return {"python": sys.version.split()[0], "numpy": np.__version__, "coach": COACH}


def _no(error, detail=""):
    return json.dumps({"ok": False, "error": error, "detail": detail, "engine": versions()})


def _plain(x):
    return [json.loads(to_json(v)) for v in x]


def _source(b):
    try:
        return read_skr(b).head.get("source", "")
    except Exception:  # the analysis explains what is wrong with the file
        return ""


def analyse_bytes(data, name="", history_json="[]", waiting=False):
    try:
        b = data if isinstance(data, (bytes, bytearray)) else data.to_bytes()  # a JavaScript Uint8Array has to_bytes()
        example = _source(b) == "example"
        history = [] if example else sorted((run_report(json.dumps(r)) for r in json.loads(history_json)), key=lambda r: r.t0_utc)
        reports, message = pipeline.analyse_bytes(b, history)
        if reports and any(h.t0_utc > reports[0].t0_utc for h in history):  # opened after a later run: that one is no history
            history = [h for h in history if h.t0_utc <= reports[0].t0_utc]
            reports, message = pipeline.analyse_bytes(b, history)
        if not reports:
            try:
                read_skr(b)
            except Exception as e:  # not readable at all, as against readable but without a run
                return _no("This file is empty." if not b else "This is not an Edgehold recording, or its beginning is damaged.", f"{type(e).__name__}: {e}")
        cards = [CARD(r, history + reports[:i], waiting=bool(waiting)) for i, r in enumerate(reports)]
        return json.dumps({"ok": True, "reports": _plain(reports), "cards": _plain(cards), "message": message, "example": example, "engine": versions()}, allow_nan=False)
    except Exception as e:  # a skier on a chairlift gets a sentence, never a stack trace
        return _no("The analysis stopped on this recording. The file is safe; export it to report the problem.", f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}")


def _seconds(r):
    return datetime.datetime.fromisoformat(r.t0_utc.replace("Z", "+00:00")).timestamp()


def _name_descent(r, last):
    """As pipeline._descent does while reading a file. A name given then is a run number, and numbers repeat after a deletion or when files are opened out of order;
    two runs with one name would count as one."""
    r.descent = r.run_id
    if last and last.t0_utc and r.t0_utc:
        pause = _seconds(r) - _seconds(last) - last.duration_s
        climb = r.height[0] - last.height[1] if r.height and last.height else None
        if -2 < pause < pipeline.SAME_DAY and turns.same_descent(climb, pause):
            r.descent = last.descent or last.run_id


def compare(reports_json, cards_json, start):
    try:
        reports, cards = [run_report(json.dumps(r)) for r in json.loads(reports_json)], json.loads(cards_json)
        at = [r.run_id for r in reports].index(start)
        for i in range(at, len(reports)):
            _name_descent(reports[i], reports[i - 1] if i else None)
            reports[i] = metrics.against(reports[i], reports[:i])
            if cards[i]["state"] != "waiting":
                cards[i] = _plain([CARD(reports[i], reports[:i])])[0]
        return json.dumps({"ok": True, "reports": _plain(reports), "cards": cards}, allow_nan=False)
    except Exception as e:
        return _no("The later runs could not be compared again.", f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}")
