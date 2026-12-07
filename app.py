"""BytePlus ModelArk Managed Agents – coding demos.  Run:  streamlit run app.py"""
import streamlit as st

from ma_client import ArkError
from ui_common import page_header, sidebar

page_header(
    "BytePlus Managed Agents – Coding Demos", "🧑‍💻",
    "These demos show how a coding tool such as **Cursor, Kilo Code or Cline** could hand a coding task to a "
    "**BytePlus Managed Agent**. The agent works on a copy of the project inside its own private Linux "
    "*sandbox* in the cloud: it reads the code, edits files, installs packages and runs the tests. "
    "The developer gets back a **diff** (a list of the exact lines changed) to review, and can ask for more "
    "changes in the same session.",
)
client = sidebar()

st.markdown("### Pick a demo from the left menu")
demos = [
    ("☁️ 1 · Cloud Coding Agent", "Pick a project (a small sample shop API is included, or upload a .zip) and "
     "describe a task: a new feature or a bug report. The agent makes the change in the cloud, runs the tests, "
     "and returns `changes.patch` plus a summary. Ask follow-up changes in the same session.",
     "Files API upload & mount · sandbox bash/edit/pytest · live event stream · session outputs · follow-ups · "
     "optional approval for shell commands"),
]
for title, what, feats in demos:
    with st.container(border=True):
        st.markdown(f"#### {title}")
        st.markdown(what)
        st.caption(feats)
st.caption("Planned next: parallel attempts (best-of-N), a background bug-fixer, and scheduled maintenance "
           "jobs. See the README roadmap and `docs/what-you-can-build.md`.")

with st.expander("How the pieces fit together"):
    st.markdown(
        """
1. **Agent** – a saved definition: model, system prompt (the coding rules), tools. (`POST /agents`)
2. **Environment** – sandbox settings: network access, pre-installed packages (here: flask, pytest).
   (`POST /environments`)
3. **File** – the project is uploaded as a zip (`POST /files`) and *mounted* into the session, read-only,
   at `/mnt/session/uploads/project/project.zip`. The agent unzips it into `/workspace/project`.
4. **Session** – one run of the agent in the environment, with the file attached. (`POST /sessions`)
5. **Events** – the app opens a live stream (`GET /sessions/{id}/events/stream`), sends a `user.message`,
   and shows `agent.tool_use` / `agent.tool_result` / `agent.message` until `session.status_idle`.
6. **Outputs** – files the agent writes to `/mnt/session/outputs/` (the diff and the summary) are listed with
   `GET /files?scope_id=<session>` and downloaded.

The demo creates its agent and one environment the first time you use it in this browser session.
Use **Clean up** in the sidebar to delete them afterwards.
"""
    )

# ---------------------------------------------------------------- inspector
st.markdown("### 🔍 Inspect an agent or session")
st.caption("Read the exact saved configuration of any agent (e.g. one created in the console), or the events and "
           "background tasks of a session. Useful for learning how console-only features are configured.")
if client is None:
    st.info("Enter your API key in the sidebar to use the inspector.")
else:
    tab_a, tab_s = st.tabs(["Agent", "Session"])
    with tab_a:
        agent_id = st.text_input("Agent ID", placeholder="agent-…", key="insp_agent")
        if st.button("Inspect agent", disabled=not agent_id.strip()):
            try:
                st.json(client.get_agent(agent_id.strip()))
                sessions = client.list_agent_sessions(agent_id.strip())
                st.markdown(f"**Sessions of this agent:** {len(sessions)}")
                for s in sessions:
                    st.code(f"{s.get('id')}  ·  {s.get('status')}  ·  {s.get('title', '')}", language=None)
            except ArkError as e:
                st.error(f"HTTP {e.status}: {e.message}")
            except Exception as e:  # network / TLS problems
                st.error(f"Error ({type(e).__name__}): {str(e)[:200]}. If this is a network/TLS error, check your VPN and retry.")
    with tab_s:
        sid = st.text_input("Session ID", placeholder="sesn-…", key="insp_session")
        types = st.text_input("Only these event types (comma-separated, optional)",
                              placeholder="agent.tool_use, agent.tool_result", key="insp_types")
        if st.button("Inspect session", disabled=not sid.strip()):
            try:
                st.markdown("**Session**")
                st.json(client.get_session(sid.strip()), expanded=False)
                tasks = client.list_tasks(sid.strip())
                st.markdown(f"**Background tasks:** {len(tasks)}")
                for t in tasks:
                    with st.expander(f"{t.get('tool', {}).get('name', '?')} · {t.get('state')} · {t.get('task_id')}"):
                        st.json(client.get_task(sid.strip(), t["task_id"]))
                wanted = {x.strip() for x in types.split(",") if x.strip()}
                events = [e for e in client.iter_events(sid.strip()) if not wanted or e.get("type") in wanted]
                st.markdown(f"**Events:** {len(events)}")
                for e in events:
                    with st.expander(e.get("type", "?")):
                        st.json(e)
            except ArkError as e:
                st.error(f"HTTP {e.status}: {e.message}")
            except Exception as e:  # network / TLS problems
                st.error(f"Error ({type(e).__name__}): {str(e)[:200]}. If this is a network/TLS error, check your VPN and retry.")
