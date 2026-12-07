"""
Offline mock of the Managed Agents API – for testing the UI without an API key or cost.

    python mock_server.py            # listens on http://127.0.0.1:8787/api/v3
    # then in the app sidebar: Advanced → Base URL = http://127.0.0.1:8787/api/v3, any API key

It is NOT a model: every turn plays a short scripted sequence of events that exercises the
same paths as the real API (SSE stream, tool use, requires_action approvals, custom tools,
sub-agent threads, output files, memory stores, dreams).
"""
from __future__ import annotations

import json
import queue
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORT = 8787
PREFIX = "/api/v3"
LOCK = threading.RLock()
DB: dict = {"agents": {}, "envs": {}, "sessions": {}, "files": {}, "stores": {}, "dreams": {}}
def _png(w: int = 160, h: int = 90) -> bytes:
    import struct
    import zlib
    rows = b"".join(b"\x00" + b"".join(bytes((min(255, 40 + x), 120, 220)) for x in range(w)) for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


PNG = _png()


def nid(p: str) -> str:
    return f"{p}-{uuid.uuid4().hex[:12]}"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Session:
    def __init__(self, sid, agent_id, env_id, resources):
        self.id, self.agent_id, self.env_id, self.resources = sid, agent_id, env_id, resources or []
        self.status, self.events, self.subs = "idle", [], []
        self.resume = threading.Event()
        self.reply: dict = {}
        self.threads = [{"id": nid("sthr"), "agent_name": DB["agents"][agent_id]["name"], "parent_thread_id": None,
                         "status": "idle"}]
        self.usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "active_seconds": 0}
        self.interrupted = False
        self.tasks: dict = {}  # background tool tasks (video_generate)

    def emit(self, typ, **fields):
        ev = {"id": nid("sevt"), "type": typ, "processed_at": now(), **fields}
        with LOCK:
            self.events.append(ev)
            for q in list(self.subs):
                q.put(ev)
        time.sleep(0.35)
        return ev


def agent_tools(agent):
    ask, custom = set(), []
    for t in agent.get("tools") or []:
        if t.get("type", "").startswith("agent_toolset"):
            for c in t.get("configs") or []:
                if (c.get("permission_policy") or {}).get("type") == "always_ask":
                    ask.add(c["name"])
        elif t.get("type") == "custom":
            custom.append(t["name"])
    return ask, custom


def wait_reply(s: Session, idle_ev_ids):
    s.status = "idle"
    s.resume.clear()  # clear BEFORE announcing the pause, or a fast reply is lost
    s.emit("session.status_idle", stop_reason={"type": "requires_action", "event_ids": idle_ev_ids})
    s.resume.wait(600)
    s.status = "running"
    s.emit("session.status_running")
    return s.reply


def run_turn(s: Session, text: str):
    agent = DB["agents"][s.agent_id]
    ask, custom = agent_tools(agent)
    main = s.threads[0]["id"]
    s.status = "running"
    s.interrupted = False
    s.emit("session.status_running")
    s.emit("agent.thinking", content=[{"type": "text", "text": f"Planning how to handle: {text[:80]}…"}],
           session_thread_id=main)

    if agent.get("multiagent"):
        for m in agent["multiagent"]["subagents"].get("predefined_agents", []):
            sub = DB["agents"].get(m.get("id"), {"name": "self"})
            th = {"id": nid("sthr"), "agent_name": sub["name"], "parent_thread_id": main, "status": "running"}
            s.threads.append(th)
            s.emit("session.thread_created", session_thread_id=th["id"], agent_name=th["agent_name"],
                   parent_thread_id=main)
            s.emit("agent.thread_message_sent", session_thread_id=main, to_session_thread_id=th["id"],
                   content=[{"type": "text", "text": f"Task for {sub['name']}"}])
        for th in s.threads[1:]:
            s.emit("agent.tool_use", id=nid("sevt"), name="web_search", input={"query": "company profile"},
                   session_thread_id=th["id"])
            s.emit("agent.message", content=[{"type": "text", "text": f"{th['agent_name']} finished its part."}],
                   session_thread_id=th["id"])
            th["status"] = "idle"
            s.emit("session.thread_status_idle", session_thread_id=th["id"])

    if any(t.get("type", "").startswith("agent_toolset_multimodal") for t in agent.get("tools") or []):
        return run_video_turn(s, text)
    if agent.get("name", "").startswith("demo-coder"):
        return run_coding_turn(s, text, ask)

    tool = "web_fetch" if "web_fetch" in ask else "bash"
    tu = s.emit("agent.tool_use", name=tool, input={"url": "https://example.com/report"} if tool == "web_fetch"
                else {"command": "python analyse.py"}, session_thread_id=main,
                evaluated_permission="ask" if tool in ask else "allow")
    allowed = True
    if tool in ask:
        reply = wait_reply(s, [tu["id"]])
        allowed = reply.get("result") == "allow"
    if s.interrupted:
        return finish(s, "Stopped as requested.")
    s.emit("agent.tool_result", tool_use_id=tu["id"], is_error=not allowed,
           content=[{"type": "text", "text": "OK – 42 rows processed" if allowed else "Denied by user"}])

    if custom:
        name = "check_service_status" if "check_service_status" in custom else custom[0]
        cu = s.emit("agent.custom_tool_use", name=name,
                    input={"service": "vpn"} if name == "check_service_status" else
                    {"employee_email": "alex.tan@example.com"}, session_thread_id=main)
        reply = wait_reply(s, [cu["id"]])
        s.emit("agent.thinking", content=[{"type": "text", "text": "Custom tool returned: " +
                                           json.dumps(reply.get("content"))[:120]}], session_thread_id=main)

    with LOCK:  # pretend the agent wrote deliverables to /mnt/session/outputs
        for name, data, mime in (("chart.png", PNG, "image/png"),
                                 ("report.md", f"# Mock report\n\nYou asked: *{text[:200]}*\n".encode(), "text/markdown")):
            fid = nid("file")
            DB["files"][fid] = {"id": fid, "filename": name, "bytes": data, "mime": mime, "scope_id": s.id,
                                "created_at": int(time.time())}
    finish(s, f"**Mock answer.** I handled your request: _{text[:120]}_\n\n| item | value |\n|---|---|\n| rows | 42 |")


MOCK_PATCH = """diff --git a/shop/app.py b/shop/app.py
--- a/shop/app.py
+++ b/shop/app.py
@@ -8,6 +8,10 @@ def create_app():
     app = Flask(__name__)
     carts = {}
 
+    @app.get("/health")
+    def health():
+        return jsonify(status="ok", products=len(PRODUCTS))
+
     @app.get("/products")
     def list_products():
diff --git a/tests/test_api.py b/tests/test_api.py
--- a/tests/test_api.py
+++ b/tests/test_api.py
@@ -30,3 +30,9 @@
+
+
+def test_health(client):
+    resp = client.get("/health")
+    assert resp.status_code == 200
+    assert resp.get_json()["status"] == "ok"
"""


def run_coding_turn(s: Session, text: str, ask: set):
    """Scripted coding turn: set up the project (first turn only), edit, run pytest, write changes.patch + summary.md."""
    main = s.threads[0]["id"]
    first = not getattr(s, "coded", False)
    s.coded = True
    steps = []
    if first:
        steps += [("bash", {"command": "mkdir -p /workspace/project && cd /workspace/project && "
                                       "unzip -q /mnt/session/uploads/project/project.zip && git init -q && git add -A && "
                                       "git commit -qm baseline && git tag baseline"}, "ok"),
                  ("bash", {"command": "cd /workspace/project && pip install -q -r requirements.txt"},
                   "Successfully installed flask pytest"),
                  ("bash", {"command": "cd /workspace/project && python -m pytest -q"}, "9 passed in 0.41s")]
    steps += [("grep", {"pattern": "def ", "path": "/workspace/project/shop"}, "shop/app.py, shop/cart.py"),
              ("read", {"file_path": "/workspace/project/shop/app.py"}, "(file contents)"),
              ("edit", {"file_path": "/workspace/project/shop/app.py"}, "edited"),
              ("edit", {"file_path": "/workspace/project/tests/test_api.py"}, "edited"),
              ("bash", {"command": "cd /workspace/project && python -m pytest -q"}, "10 passed in 0.44s"),
              ("bash", {"command": "cd /workspace/project && git add -A && "
                                   "git diff --cached baseline > /mnt/session/outputs/changes.patch"}, "ok"),
              ("write", {"file_path": "/mnt/session/outputs/summary.md"}, "written")]
    for name, inp, out in steps:
        if s.interrupted:
            return finish(s, "Stopped as requested.")
        tu = s.emit("agent.tool_use", name=name, input=inp, session_thread_id=main,
                    evaluated_permission="ask" if name in ask else "allow")
        ok = True
        if name in ask:
            ok = wait_reply(s, [tu["id"]]).get("result") == "allow"
        s.emit("agent.tool_result", tool_use_id=tu["id"], is_error=not ok,
               content=[{"type": "text", "text": out if ok else "Denied by user"}])
    summary = (f"# Summary (mock)\n\nTask: *{text[:200]}*\n\n## What I changed\n- Added `GET /health`\n"
               "- Added a test\n\n## Files touched\n- shop/app.py\n- tests/test_api.py\n\n"
               "## Tests\n`python -m pytest -q` → 10 passed\n\n## Notes for the reviewer\n- This is mock output.\n")
    with LOCK:  # replace earlier outputs, like the real agent overwriting the same paths
        for k in [k for k, f in DB["files"].items() if f.get("scope_id") == s.id]:
            DB["files"].pop(k)
        for name, data, mime in (("changes.patch", MOCK_PATCH.encode(), "text/x-diff"),
                                 ("summary.md", summary.encode(), "text/markdown")):
            fid = nid("file")
            DB["files"][fid] = {"id": fid, "filename": name, "bytes": data, "mime": mime, "scope_id": s.id,
                                "created_at": int(time.time())}
    finish(s, "**Mock result.**\n- Added `GET /health` in `shop/app.py`\n- Added `test_health`\n"
              "- Tests: **10 passed**\n- Diff: `changes.patch`, notes: `summary.md`")


def run_video_turn(s: Session, text: str):
    """Scripted Seedance-agent turn: storyboard -> image_generate -> video_generate (background task) -> done."""
    main = s.threads[0]["id"]
    s.emit("agent.tool_use", name="write", input={"file_path": "/mnt/session/outputs/storyboard.md"},
           session_thread_id=main)
    s.emit("agent.tool_result", tool_use_id="x", content=[{"type": "text", "text": "written"}])
    s.emit("agent.tool_use", name="image_generate", input={"prompt": "keyframe: can on rooftop at sunrise"},
           session_thread_id=main)
    tid = f"task-{uuid.uuid4().hex[:8]}"
    now_ms = int(time.time() * 1000)
    task = {"task_id": tid, "tool": {"name": "video_generate", "tool_use_id": "tu1", "description": "shot 1"},
            "session_id": s.id, "state": "queued", "summary": "Seedance 2.5 · 5s · 9:16", "created_at": now_ms}
    s.tasks[tid] = task
    s.emit("agent.tool_use", name="video_generate", input={"prompt": "slow push-in on the can, sunrise", "ratio": "9:16",
                                                          "duration": 5}, session_thread_id=main)
    s.emit("agent.tool_result", tool_use_id="tu1", content=[{"type": "text", "text": f"submitted task {tid}"}])
    for state in ("running", "running", "running", "succeeded"):
        time.sleep(2)
        task["state"] = state
    vid = nid("file")
    with LOCK:
        DB["files"][vid] = {"id": vid, "filename": "final.mp4", "bytes": b"\x00" * 64, "mime": "video/mp4",
                            "scope_id": s.id, "created_at": int(time.time())}
        sb = nid("file")
        DB["files"][sb] = {"id": sb, "filename": "storyboard.md", "bytes": b"# Storyboard (mock)\n| shot | prompt |\n|---|---|\n| 1 | can at sunrise |",
                           "mime": "text/markdown", "scope_id": s.id, "created_at": int(time.time())}
    task["result"] = {"status": "ok", "content": "done",
                      "meta_info": {"video_url": f"http://127.0.0.1:{PORT}/download/{vid}"}}
    task["finished_at"] = int(time.time() * 1000)
    s.emit("agent.tool_use", name="read", input={"file_path": "task result"}, session_thread_id=main)
    finish(s, "**Mock video produced.** Storyboard: 1 shot, 5s, 9:16. Files: storyboard.md, final.mp4")


def finish(s: Session, msg: str):
    s.emit("agent.message", content=[{"type": "text", "text": msg}], session_thread_id=s.threads[0]["id"])
    s.usage["input_tokens"] += 1234
    s.usage["output_tokens"] += 321
    s.usage["active_seconds"] += 5
    s.emit("session.thread_status_idle", session_thread_id=s.threads[0]["id"])
    s.emit("session.usage", usage=dict(s.usage))
    s.status = "idle"
    s.emit("session.status_idle", stop_reason={"type": "end_turn"})


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _route(self, method):
        u = urlparse(self.path)
        p, qs = u.path, {k: v[0] for k, v in parse_qs(u.query).items()}
        if p.startswith("/download/"):
            f = DB["files"][p.split("/")[-1]]
            self.send_response(200)
            self.send_header("Content-Type", f["mime"])
            self.send_header("Content-Length", str(len(f["bytes"])))
            self.end_headers()
            self.wfile.write(f["bytes"])
            return
        if not p.startswith(PREFIX):
            return self._json(404, {"error": {"message": "not found"}})
        if not (self.headers.get("Authorization") or "").startswith("Bearer "):
            return self._json(401, {"error": {"code": "Unauthorized", "message": "missing key"}})
        parts = p[len(PREFIX):].strip("/").split("/")
        raw = self._body() if method in ("POST", "PUT") else b""
        ctype = self.headers.get("Content-Type", "")
        body = json.loads(raw or b"{}") if "json" in ctype else {}
        r0 = parts[0]

        if r0 == "agents":
            if method == "POST" and len(parts) == 1:
                a = {**body, "id": nid("agent"), "version": 1, "type": "agent", "created_at": now()}
                DB["agents"][a["id"]] = a
                return self._json(200, a)
            if method == "DELETE":
                DB["agents"].pop(parts[1], None)
                return self._json(200, {})
            return self._json(200, DB["agents"][parts[1]])
        if r0 == "environments":
            if method == "POST":
                e = {**body, "id": nid("env")}
                DB["envs"][e["id"]] = e
                return self._json(200, e)
            if method == "DELETE":
                return self._json(200, {})
            return self._json(200, {"data": list(DB["envs"].values())[: int(qs.get("limit", 20))]})
        if r0 == "files":
            if method == "POST":
                m = re.search(rb'filename="([^"]+)"', raw)
                fid = nid("file")
                DB["files"][fid] = {"id": fid, "filename": (m.group(1).decode() if m else "upload"), "bytes": b"",
                                    "mime": "text/csv", "scope_id": None}
                return self._json(200, {"id": fid})
            def fobj(f):
                return {"id": f["id"], "object": "file", "filename": f["filename"], "bytes": len(f["bytes"]),
                        "mime_type": f["mime"], "status": "active", "created_at": f.get("created_at", 0),
                        "download_url": f"http://127.0.0.1:{PORT}/download/{f['id']}"}
            if len(parts) == 2:  # GET /files/{id}
                return self._json(200, fobj(DB["files"][parts[1]]))
            # GET /files: real API pages with after=<last_id> / has_more. Page size forced to 1
            # here so the client's pagination loop is exercised.
            items = [fobj(f) for f in DB["files"].values() if f["scope_id"] == qs.get("scope_id")]
            items.sort(key=lambda f: f["created_at"], reverse=True)
            ids = [f["id"] for f in items]
            start = ids.index(qs["after"]) + 1 if qs.get("after") in ids else 0
            page = items[start:start + 1]
            return self._json(200, {"object": "list", "data": page, "has_more": start + 1 < len(items),
                                    "first_id": page[0]["id"] if page else None,
                                    "last_id": page[-1]["id"] if page else None})
        if r0 == "sessions":
            if method == "POST" and len(parts) == 1:
                s = Session(nid("sesn"), body["agent"] if isinstance(body["agent"], str) else body["agent"]["id"],
                            body["environment_id"], body.get("resources"))
                DB["sessions"][s.id] = s
                return self._json(200, {"id": s.id, "type": "session", "status": "idle", "resources": s.resources})
            s: Session = DB["sessions"][parts[1]]
            if len(parts) == 2:
                if method == "DELETE":
                    DB["sessions"].pop(s.id)
                    return self._json(200, {})
                return self._json(200, {"id": s.id, "status": s.status, "usage": s.usage})
            sub = parts[2]
            if sub == "threads":
                return self._json(200, {"data": s.threads})
            if sub == "tasks":
                if len(parts) == 3:
                    return self._json(200, {"items": [{k: v for k, v in t.items() if k != "result"}
                                                      for t in s.tasks.values()], "next_cursor": None})
                return self._json(200, s.tasks[parts[3]])
            if sub == "events" and len(parts) == 4 and parts[3] == "stream":
                return self._stream(s)
            if sub == "events" and method == "GET":
                return self._json(200, {"data": s.events})
            if sub == "events" and method == "POST":
                accepted = []
                for ev in body.get("events", []):
                    ev = {**ev, "id": nid("sevt"), "processed_at": now()}
                    accepted.append(ev)
                    with LOCK:
                        s.events.append(ev)
                    t = ev["type"]
                    if t == "user.message":
                        txt = " ".join(b.get("text", "") for b in ev.get("content", []))
                        threading.Thread(target=run_turn, args=(s, txt), daemon=True).start()
                    elif t in ("user.tool_confirmation", "user.custom_tool_result"):
                        s.reply = ev
                        s.resume.set()
                    elif t == "user.interrupt":
                        s.interrupted = True
                        s.reply = {"result": "deny"}
                        s.resume.set()
                        if s.status == "idle":
                            threading.Thread(target=lambda: s.emit("session.status_idle",
                                                                   stop_reason={"type": "end_turn"}), daemon=True).start()
                return self._json(200, {"data": accepted})
        if r0 == "memory_stores":
            if len(parts) == 1 and method == "POST":
                ms = {"id": nid("memstore"), "name": body.get("name"), "memories": {}}
                DB["stores"][ms["id"]] = ms
                return self._json(200, {"id": ms["id"], "name": ms["name"]})
            ms = DB["stores"].setdefault(parts[1], {"id": parts[1], "memories": {}})
            if len(parts) == 2:
                return self._json(200, {"id": ms["id"]})
            if len(parts) == 3:
                if method == "POST":
                    if not (body.get("path", "").startswith("/") and body["path"].endswith((".md", ".txt"))):
                        return self._json(400, {"error": {"code": "InvalidParameter",
                                                          "message": "path must start with / and end with .md or .txt"}})
                    m = {"id": nid("mem"), "type": "memory", "path": body["path"], "content": body["content"]}
                    ms["memories"][m["id"]] = m
                    return self._json(200, m)
                return self._json(200, {"data": [{k: v for k, v in m.items() if k != "content"}
                                                 for m in ms["memories"].values()]})
            if method == "DELETE":
                ms["memories"].pop(parts[3], None)
                return self._json(200, {})
            return self._json(200, ms["memories"][parts[3]])
        if r0 == "dreams":
            if method == "POST":
                kinds = sorted(i.get("type") for i in body.get("inputs", []))
                if kinds != ["memory_store", "sessions"] or not isinstance(body.get("model"), str):
                    return self._json(400, {"error": {"code": "InvalidParameter", "message":
                                                      "inputs needs one memory_store and one sessions item; model is a string"}})
                out = nid("memstore")
                DB["stores"][out] = {"id": out, "memories": {"m1": {"id": "m1", "type": "memory", "path": "/profile.md",
                                                                    "content": "# Consolidated profile (mock)"}}}
                d = {"id": nid("dream"), "status": "pending", "polls": 0,
                     "outputs": [{"type": "memory_store", "memory_store_id": out}]}
                DB["dreams"][d["id"]] = d
                return self._json(200, d)
            d = DB["dreams"][parts[1]]
            d["polls"] += 1
            d["status"] = "completed" if d["polls"] >= 2 else "running"
            return self._json(200, d)
        return self._json(404, {"error": {"message": f"no route {p}"}})

    def _stream(self, s: Session):
        q: queue.Queue = queue.Queue()
        with LOCK:
            s.subs.append(q)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(b": ready\n\n")
            self.wfile.flush()
            while True:
                try:
                    ev = q.get(timeout=15)
                    self.wfile.write(f"event: message\ndata: {json.dumps(ev)}\n\n".encode())
                except queue.Empty:
                    self.wfile.write(b": keepalive\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            with LOCK:
                if q in s.subs:
                    s.subs.remove(q)
            self.close_connection = True

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")

    def do_DELETE(self):
        self._route("DELETE")


if __name__ == "__main__":
    print(f"Mock Managed Agents API on http://127.0.0.1:{PORT}{PREFIX}")
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
