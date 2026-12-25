"""The one door between the page and the Python analysis. The same function runs on the desk, so both can be compared.

analyse_bytes(data, name, history_json) -> JSON text, always, whatever is in the file:
  {"ok": true, "reports": [RunReport...], "cards": [ReviewCard...], "message": "", "engine": {...}}
  {"ok": false, "error": "one sentence for the skier", "detail": "for a bug report", "engine": {...}}
One file may hold several runs. No runs in a good file is not an error: ok is true, reports is empty and message says why.
"""
import importlib
import json
import sys
import traceback

import numpy as np

from edgehold.analysis import pipeline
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


def _plain_card(report, history=()):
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


def analyse_bytes(data, name="", history_json="[]"):
    try:
        b = data if isinstance(data, (bytes, bytearray)) else data.to_bytes()  # a JavaScript Uint8Array has to_bytes()
        history = [run_report(json.dumps(r)) for r in json.loads(history_json)]
        reports, message = pipeline.analyse_bytes(b, history)
        if not reports:
            try:
                read_skr(b)
            except Exception as e:  # not readable at all, as against readable but without a run
                return _no("This file is empty." if not b else "This is not an Edgehold recording, or its beginning is damaged.", f"{type(e).__name__}: {e}")
        cards = [CARD(r, history + reports[:i]) for i, r in enumerate(reports)]
        plain = lambda x: [json.loads(to_json(v)) for v in x]
        return json.dumps({"ok": True, "reports": plain(reports), "cards": plain(cards), "message": message, "engine": versions()}, allow_nan=False)
    except Exception as e:  # a skier on a chairlift gets a sentence, never a stack trace
        return _no("The analysis stopped on this recording. The file is safe; export it to report the problem.", f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}")
