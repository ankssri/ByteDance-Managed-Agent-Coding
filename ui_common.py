"""
Shared Streamlit helpers for the Managed Agents coding demos
(copied from the ByteDance-Managed-Agent demos repo and adapted):

* connection_panel() – API key / model entry in the page (key lives only in st.session_state)
* ensure_*()        – create-once-per-browser-session agents & environment
* demo_state()      – per-demo state bucket (session id, transcript, pending approvals…)
* start_turn()      – queue events for the agent and rerun
* drive()           – stream a turn live, handle approvals / custom tools, then rerun
* render_*()        – transcript, approvals, output files, session stats
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import time
import uuid
from typing import Any, Callable

import streamlit as st

from ma_client import DEFAULT_BASE_URL, TOOLSET, ArkError, ManagedAgentsClient

MODELS = [
    "dola-seed-2-1-turbo-260628",
    "seed-2-0-lite-260428",
    "deepseek-v4-pro-ga-260813",
    "deepseek-v4-flash-ga-260731",
    "glm-5-2-260617",
]
CUSTOM_MODEL = "Custom model / endpoint ID…"

# Shared sandbox config for the coding demos: unrestricted network (so the agent can install a
# project's own dependencies) + the sample project's packages pre-installed.
DEFAULT_ENV_CONFIG = {
    "type": "cloud",
    "networking": {"type": "unrestricted"},
    "packages": {"type": "packages", "pip": ["flask", "pytest", "requests"]},
}
FALLBACK_ENV_CONFIG = {"type": "cloud", "networking": {"type": "unrestricted"}}


def toolset(default_policy: str = "always_allow", enabled: bool = True, configs: list[dict] | None = None) -> dict:
    t = {"type": TOOLSET, "default_config": {"enabled": enabled, "permission_policy": {"type": default_policy}}}
    if configs:
        t["configs"] = configs
    return t


def short_id() -> str:
    return uuid.uuid4().hex[:6]


# =============================================================== connection (step 1)
def _persist(widget_key: str, store_key: str) -> None:
    st.session_state[store_key] = st.session_state[widget_key]


def _seed(widget_key: str, store_key: str) -> None:
    """Give a widget its stored value (widget state is dropped whenever the widget is not shown)."""
    if widget_key not in st.session_state:
        st.session_state[widget_key] = st.session_state[store_key]


def _model_picker() -> None:
    ss = st.session_state
    options = MODELS + [CUSTOM_MODEL]
    if ss["_model_choice"] not in options:
        ss["_model_choice"] = MODELS[0]
    _seed("w_model", "_model_choice")
    st.selectbox("Model the agent uses", options, key="w_model", on_change=_persist, args=("w_model", "_model_choice"),
                 help="The model must be activated for Managed Agents in your ModelArk project.")
    if ss["_model_choice"] == CUSTOM_MODEL:
        _seed("w_custom_model", "_custom_model")
        st.text_input("Model or endpoint ID", key="w_custom_model", on_change=_persist,
                      args=("w_custom_model", "_custom_model"))


def connection_panel(edit: bool = False) -> ManagedAgentsClient | None:
    """Step 1 of the page. Shows a 'Connect' box until the key works (or when `edit` is True, i.e. the user
    went back to step 1), then a small settings expander. Returns a client once connected, else None."""
    ss = st.session_state
    ss.setdefault("_api_key", os.environ.get("ARK_API_KEY", ""))
    ss.setdefault("_base_url", os.environ.get("ARK_BASE_URL", DEFAULT_BASE_URL))
    ss.setdefault("_model_choice", MODELS[0])
    ss.setdefault("_custom_model", "")
    ss.setdefault("_debug", False)
    ss.setdefault("_connected", False)

    if edit or not ss["_connected"] or get_client() is None:
        with st.container(border=True):
            st.markdown("### Step 1 · Connect to BytePlus")
            st.markdown("Paste your **ModelArk API key** and press **Connect**. "
                        "The key is kept only in this browser tab's memory; it is never saved to disk.")
            _seed("w_api_key", "_api_key")
            _seed("w_base_url", "_base_url")
            # saved into _api_key only when Connect is pressed, so Cancel really keeps the old connection
            st.text_input("ModelArk API key", type="password", key="w_api_key")
            _model_picker()
            with st.expander("Advanced: API address"):
                _seed("w_base_url", "_base_url")
                st.text_input("Base URL", key="w_base_url")
            c1, c2 = st.columns([1, 4])
            if ss["_connected"] and c2.button("Cancel: keep the current connection"):
                ss["_view"] = None
                st.rerun()
            if c1.button("Connect", type="primary", disabled=not (ss.get("w_api_key") or "").strip()):
                ss["_api_key"], ss["_base_url"] = ss["w_api_key"], ss["w_base_url"]
                client = get_client()
                try:
                    with st.spinner("Checking the key…"):
                        client.list_environments(limit=1)
                    ss["_connected"] = True
                    ss["_view"] = None
                    st.rerun()
                except ArkError as e:
                    st.error(f"BytePlus did not accept the key (HTTP {e.status}): {e.message}")
                except Exception as e:  # network / TLS
                    st.error(f"Could not reach BytePlus: {e}")
        return None

    client = get_client()
    res = resources()
    with st.expander(f"✅ Connected to BytePlus · model `{model_id()}` · open for settings and clean-up"):
        _model_picker()
        st.caption("A new model is used from the next task you start.")
        _seed("w_debug", "_debug")
        st.toggle("Show raw API events in the activity log (for developers)", key="w_debug",
                  on_change=_persist, args=("w_debug", "_debug"))
        st.markdown(f"Created from this browser tab so far: **{len(res['agents'])}** agent(s), "
                    f"**{len(res['sessions'])}** session(s), **{len(res['envs'])}** environment(s).")
        if st.button("🧹 Clean up (delete them)"):
            cleanup_resources(client)
        st.caption("To use a different API key, click **Connect** in the step bar above.")
    return client


def model_id() -> str:
    ss = st.session_state
    if ss.get("_model_choice") == CUSTOM_MODEL:
        return (ss.get("_custom_model") or "").strip() or MODELS[0]
    return ss.get("_model_choice") or MODELS[0]


def get_client() -> ManagedAgentsClient | None:
    ss = st.session_state
    key, base = (ss.get("_api_key") or "").strip(), (ss.get("_base_url") or DEFAULT_BASE_URL).strip()
    if not key:
        return None
    fp = hashlib.sha256(f"{key}|{base}".encode()).hexdigest()
    if ss.get("_client_fp") != fp:
        if ss.get("_client_fp"):  # a different key/account: earlier tasks belong to the old one
            for k in [k for k in ss if k.startswith("demo::")]:
                del ss[k]
        ss["_client"] = ManagedAgentsClient(key, base)
        ss["_client_fp"] = fp
        ss["_ma_res"] = {"agents": {}, "envs": {}, "sessions": []}  # new account -> new resources
    elif not isinstance(ss.get("_client"), ManagedAgentsClient):
        # ma_client.py was edited and reloaded: rebuild the client but keep the resource list
        ss["_client"] = ManagedAgentsClient(key, base)
    return ss["_client"]


# =============================================================== resources
def resources() -> dict:
    return st.session_state.setdefault("_ma_res", {"agents": {}, "envs": {}, "sessions": []})


def ensure_environment(client: ManagedAgentsClient, key: str = "default") -> str:
    res = resources()
    if key in res["envs"]:
        return res["envs"][key]
    name = f"ma-coding-{key}-{short_id()}"
    try:
        env = client.create_environment(name, DEFAULT_ENV_CONFIG, "Managed Agents coding demos")
    except ArkError as e:
        if e.status != 400:
            raise
        env = client.create_environment(name, FALLBACK_ENV_CONFIG, "Managed Agents coding demos")
    res["envs"][key] = env["id"]
    return env["id"]


def ensure_agent(client: ManagedAgentsClient, key: str, build_body: Callable[[str], dict]) -> dict:
    """Create the agent once per (key, model) and cache {'id', 'version', 'name'}."""
    res = resources()
    cache_key = f"{key}|{model_id()}"
    if cache_key not in res["agents"]:
        body = build_body(model_id())
        agent = client.create_agent(body)
        res["agents"][cache_key] = {"id": agent["id"], "version": agent.get("version", 1), "name": body.get("name")}
    return res["agents"][cache_key]


def track_session(session_id: str) -> None:
    resources()["sessions"].append(session_id)


def cleanup_resources(client: ManagedAgentsClient) -> None:
    res = resources()
    errors = []
    for sid in list(res["sessions"]):
        try:
            client.delete_session(sid)
        except ArkError as e:
            if e.status != 400:  # 400 InvalidAction = still running: interrupt, wait, retry once
                errors.append(f"session {sid}: {e.message}")
                continue
            try:
                client.send_events(sid, [{"type": "user.interrupt"}])
                time.sleep(4)
                client.delete_session(sid)
            except Exception as e2:
                errors.append(f"session {sid}: {e2}")
        except Exception as e:
            errors.append(f"session {sid}: {e}")
    for a in list(res["agents"].values()):
        try:
            client.delete_agent(a["id"])
        except Exception as e:
            errors.append(f"agent {a['id']}: {e}")
    for eid in list(res["envs"].values()):
        try:
            client.delete_environment(eid)
        except Exception as e:
            errors.append(f"environment {eid}: {e}")
    st.session_state["_ma_res"] = {"agents": {}, "envs": {}, "sessions": []}
    for k in [k for k in st.session_state if k.startswith("demo::")]:
        del st.session_state[k]
    if errors:
        st.warning("Some resources could not be deleted (they may still be running):\n\n" + "\n".join(errors[:8]))
    else:
        st.success("Cleaned up.")


# =============================================================== demo state
def demo_state(ns: str) -> dict:
    key = f"demo::{ns}"
    if key not in st.session_state:
        st.session_state[key] = new_state(ns)
    return st.session_state[key]


def new_state(ns: str) -> dict:
    return {
        "ns": ns, "session_id": None, "log": [], "seen": set(), "by_id": {},
        "running": False, "outbox": [], "pending": [], "auto_allow": False,
        "threads": {}, "thread_list": [], "agent_labels": {}, "track_threads": False,
        "usage": None, "turns": 0, "files": None, "files_turn": -1, "file_cache": {},
        "last_result": None, "extra": {},
    }


def reset_state(ns: str) -> dict:
    st.session_state[f"demo::{ns}"] = new_state(ns)
    return st.session_state[f"demo::{ns}"]


def new_session(client: ManagedAgentsClient, S: dict, agent: dict, env_id: str, title: str,
                resources_: list[dict] | None = None) -> str:
    sess = client.create_session(agent["id"], env_id, title=title, resources=resources_)
    S["session_id"] = sess["id"]
    track_session(sess["id"])
    return sess["id"]


def ui_user(text: str, note: str = "") -> dict:
    return {"type": "ui.user", "text": text, "note": note}


def ui_note(text: str, kind: str = "info") -> dict:
    return {"type": "ui.note", "text": text, "kind": kind}


def start_turn(S: dict, events: list[dict], log_entries: list[dict] | None = None) -> None:
    """Queue events for the session and rerun; drive() will send + stream them."""
    S["log"].extend(log_entries or [])
    S["outbox"].extend(events)
    S["running"] = True
    st.rerun()


# =============================================================== rendering
def text_of(x: Any) -> str:
    if x is None:
        return ""
    if isinstance(x, str):
        return x
    if isinstance(x, list):
        return "\n".join(t for t in (text_of(i) for i in x) if t)
    if isinstance(x, dict):
        for k in ("text", "thinking", "content", "output", "message"):
            if k in x:
                return text_of(x[k])
    return ""


_SUMMARY_KEYS = ("command", "query", "url", "file_path", "path", "pattern", "service", "title", "employee_email",
                 "prompt", "description")


def _tool_summary(inp: Any, _depth: int = 0) -> str:
    """One-line label for a tool call. Live web tools nest their arguments in lists,
    e.g. web_fetch -> {"fetch_request_list": [{"url": …}, …]}, so look inside too."""
    if _depth > 3:
        return ""
    if isinstance(inp, list):
        found = [s for s in (_tool_summary(i, _depth + 1) for i in inp) if s]
        if not found:
            return ""
        return found[0] + (f"  (+{len(found) - 1} more)" if len(found) > 1 else "")
    if not isinstance(inp, dict):
        return ""
    for k in _SUMMARY_KEYS:
        if isinstance(inp.get(k), str):
            v = inp[k].replace("\n", " ")
            return v[:90] + ("…" if len(v) > 90 else "")
    for v in inp.values():
        if isinstance(v, (list, dict)):
            s = _tool_summary(v, _depth + 1)
            if s:
                return s
    return ""


_FRIENDLY = {  # tool name -> (icon, plain-language verb)
    "bash": ("▶️", "Ran a command"), "read": ("📖", "Read the file"), "write": ("📝", "Wrote the file"),
    "edit": ("✏️", "Edited the file"), "glob": ("🗂️", "Listed files matching"),
    "grep": ("🔎", "Searched the code for"), "web_search": ("🌐", "Searched the web for"),
    "web_fetch": ("🌐", "Opened the web page"),
}


def _friendly_tool(name: str, inp: Any) -> str:
    icon, verb = _FRIENDLY.get(name, ("🔧", f"Used the tool {name}"))
    detail = _tool_summary(inp)
    if name in ("read", "write", "edit") and detail.startswith("/workspace/project/"):
        detail = detail[len("/workspace/project/"):]
    return f"{icon} {verb}: `{detail}`" if detail else f"{icon} {verb}"


def _thread_label(ev: dict, S: dict) -> str:
    tid = ev.get("session_thread_id")
    if not tid or tid not in S["threads"]:
        return ""
    info = S["threads"][tid]
    if not info.get("parent"):  # main thread -> no badge
        return ""
    name = info.get("name") or "sub-agent"
    return f"**[{S['agent_labels'].get(name, name)}]** "


def render_entry(e: dict, S: dict) -> None:
    t = e.get("type", "")
    debug = st.session_state.get("_debug")
    label = _thread_label(e, S)
    if t == "ui.user":
        with st.chat_message("user"):
            st.markdown(e["text"])
            if e.get("note"):
                st.caption(e["note"])
    elif t == "ui.note":
        getattr(st, e.get("kind", "info"))(e["text"])
    elif t == "ui.custom_tool":
        with st.chat_message("assistant", avatar="🛠️"):
            st.markdown(f"Your app ran the custom tool **`{e['name']}`** and returned the result to the agent.")
            with st.expander("Input → output"):
                st.json({"input": e.get("input"), "output": e.get("output")})
    elif t == "agent.message":
        with st.chat_message("assistant"):
            st.markdown(label + text_of(e.get("content")))
    elif t == "agent.thinking":
        txt = text_of(e.get("content")) or text_of(e.get("thinking"))
        if txt:
            with st.expander(f"💭 {label}The agent's reasoning", expanded=False):
                st.markdown(txt)
    elif t in ("agent.tool_use", "agent.mcp_tool_use", "agent.custom_tool_use"):
        name = e.get("name", "tool")
        perm = e.get("evaluated_permission")
        perm_s = " · needs your approval" if perm == "ask" else ""
        with st.expander(f"{label}{_friendly_tool(name, e.get('input'))}{perm_s}".replace("**", "")):
            st.caption("Exact input sent to the tool:")
            st.json(e.get("input"))
    elif t in ("agent.tool_result", "agent.mcp_tool_result"):
        txt = text_of(e.get("content"))
        err = e.get("is_error")
        if err:
            with st.expander(f"↳ ❌ {label.replace('**', '')}That step failed. Click to see the error."):
                st.code(txt[:6000] + ("\n… (truncated)" if len(txt) > 6000 else ""), language=None)
        else:
            first = next((ln.strip() for ln in txt.splitlines() if ln.strip()), "done")
            st.caption(f"↳ {first[:140]}" + ("…" if len(first) > 140 or len(txt.splitlines()) > 1 else ""))
    elif t in ("agent.thread_message_sent", "agent.thread_message_received"):
        arrow = "📨 sent" if t.endswith("sent") else "📬 received"
        txt = text_of(e.get("content"))
        st.caption(f"{label}{arrow} a message between agents" + (f": {txt[:200]}" if txt else ""))
    elif t == "session.thread_created":
        st.caption("🧵 A sub-agent thread was started")
    elif t == "agent.thread_context_compacted":
        st.caption("🗜️ Context was compacted (older turns summarised to save tokens)")
    elif t == "session.error":
        err = e.get("error") or {}
        st.warning(f"Session error `{err.get('code') or err.get('type', '')}`: {err.get('message', '')} "
                   f"(retry status: {(err.get('retry_status') or {}).get('type', '-')})")
    elif t == "session.status_idle":
        sr = (e.get("stop_reason") or {}).get("type")
        if sr == "requires_action":
            st.caption("⏸️ The agent paused to wait for your approval.")
        elif sr and sr != "end_turn":
            st.warning(f"Turn ended with stop reason `{sr}`")
    elif t == "session.status_terminated":
        st.error("Session terminated.")
    if debug and not t.startswith("ui."):
        with st.expander(f"raw · {t}"):
            st.json(e)


def render_log(S: dict) -> None:
    for e in S["log"]:
        render_entry(e, S)


RENDERED_TYPES = {
    "agent.message", "agent.thinking", "agent.tool_use", "agent.mcp_tool_use", "agent.custom_tool_use",
    "agent.tool_result", "agent.mcp_tool_result", "agent.thread_message_sent", "agent.thread_message_received",
    "session.thread_created", "agent.thread_context_compacted", "session.error", "session.status_idle",
    "session.status_terminated",
}


# =============================================================== the turn driver
def refresh_threads(client: ManagedAgentsClient, S: dict) -> None:
    try:
        threads = client.list_threads(S["session_id"])
    except Exception:
        return
    S["thread_list"] = threads
    for th in threads:
        tid = th.get("id") or th.get("session_thread_id")
        if tid:
            S["threads"][tid] = {"name": th.get("agent_name") or th.get("name"),
                                 "parent": th.get("parent_thread_id"), "status": th.get("status")}


def _consume(client, S, events, area, status, *, expect_activity: bool, on_threads, on_tick=None) -> dict:
    activity = expect_activity
    t0 = time.time()
    last_tick_cb = 0.0
    gen = client.turn_events(S["session_id"], events)
    try:
        for ev in gen:
            typ = ev.get("type", "")
            if typ == "_ui.tick":
                status.caption(f"⏳ Still working… {int(time.time() - t0)} s so far. The work happens in the cloud, "
                               "so your computer is free.")
                if on_tick and time.time() - last_tick_cb >= 5:  # e.g. refresh a background-task panel
                    last_tick_cb = time.time()
                    try:
                        on_tick(S)
                    except Exception:
                        pass
                continue
            if typ == "_ui.info":
                status.caption(ev["text"])
                continue
            if typ == "_ui.timeout":
                return {"status": "timeout"}
            if typ == "_ui.poll":
                if S["track_threads"]:
                    refresh_threads(client, S)
                    on_threads and on_threads(S)
                sess = ev.get("session") or {}
                sstat = sess.get("status")
                if sstat in ("terminated", "failed"):
                    return {"status": sstat}
                if sstat == "idle" and (activity or time.time() - t0 > 90):
                    return {"status": "done"}
                continue
            eid = ev.get("id")
            if eid:
                if eid in S["seen"]:
                    continue
                S["seen"].add(eid)
                S["by_id"][eid] = ev
            if typ.startswith("user."):
                continue
            if typ == "session.thread_created" and ev.get("session_thread_id"):
                # the event itself names the NEW thread, its agent and its parent
                S["threads"][ev["session_thread_id"]] = {"name": ev.get("agent_name"),
                                                         "parent": ev.get("parent_thread_id"), "status": "running"}
            if S["track_threads"] and (typ.startswith("session.thread_") or typ.startswith("agent.thread_message")):
                refresh_threads(client, S)
                on_threads and on_threads(S)
            if typ == "session.usage":
                S["usage"] = ev.get("usage") or ev
                continue
            if typ == "session.status_idle":
                sr = ev.get("stop_reason") or {}
                if not activity and sr.get("type") != "requires_action":
                    continue  # stale idle from before this turn
                S["log"].append(ev)
                with area:
                    render_entry(ev, S)
                if sr.get("type") == "requires_action":
                    return {"status": "requires_action", "event_ids": sr.get("event_ids") or []}
                return {"status": "done" if sr.get("type") in (None, "end_turn") else sr.get("type")}
            if typ in ("session.status_terminated", "session.deleted"):
                S["log"].append(ev)
                with area:
                    render_entry(ev, S)
                return {"status": "terminated"}
            if typ.startswith("agent.") or typ in ("session.status_running", "session.error"):
                activity = True
            if typ in RENDERED_TYPES:
                S["log"].append(ev)
                with area:
                    render_entry(ev, S)
    finally:
        gen.close()
    return {"status": "done"}


def _lookup_pending(client, S, event_ids: list[str]) -> list[dict]:
    missing = [i for i in event_ids if i not in S["by_id"]]
    if missing:
        for ev in client.iter_events(S["session_id"]):
            if ev.get("id"):
                S["by_id"][ev["id"]] = ev
    return [S["by_id"][i] for i in event_ids if i in S["by_id"]]


def confirmation_event(ev: dict, allow: bool, deny_message: str = "") -> dict:
    out = {"type": "user.tool_confirmation", "tool_use_id": ev["id"], "result": "allow" if allow else "deny"}
    if not allow and deny_message:
        out["deny_message"] = deny_message
    if ev.get("session_thread_id"):
        out["session_thread_id"] = ev["session_thread_id"]
    return out


def drive(client: ManagedAgentsClient, S: dict, *,
          custom_tool_handler: Callable[[str, dict], tuple[Any, bool]] | None = None,
          on_threads: Callable[[dict], None] | None = None,
          on_tick: Callable[[dict], None] | None = None) -> None:
    """If a turn is in flight, stream it live (rendering into the page) and rerun when it ends.
    `on_tick(S)` is called about every 5 s while the agent works (e.g. to poll background tasks)."""
    if not S["running"]:
        return
    ctrl = st.container()
    interrupt = ctrl.button("⏹️ Stop the agent", key=f"{S['ns']}_interrupt_{S['turns']}")
    status = ctrl.empty()
    area = st.container()

    if interrupt:
        events = [{"type": "user.interrupt"}]
        S["log"].append(ui_note("You interrupted the agent. Send a new message to redirect it.", "warning"))
        with area:
            render_entry(S["log"][-1], S)
        expect = True
    else:
        events = list(S["outbox"])
        expect = False
    S["outbox"] = []

    try:
        while True:
            result = _consume(client, S, events, area, status, expect_activity=expect, on_threads=on_threads,
                              on_tick=on_tick)
            expect = False
            if result["status"] != "requires_action":
                break
            pending = _lookup_pending(client, S, result.get("event_ids", []))
            custom = [p for p in pending if p.get("type") == "agent.custom_tool_use"]
            approvals = [p for p in pending if p.get("type") != "agent.custom_tool_use"]
            events = []
            # 1) custom tools are executed by *this app*, then results are sent back
            if custom and custom_tool_handler:
                for p in custom:
                    try:
                        output, is_err = custom_tool_handler(p.get("name", ""), p.get("input") or {})
                    except Exception as ex:  # tool crashed -> tell the agent
                        output, is_err = {"error": str(ex)}, True
                    entry = {"type": "ui.custom_tool", "name": p.get("name"), "input": p.get("input"), "output": output}
                    S["log"].append(entry)
                    with area:
                        render_entry(entry, S)
                    res_ev = {"type": "user.custom_tool_result", "custom_tool_use_id": p["id"],
                              "content": [{"type": "text", "text": json.dumps(output, ensure_ascii=False)}],
                              "is_error": bool(is_err)}
                    if p.get("session_thread_id"):
                        res_ev["session_thread_id"] = p["session_thread_id"]
                    events.append(res_ev)
            # 2) server tools needing approval: auto-allow if the user chose so, else ask
            if approvals:
                if S.get("auto_allow"):
                    events.extend(confirmation_event(p, True) for p in approvals)
                    S["log"].append(ui_note(f"Auto-approved {', '.join(p.get('name', '?') for p in approvals)}", "caption"))
                else:
                    S["pending"] = approvals
                    if events:  # send custom results now; approvals wait for the user
                        client.send_events(S["session_id"], events)
                    result = {"status": "awaiting_approval"}
                    break
            if not events:
                break
            expect = True
    except ArkError as e:
        S["log"].append(ui_note(f"API error – HTTP {e.status}: {e.message}", "error"))
        result = {"status": "error"}
    except Exception as e:
        S["log"].append(ui_note(f"Error: {e}", "error"))
        result = {"status": "error"}

    S["running"] = False
    S["last_result"] = result
    S["turns"] += 1
    if S["track_threads"]:
        refresh_threads(client, S)
    try:
        sess = client.get_session(S["session_id"])
        S["usage"] = sess.get("usage") or S["usage"]
        S["extra"]["session_status"] = sess.get("status")
    except Exception:
        pass
    st.rerun()


# =============================================================== approvals
def render_pending_approvals(S: dict) -> None:
    if not S["pending"] or S["running"]:
        return
    with st.form(f"{S['ns']}_approvals"):
        decisions = []
        for i, p in enumerate(S["pending"]):
            inp = p.get("input") or {}
            if p.get("name") == "bash" and isinstance(inp.get("command"), str):
                st.markdown(f"**{i + 1}. The agent wants to run this command** {_thread_label(p, S)}")
                st.code(inp["command"], language="bash", wrap_lines=True)
            else:
                st.markdown(f"**{i + 1}. The agent wants to use the tool `{p.get('name', 'tool')}`** {_thread_label(p, S)}")
                st.json(inp, expanded=True)
            c1, c2 = st.columns([1, 3])
            choice = c1.radio("Decision", ["Allow", "Deny"], key=f"{S['ns']}_dec_{p['id']}", horizontal=True)
            reason = c2.text_input("Reason if denied (shown to the agent)", key=f"{S['ns']}_why_{p['id']}")
            decisions.append((p, choice == "Allow", reason))
        auto = st.checkbox("Allow all further commands without asking (for the rest of this session)")
        if st.form_submit_button("Submit decisions", type="primary"):
            S["auto_allow"] = auto
            S["pending"] = []
            events = [confirmation_event(p, ok, why) for p, ok, why in decisions]
            summary = ", ".join(f"{'✅' if ok else '⛔'} {p.get('name')}" for p, ok, _ in decisions)
            start_turn(S, events, [ui_note(f"Your decisions: {summary}", "caption")])


# =============================================================== outputs + stats
def _fname(f: dict) -> str:
    for k in ("filename", "file_name", "name", "display_name", "path"):
        if f.get(k):
            return str(f[k]).split("/")[-1]
    return f.get("id", "file")


def render_outputs(client: ManagedAgentsClient, S: dict, title: str = "📦 Files produced by the agent") -> None:
    if not S["session_id"] or S["running"]:
        return
    st.subheader(title)
    refresh = bool(S.get("_refresh_files"))
    S["_refresh_files"] = False
    if refresh or S["files_turn"] != S["turns"]:
        try:
            listed = client.list_session_outputs(S["session_id"])
            # if the agent rewrote a file in a later turn, keep only the newest copy per name
            latest: dict = {}
            for f in sorted(listed, key=lambda f: f.get("created_at") or 0):  # Unix seconds
                latest[_fname(f)] = f
            S["files"] = list(latest.values())
        except ArkError as e:
            st.caption(f"Could not list output files: HTTP {e.status} {e.message}")
            S["files"] = []
        S["files_turn"] = S["turns"]
    files = S["files"] or []
    if not files:
        st.caption("The agent has not produced any files yet. Files can take a few seconds to appear.")
        if st.button("🔄 Check again", key=f"{S['ns']}_refresh_files"):
            S["_refresh_files"] = True
            st.rerun()
        return
    images, videos, others = [], [], []
    for f in files:
        mime = f.get("mime_type") or mimetypes.guess_type(_fname(f))[0] or ""
        (images if mime.startswith("image/") else videos if mime.startswith("video/") else others).append(f)
    # final / composed videos first, then individual clips
    videos.sort(key=lambda f: (0 if any(k in _fname(f).lower() for k in ("final", "compose")) else 1, _fname(f)))
    for i, f in enumerate(videos):
        data = _get_bytes(client, S, f)
        if data:
            st.markdown(f"🎬 **{_fname(f)}**")
            st.video(data)
            st.download_button("⬇️ Download", data, file_name=_fname(f), key=f"dlv_{f.get('id')}_{i}")
    if images:
        cols = st.columns(min(3, len(images)))
        for i, f in enumerate(images):
            data = _get_bytes(client, S, f)
            with cols[i % len(cols)]:
                if data:
                    st.image(data, caption=_fname(f), width="stretch")
                    st.download_button("⬇️ Download", data, file_name=_fname(f), key=f"dl_{f.get('id')}_{i}")
    others.sort(key=lambda f: (0 if _fname(f).endswith(".md") else 1 if _fname(f).endswith((".patch", ".diff")) else 2,
                               _fname(f)))
    for i, f in enumerate(others):
        name = _fname(f)
        data = _get_bytes(client, S, f)
        if data is None:
            continue
        with st.expander(f"📄 {name}", expanded=name.endswith((".md", ".patch", ".diff"))):
            if name.endswith(".md"):  # shrink headings so a file's "# Title" is not bigger than the page's
                import re
                st.markdown(re.sub(r"^(#{1,3}) ", lambda m: "#" * (len(m.group(1)) + 3) + " ",
                                   data.decode("utf-8", "replace"), flags=re.M))
            elif name.endswith(".csv"):
                try:
                    import io
                    import pandas as pd
                    st.dataframe(pd.read_csv(io.BytesIO(data)), width="stretch")
                except Exception:
                    st.code(data.decode("utf-8", "replace")[:5000])
            elif name.endswith((".patch", ".diff")):
                st.code(data.decode("utf-8", "replace")[:20000] or "(no changes)", language="diff")
            elif name.endswith((".txt", ".json", ".py", ".html")):
                st.code(data.decode("utf-8", "replace")[:5000])
            st.download_button("⬇️ Download", data, file_name=name, key=f"dlo_{f.get('id')}_{i}")


def _get_bytes(client, S, f) -> bytes | None:
    fid = f.get("id") or _fname(f)
    if fid not in S["file_cache"]:
        try:
            S["file_cache"][fid] = client.download_file(f)
        except Exception as e:
            st.caption(f"Could not download {_fname(f)}: {e}")
            return None
    return S["file_cache"][fid]


def render_session_stats(S: dict) -> None:
    """One plain line: what this session has used so far, with the sandbox cost."""
    if not S["session_id"]:
        return
    u = S.get("usage") or {}
    secs = round(u.get("active_seconds") or 0)
    st.caption(f"This session so far: **{u.get('input_tokens', 0):,}** tokens read and "
               f"**{u.get('output_tokens', 0):,}** tokens written by the model · the cloud sandbox worked for "
               f"**{secs // 60} min {secs % 60} s** (≈ ${secs / 3600 * 0.08:.4f} at $0.08/hour; model tokens are "
               f"billed separately) · session ID `{S['session_id']}`")
