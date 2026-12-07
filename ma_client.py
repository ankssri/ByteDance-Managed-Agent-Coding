"""
Thin REST client for BytePlus ModelArk Managed Agents.

Everything goes over plain HTTPS + JSON (and Server-Sent Events for the live
stream), so there is no SDK dependency. The API key is passed in at runtime —
it is never read from or written to disk by this module.

Concepts (see README):
  Agent        – reusable, versioned definition (model, system prompt, tools…)
  Environment  – sandbox configuration (network, pre-installed packages…)
  Session      – one running instance of an agent inside an environment
  Events       – the messages exchanged with a session (user.*, agent.*, session.*)
"""
from __future__ import annotations

import json
import queue
import threading
import time
from typing import Any, Iterator

import httpx

DEFAULT_BASE_URL = "https://ark.ap-southeast.bytepluses.com/api/v3"

# Built-in toolset: bash, read, write, edit, glob, grep, web_fetch, web_search
TOOLSET = "agent_toolset_20260916"

DREAM_TERMINAL = {"completed", "failed", "canceled"}


class ArkError(Exception):
    """Raised when the API returns HTTP >= 400."""

    def __init__(self, status: int, body: Any, method: str = "", path: str = ""):
        self.status = status
        self.body = body
        self.method = method
        self.path = path
        super().__init__(f"{method} {path} -> HTTP {status}: {body}")

    @property
    def message(self) -> str:
        b = self.body
        if isinstance(b, dict):
            err = b.get("error") or b
            if isinstance(err, dict):
                return f"{err.get('code') or err.get('type') or ''} {err.get('message') or ''}".strip() or str(b)
        return str(b)


def user_message(text: str, extra_blocks: list[dict] | None = None) -> dict:
    """Build a `user.message` event with a text block (+ optional image/document blocks)."""
    content = [{"type": "text", "text": text}]
    if extra_blocks:
        content.extend(extra_blocks)
    return {"type": "user.message", "content": content}


class ManagedAgentsClient:
    def __init__(self, api_key: str, base_url: str = DEFAULT_BASE_URL, timeout: float = 60.0):
        if not api_key:
            raise ValueError("An API key is required")
        self.base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._http = httpx.Client(base_url=self.base_url, headers=self._headers, timeout=timeout)

    # ------------------------------------------------------------------ core
    def _req(self, method: str, path: str, *, json_body: Any = None, params: dict | None = None,
             files: Any = None, data: Any = None) -> dict:
        r = self._http.request(method, path, json=json_body, params=params, files=files, data=data)
        if r.status_code >= 400:
            try:
                body = r.json()
            except ValueError:
                body = r.text
            raise ArkError(r.status_code, body, method, path)
        if r.status_code == 204 or not r.content:
            return {}
        try:
            body = r.json()
        except ValueError:
            return {"raw": r.text}
        return body if body is not None else {}

    def _paginate(self, path: str, params: dict | None = None, max_pages: int = 50) -> Iterator[dict]:
        """Follow `next_page` tokens; yields the items of each page's `data` array."""
        params = dict(params or {})
        for _ in range(max_pages):
            page = self._req("GET", path, params=params) or {}
            for item in page.get("data") or page.get("items") or []:
                yield item
            nxt = page.get("next_page")
            if not nxt:
                return
            params["page"] = nxt

    # ---------------------------------------------------------------- agents
    def create_agent(self, body: dict) -> dict:
        return self._req("POST", "/agents", json_body=body)

    def get_agent(self, agent_id: str) -> dict:
        return self._req("GET", f"/agents/{agent_id}")

    def list_agents(self, max_pages: int = 20) -> list[dict]:
        return list(self._paginate("/agents", {"limit": 100}, max_pages=max_pages))

    def list_memory_stores(self, max_pages: int = 10) -> list[dict]:
        return list(self._paginate("/memory_stores", {"limit": 100}, max_pages=max_pages))

    def list_agent_sessions(self, agent_id: str, limit: int = 20) -> list[dict]:
        page = self._req("GET", "/sessions", params={"agent_id": agent_id, "limit": limit})
        return page.get("data") or []

    # ----------------------------------------------------- background tasks
    def list_tasks(self, session_id: str, limit: int = 50) -> list[dict]:
        """Background tool tasks (bash / video_generate). Uses cursor pagination."""
        page = self._req("GET", f"/sessions/{session_id}/tasks", params={"limit": limit})
        return page.get("items") or page.get("data") or []

    def get_task(self, session_id: str, task_id: str) -> dict:
        return self._req("GET", f"/sessions/{session_id}/tasks/{task_id}")

    def delete_agent(self, agent_id: str) -> dict:
        return self._req("DELETE", f"/agents/{agent_id}")

    # ---------------------------------------------------------- environments
    def create_environment(self, name: str, config: dict, description: str = "") -> dict:
        body = {"name": name, "config": config}
        if description:
            body["description"] = description
        return self._req("POST", "/environments", json_body=body)

    def list_environments(self, limit: int = 1) -> dict:
        return self._req("GET", "/environments", params={"limit": limit})

    def delete_environment(self, env_id: str) -> dict:
        return self._req("DELETE", f"/environments/{env_id}")

    # -------------------------------------------------------------- sessions
    def create_session(self, agent: str | dict, environment_id: str, *, title: str | None = None,
                       resources: list[dict] | None = None, vault_ids: list[str] | None = None) -> dict:
        body: dict[str, Any] = {"agent": agent, "environment_id": environment_id}
        if title:
            body["title"] = title
        if resources:
            body["resources"] = resources
        if vault_ids:
            body["vault_ids"] = vault_ids
        return self._req("POST", "/sessions", json_body=body)

    def get_session(self, session_id: str) -> dict:
        return self._req("GET", f"/sessions/{session_id}")

    def delete_session(self, session_id: str) -> dict:
        return self._req("DELETE", f"/sessions/{session_id}")

    def list_threads(self, session_id: str) -> list[dict]:
        return list(self._paginate(f"/sessions/{session_id}/threads", {"limit": 100}, max_pages=5))

    def send_events(self, session_id: str, events: list[dict]) -> dict:
        return self._req("POST", f"/sessions/{session_id}/events", json_body={"events": events})

    def iter_events(self, session_id: str) -> Iterator[dict]:
        """Full persisted history of a session (oldest first)."""
        yield from self._paginate(f"/sessions/{session_id}/events", {"limit": 200, "order": "asc"})

    # ----------------------------------------------------------------- files
    def upload_file(self, filename: str, content: bytes, mime: str = "application/octet-stream") -> dict:
        return self._req("POST", "/files", data={"purpose": "agent"}, files={"file": (filename, content, mime)})

    def list_session_outputs(self, session_id: str, max_pages: int = 5) -> list[dict]:
        """Files the agent wrote to /mnt/session/outputs/ in this session.
        The Files API paginates with `after=<last_id>` / `has_more` (unlike the agent APIs)."""
        params: dict[str, Any] = {"scope_id": session_id, "purpose": "agent", "limit": 100}
        out: list[dict] = []
        for _ in range(max_pages):
            page = self._req("GET", "/files", params=params) or {}  # API returns `null` when there are no files
            out.extend(page.get("data") or [])
            if not page.get("has_more") or not page.get("last_id"):
                break
            params["after"] = page["last_id"]
        return out

    def get_file(self, file_id: str) -> dict:
        return self._req("GET", f"/files/{file_id}")

    def download_file(self, f: dict) -> bytes:
        """Download via the file's presigned `download_url` (valid 24h). If it is missing or
        expired, re-read the file object to get a fresh one."""
        url = f.get("download_url")
        if not url and f.get("id"):
            url = self.get_file(f["id"]).get("download_url")
        if not url:
            raise ArkError(404, "file has no download_url (still processing?)", "GET", f"/files/{f.get('id')}")
        # presigned URL: do NOT send our Authorization header to it
        r = httpx.get(url, timeout=120, follow_redirects=True)
        if r.status_code in (403, 404) and f.get("id"):
            url = self.get_file(f["id"]).get("download_url") or url
            r = httpx.get(url, timeout=120, follow_redirects=True)
        r.raise_for_status()
        return r.content

    # ---------------------------------------------------------------- memory
    def create_memory_store(self, name: str, description: str = "") -> dict:
        body = {"name": name}
        if description:
            body["description"] = description
        return self._req("POST", "/memory_stores", json_body=body)

    def delete_memory_store(self, store_id: str) -> dict:
        return self._req("DELETE", f"/memory_stores/{store_id}")

    def list_memories(self, store_id: str, path_prefix: str = "/", depth: int | None = None) -> list[dict]:
        """Without `depth` the API returns a flat list of every memory (items of type `memory`).
        With `depth`, deeper folders are collapsed into items of type `memory_prefix`."""
        params: dict[str, Any] = {"path_prefix": path_prefix, "order_by": "path", "limit": 500}
        if depth:
            params["depth"] = depth
        return list(self._paginate(f"/memory_stores/{store_id}/memories", params, max_pages=20))

    def get_memory(self, store_id: str, memory_id: str) -> dict:
        return self._req("GET", f"/memory_stores/{store_id}/memories/{memory_id}")

    def create_memory(self, store_id: str, path: str, content: str) -> dict:
        return self._req("POST", f"/memory_stores/{store_id}/memories", json_body={"path": path, "content": content})

    def update_memory(self, store_id: str, memory_id: str, *, content: str | None = None, path: str | None = None) -> dict:
        body = {k: v for k, v in {"content": content, "path": path}.items() if v is not None}
        return self._req("POST", f"/memory_stores/{store_id}/memories/{memory_id}", json_body=body)

    def delete_memory(self, store_id: str, memory_id: str) -> dict:
        return self._req("DELETE", f"/memory_stores/{store_id}/memories/{memory_id}")

    # ---------------------------------------------------------------- dreams
    def create_dream(self, *, model: str, instructions: str, memory_store_id: str,
                     session_ids: list[str], output_name: str, output_description: str = "") -> dict:
        """Both inputs are required: exactly one memory store + 1–100 unique session ids.
        `model` is a plain model-id string here (the response returns it as {"id": …})."""
        if not memory_store_id or not session_ids:
            raise ValueError("A Dream needs one memory store and at least one session")
        body = {
            "inputs": [{"type": "memory_store", "memory_store_id": memory_store_id},
                       {"type": "sessions", "session_ids": list(dict.fromkeys(session_ids))[:100]}],
            "model": model,
            "instructions": instructions[:4096],
            "output_memory_store_name": output_name[:64],
            "output_memory_store_description": output_description[:300],
        }
        return self._req("POST", "/dreams", json_body=body)

    def get_dream(self, dream_id: str) -> dict:
        return self._req("GET", f"/dreams/{dream_id}")

    # ---------------------------------------------------------- live stream
    @staticmethod
    def _dispatch(lines: list[str], out_q: queue.Queue) -> None:
        raw = "\n".join(lines)
        try:
            obj = json.loads(raw)
        except ValueError:
            return
        if isinstance(obj, dict) and "type" not in obj and isinstance(obj.get("event"), dict):
            obj = obj["event"]
        if not isinstance(obj, dict) or obj.get("type") in ("event_start", "event_delta"):
            return  # preview frames are not used by these demos
        out_q.put(("event", obj))

    def _stream_worker(self, session_id: str, out_q: queue.Queue, ready: threading.Event,
                       stop: threading.Event, holder: dict) -> None:
        url = f"{self.base_url}/sessions/{session_id}/events/stream"
        first_ready = True
        while not stop.is_set():
            client = httpx.Client(headers={**self._headers, "Accept": "text/event-stream"},
                                  timeout=httpx.Timeout(30.0, read=None))
            holder["client"] = client
            try:
                with client.stream("GET", url) as resp:
                    if resp.status_code >= 400:
                        resp.read()
                        out_q.put(("error", ArkError(resp.status_code, resp.text, "GET", "events/stream")))
                        return
                    data_lines: list[str] = []
                    for line in resp.iter_lines():
                        if stop.is_set():
                            return
                        if line.startswith(":"):  # SSE comment
                            comment = line[1:].strip().lower()
                            if comment.startswith("ready"):
                                if first_ready:
                                    first_ready = False
                                    ready.set()
                                else:  # reconnected: catch up on what we missed
                                    out_q.put(("backfill", None))
                            elif "drain" in comment or "reconnect" in comment:
                                out_q.put(("info", "Server asked the client to reconnect – reconnecting…"))
                                break
                            continue
                        if not line.strip():
                            if data_lines:
                                self._dispatch(data_lines, out_q)
                            data_lines = []
                            continue
                        if line.startswith("data:"):
                            data_lines.append(line[5:].lstrip())
                    if data_lines:
                        self._dispatch(data_lines, out_q)
            except Exception as e:  # network hiccup -> reconnect
                if stop.is_set():
                    return
                out_q.put(("info", f"Live stream interrupted ({type(e).__name__}) – reconnecting…"))
            finally:
                client.close()
            if stop.is_set():
                return
            time.sleep(1.0)

    def turn_events(self, session_id: str, events_to_send: list[dict] | None, *,
                    idle_poll_seconds: float = 30, timeout_seconds: float = 1800,
                    ready_timeout: float = 30) -> Iterator[dict]:
        """
        Open the live SSE stream, wait for `: ready`, send `events_to_send`, then yield
        every event the session produces. The caller decides when the turn is over
        (normally `session.status_idle`) and simply stops iterating.

        Robustness built in (as recommended by the docs):
          * on reconnect, or after `idle_poll_seconds` of silence, the persisted event
            history is replayed so nothing is missed — the caller de-duplicates by `id`;
          * pseudo-events with type `_ui.*` are yielded for UI housekeeping:
            `_ui.tick` (≈1/s), `_ui.info`, `_ui.poll` (carries GET /sessions/{id}), `_ui.timeout`.
        """
        out_q: queue.Queue = queue.Queue()
        ready, stop, holder = threading.Event(), threading.Event(), {}
        worker = threading.Thread(target=self._stream_worker, args=(session_id, out_q, ready, stop, holder),
                                  daemon=True)
        worker.start()
        try:
            if not ready.wait(ready_timeout):
                yield {"type": "_ui.info", "text": "Live stream not ready yet – continuing with polling."}
            if events_to_send:
                self.send_events(session_id, events_to_send)
            out_q.put(("backfill", None))  # catch anything produced while we were not listening
            deadline = time.time() + timeout_seconds
            last_activity = time.time()
            while True:
                if time.time() > deadline:
                    yield {"type": "_ui.timeout"}
                    return
                try:
                    kind, payload = out_q.get(timeout=1.0)
                except queue.Empty:
                    yield {"type": "_ui.tick"}
                    if time.time() - last_activity >= idle_poll_seconds:
                        last_activity = time.time()
                        yield from self.iter_events(session_id)
                        yield {"type": "_ui.poll", "session": self.get_session(session_id)}
                    continue
                if kind == "event":
                    last_activity = time.time()
                    yield payload
                elif kind == "backfill":
                    yield from self.iter_events(session_id)
                elif kind == "info":
                    yield {"type": "_ui.info", "text": payload}
                elif kind == "error":
                    raise payload
        finally:
            stop.set()
            c = holder.get("client")
            if c is not None:
                try:
                    c.close()
                except Exception:
                    pass
