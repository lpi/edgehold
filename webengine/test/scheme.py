#!/usr/bin/env python3
"""The iPhone arrangement as closely as Linux allows: WebKit (GTK build from Playwright) loads the review page and the engine from edgehold://app/...
through a scheme handler, as the app's WebReview.swift does. No web server and no network are involved.

    xvfb-run -a python3 webengine/test/scheme.py PATH_TO/minibrowser-gtk [recording.skr ...]

Success: the page reports each recording as analysed and hands over the library. WKWebView is a different wrapper around the same engine: an iPhone can still differ.
"""
import ctypes as C
import json
import os
import pathlib
import sys
import time
import urllib.parse

ROOT = pathlib.Path(os.environ.get("EDGEHOLD_ROOT") or pathlib.Path(__file__).resolve().parents[2]).resolve()  # ios/Web tests exactly what the app will contain
W = pathlib.Path(sys.argv[1]).resolve()
ENV = dict(WEBKIT_EXEC_PATH=str(W / "bin"), WEBKIT_INJECTED_BUNDLE_PATH=str(W / "lib"), LD_LIBRARY_PATH=f"{W}/lib:{W}/sys/lib", GSK_RENDERER="cairo", LIBGL_ALWAYS_SOFTWARE="1", NO_AT_BRIDGE="1")
if os.environ.get("WEBKIT_EXEC_PATH") != ENV["WEBKIT_EXEC_PATH"]:  # the loader reads these at start
    os.execve(sys.executable, [sys.executable, *sys.argv], {**os.environ, **ENV})

gtk, wk, jsc = (C.CDLL(n, mode=C.RTLD_GLOBAL) for n in ("libgtk-4.so.1", "libwebkitgtk-6.0.so.4", "libjavascriptcoregtk-6.0.so.1"))
soup = C.CDLL("libsoup-3.0.so.0", mode=C.RTLD_GLOBAL)
P, S = C.c_void_p, C.c_char_p


def f(name, res, *args, lib=gtk):
    g = getattr(lib, name)
    g.restype, g.argtypes = res, args
    return g


files = [pathlib.Path(a) for a in sys.argv[2:]] or [ROOT / "fixtures/linked_turns.skr"]
MIME = {".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm"}
asked, told, t0 = [], [], time.time()


def answer(path):
    if path == "/library.json":
        return b"[]", "application/json"
    if path == "/recordings.json":
        return json.dumps([dict(name=p.name, size=p.stat().st_size, incomplete=False) for p in files]).encode(), "application/json"
    if path.startswith("/recordings/"):
        return next(p for p in files if p.name == path[12:]).read_bytes(), "application/octet-stream"
    p = (ROOT / path.lstrip("/")).resolve()
    if ROOT not in p.parents or p.relative_to(ROOT).parts[0] not in ("web", "webengine"):
        raise FileNotFoundError(path)
    b = p.read_bytes()
    if path == "/web/index.html":
        b = b.replace(b"</body>", b'<script type="module" src="../webengine/phone.js"></script></body>')
    return b, MIME.get(p.suffix, "application/octet-stream")


@C.CFUNCTYPE(None, P, P)
def on_request(req, _):
    path = urllib.parse.unquote(urllib.parse.urlparse(f("webkit_uri_scheme_request_get_uri", S, P, lib=wk)(req).decode()).path)
    try:
        body, mime = answer(path)
        code = 200
    except (OSError, StopIteration):
        body, mime, code = b"", "text/plain", 404
    asked.append((path, code, len(body)))
    b = f("g_bytes_new", P, S, C.c_size_t)(body, len(body))
    st = f("g_memory_input_stream_new_from_bytes", P, P)(b)
    r = f("webkit_uri_scheme_response_new", P, P, C.c_int64, lib=wk)(st, len(body))
    f("webkit_uri_scheme_response_set_status", None, P, C.c_uint, S, lib=wk)(r, code, None)
    f("webkit_uri_scheme_response_set_content_type", None, P, S, lib=wk)(r, mime.encode())
    if not os.environ.get("NO_HEADERS"):  # the app sends HTTPURLResponse for the same reason: without a real Content-Type header WebAssembly refuses to stream
        h = f("soup_message_headers_new", P, C.c_int, lib=soup)(1)
        f("soup_message_headers_append", None, P, S, S, lib=soup)(h, b"Content-Type", mime.encode())
        f("webkit_uri_scheme_response_set_http_headers", None, P, P, lib=wk)(r, h)
    f("webkit_uri_scheme_request_finish_with_response", None, P, P, lib=wk)(req, r)


@C.CFUNCTYPE(None, P, P, P)
def on_message(_, value, __):
    told.append(json.loads(f("jsc_value_to_json", S, P, C.c_uint, lib=jsc)(value, 0)))
    m = told[-1]
    print(f"{time.time() - t0:6.1f} s  {m['op']:9s}", m.get("text") or m.get("name") or f"{len(m.get('files', ''))} characters", m.get("detail", ""), flush=True)


if not f("gtk_init_check", C.c_int)():
    sys.exit("no display: run under xvfb-run")
f("webkit_web_context_register_uri_scheme", None, P, S, C.c_void_p, P, P, lib=wk)(f("webkit_web_context_get_default", P, lib=wk)(), b"edgehold", C.cast(on_request, P), None, None)
view = f("webkit_web_view_new", P, lib=wk)()
ucm = f("webkit_web_view_get_user_content_manager", P, P, lib=wk)(view)
f("g_signal_connect_data", C.c_ulong, P, S, P, P, P, C.c_int)(ucm, b"script-message-received::edgehold", C.cast(on_message, P), None, None, 0)
f("webkit_user_content_manager_register_script_message_handler", C.c_int, P, S, S, lib=wk)(ucm, b"edgehold", None)
settings = f("webkit_web_view_get_settings", P, P, lib=wk)(view)
f("webkit_settings_set_enable_write_console_messages_to_stdout", None, P, C.c_int, lib=wk)(settings, 1)
win = f("gtk_window_new", P)()
f("gtk_window_set_child", None, P, P)(win, view)
f("gtk_window_present", None, P)(win)
f("webkit_web_view_load_uri", None, P, S, lib=wk)(view, b"edgehold://app/web/index.html")
step = f("g_main_context_iteration", C.c_int, P, C.c_int)
done = lambda: [m for m in told if m["op"] == "analysed"]
while time.time() - t0 < float(os.environ.get("LIMIT", 400)) and len(done()) < len(files):
    step(None, 0) or time.sleep(0.005)
bad = [a for a in asked if a[1] != 200]
runs = [len(x["reports"]) for m in told if m["op"] == "save" for x in json.loads(m["files"])][-len(files):]
print(*asked, sep="\n") if len(done()) < len(files) else None
print(f"{len(asked)} addresses asked through the scheme, not found: {bad}; runs per file: {runs}")
sys.exit(0 if len(done()) == len(files) and all(m["ok"] for m in done()) and not bad else 1)
