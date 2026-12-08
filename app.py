"""Run a coding task in the cloud – a BytePlus Managed Agents demo for coding tools.

Run:  streamlit run app.py

One guided page with four steps:
  1. Connect      – enter the ModelArk API key
  2. Task         – choose a project and describe what to build or fix
  3. Agent works  – the agent works in a cloud sandbox; its steps stream in live
  4. Review       – read the summary and the diff, then ask for changes in the same session
"""
import streamlit as st

from coding_agent import (EXAMPLES, FOLLOW_UPS, GENERIC_FOLLOW_UPS, MOUNT_PATH, SAMPLE_DIR, agent_builder,
                          zip_folder)
from inspector import render_inspector
from ma_client import ArkError, user_message
from ui_common import (connection_panel, demo_state, drive, ensure_agent, ensure_environment, new_session,
                       render_entry, render_outputs, render_pending_approvals, render_session_stats, reset_state,
                       start_turn, text_of, ui_user)

st.set_page_config(page_title="Run in cloud – BytePlus Managed Agents demo", page_icon="☁️", layout="centered")
S = demo_state("cloud_coder")
STEPS = ["Connect", "Describe the task", "Agent works in the cloud", "Review and ask for changes"]


def current_step() -> int:
    if not st.session_state.get("_connected"):
        return 1
    if not S["session_id"]:
        return 2
    if S["running"] or S["pending"]:
        return 3
    return 4


def stepper(step: int) -> None:
    """A row of four numbered steps: done ones ticked, the current one highlighted."""
    parts = []
    for i, name in enumerate(STEPS, 1):
        if i < step:
            style, mark = "opacity:.65;", "✓"
        elif i == step:
            style, mark = "background:rgba(255,75,75,.15);border:1px solid rgba(255,75,75,.6);font-weight:600;", str(i)
        else:
            style, mark = "opacity:.45;", str(i)
        parts.append(f'<div style="flex:1;padding:.45rem .6rem;border-radius:.5rem;{style}">'
                     f'<span style="display:inline-block;width:1.4rem;height:1.4rem;line-height:1.4rem;'
                     f'text-align:center;border-radius:50%;border:1px solid currentColor;margin-right:.35rem;'
                     f'font-size:.8rem">{mark}</span>{name}</div>')
    st.markdown(f'<div style="display:flex;gap:.4rem;margin:.4rem 0 1.2rem 0;font-size:.9rem">{"".join(parts)}</div>',
                unsafe_allow_html=True)


def begin_turn(text: str) -> None:
    """Remember where this turn's log starts (so the page can show only the current turn), then send."""
    S["extra"]["turn_start"] = len(S["log"])
    S["extra"]["turn_no"] = S["extra"].get("turn_no", 0) + 1
    start_turn(S, [user_message(text)], [ui_user(text)])


# ------------------------------------------------------------------ header
st.title("☁️ Run a coding task in the cloud")
st.markdown("A demo of a **Run in cloud** button for coding tools such as **Kilo Code, Cursor or Cline**. "
            "You describe a task. A **BytePlus Managed Agent** does the work on a copy of the project in a "
            "private cloud computer (a *sandbox*), runs the tests, and gives you the changed lines to review.")
with st.expander("How does this work behind the scenes?"):
    st.markdown("""
1. The project is zipped and uploaded to BytePlus (`POST /files`).
2. The app creates the **agent** once: the model plus its working rules and tools (`POST /agents`), and an
   **environment**: the sandbox settings, with Python, Flask and pytest ready (`POST /environments`).
3. A **session** starts with the project attached (`POST /sessions`). The agent unzips it, edits code and runs
   the tests inside the sandbox; this page shows each step live (`GET /sessions/{id}/events/stream`).
4. The agent saves `changes.patch` (every changed line) and `summary.md` as output files, which this page
   downloads and shows.
5. A follow-up request goes to the **same session**, so the agent keeps its files and remembers the conversation.

The model's tokens are billed as usual; the sandbox costs $0.08 per hour, only while the agent is working.
""")
stepper(current_step())

# ------------------------------------------------------------------ step 1: connect
client = connection_panel()
if client is None:
    st.stop()

# ------------------------------------------------------------------ step 2: describe the task
if not S["session_id"]:
    with st.container(border=True):
        st.markdown("### Step 2 · Choose a project and describe the task")
        source = st.radio("Which project should the agent work on?",
                          ["The sample shop project (included in this demo)", "My own project (upload a .zip file)"])
        upload = None
        if source.startswith("My own"):
            upload = st.file_uploader("Your project as a .zip file", type=["zip"])
        else:
            with st.expander("What is the sample shop project?"):
                st.markdown((SAMPLE_DIR / "README.md").read_text())

        ex = st.selectbox("Pick an example task, or choose the first option and write your own",
                          ["✍️ Write my own task"] + list(EXAMPLES))
        task = st.text_area("What should the agent do?", value=EXAMPLES.get(ex, ""), height=120,
                            placeholder="For example: Add a GET /health endpoint that returns status ok. Add a test.")
        with st.expander("Options"):
            ask_bash = st.toggle("Ask me before the agent runs each shell command", value=False,
                                 help="Shows the approval feature (permission policy always_ask). "
                                      "Slower, because the agent waits for you at every command.")

        ready = bool(task.strip()) and (upload is not None or not source.startswith("My own"))
        clicked = st.button("☁️ Run in cloud", type="primary", disabled=not ready, width="stretch")
        st.caption("Usually takes 1–5 minutes. You will see each step the agent takes.")
    if clicked:
        try:
            with st.spinner("Uploading the project and starting the cloud sandbox…"):
                data = upload.getvalue() if upload else zip_folder(SAMPLE_DIR)
                f = client.upload_file("project.zip", data, "application/zip")
                env_id = ensure_environment(client)
                agent = ensure_agent(client, f"coder:{ask_bash}", agent_builder(ask_bash))
                new_session(client, S, agent, env_id, f"Cloud coding – {task[:60]}",
                            [{"type": "file", "file_id": f["id"], "mount_path": MOUNT_PATH}])
        except ArkError as e:
            st.error(f"BytePlus returned an error (HTTP {e.status} from `{e.method} {e.path}`): {e.message}")
            st.stop()
        project = upload.name if upload else "the sample shop project"
        S["extra"].update(example=ex, turn_start=0, turn_no=1)
        start_turn(S, [user_message(f"The project is mounted at /mnt/session/uploads/{MOUNT_PATH}\n\nTask: {task}")],
                   [ui_user(task, f"📦 Sent {project} ({round(len(data) / 1024)} KB) to the cloud sandbox.")])
    st.stop()

# ------------------------------------------------------------------ step 3: the agent works
i0 = S["extra"].get("turn_start", 0)
earlier, now = S["log"][:i0], S["log"][i0:]
first_turn = S["extra"].get("turn_no", 1) == 1

if S["running"] or S["pending"]:
    if S["pending"]:
        st.warning("✋ **The agent is waiting for you.** It wants to run the command(s) below. "
                   "Choose Allow or Deny, then press *Submit decisions*.")
        render_pending_approvals(S)
    else:
        st.info(f"⏳ **The agent is working in the cloud** on {'your task' if first_turn else 'your change request'}. "
                "It reads the code, makes the change and runs the tests. Its steps appear below as they happen.")
    if earlier:
        with st.expander("Earlier requests in this session"):
            for e in earlier:
                render_entry(e, S)
    st.markdown("#### What the agent is doing")
    for e in now:
        render_entry(e, S)
    drive(client, S)   # streams the live steps; reruns the page when the agent finishes or needs approval
    st.stop()

# ------------------------------------------------------------------ step 4: review
result = (S.get("last_result") or {}).get("status")
if result == "done":
    st.success("✅ **The agent has finished.** Its answer and the changes are below. "
               "Review them, then ask for more changes if you want.")
elif result in ("error", "terminated", "failed", "timeout"):
    st.error("⚠️ **The run did not finish normally.** Open *See every step the agent took* below to see where it "
             "stopped. You can ask the agent to continue, or start a new task.")
else:
    st.info("The agent stopped. You can send it a new instruction below.")

st.markdown("### Step 4 · Review what the agent changed")
asked = [e for e in now if e.get("type") == "ui.user"]
replies = [e for e in now if e.get("type") == "agent.message"]
if asked:
    with st.chat_message("user"):
        st.markdown(asked[-1]["text"])
if replies:
    with st.chat_message("assistant"):
        st.markdown(text_of(replies[-1].get("content")))

render_outputs(client, S, "Files the agent sent back")
if S["files"]:
    st.caption("`summary.md` explains the change. `changes.patch` lists every line added (+, green) or removed "
               "(−, red) since the start of the session. To apply it to your own copy of the project, run "
               "`git apply changes.patch`.")

with st.container(border=True):
    st.markdown("#### Want something changed?")
    st.caption("Your request goes to the same agent in the same sandbox. It keeps the files and remembers "
               "the conversation, so it does not start over.")
    sent = {e.get("text") for e in S["log"] if e.get("type") == "ui.user"}
    ideas = [i for i in FOLLOW_UPS.get(S["extra"].get("example"), []) + GENERIC_FOLLOW_UPS if i not in sent]
    if ideas:
        st.markdown("Click a suggestion:")
    for i, idea in enumerate(ideas[:3]):
        if st.button(f"💬 {idea}", key=f"idea_{S['turns']}_{i}"):
            begin_turn(idea)
    with st.form("follow_up", clear_on_submit=True, border=False):
        q = st.text_area("…or write your own request", height=80,
                         placeholder="For example: Also add a test for an empty cart")
        if st.form_submit_button("Send to the agent", type="primary") and q.strip():
            begin_turn(q.strip())

n_actions = sum(1 for e in S["log"] if e.get("type") == "agent.tool_use")
with st.expander(f"🔎 See every step the agent took ({n_actions} actions so far)"):
    for e in S["log"]:
        render_entry(e, S)

render_session_stats(S)
if st.button("🆕 Start a new task"):
    reset_state("cloud_coder")
    st.rerun()

st.divider()
with st.expander("🛠️ For developers: inspect an agent or a session"):
    render_inspector(client)
