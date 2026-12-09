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
STEPS = ["Connect", "Describe the task", "Agent works", "Review and change"]
ss = st.session_state
ss.setdefault("_view", None)  # a step the user went back to via the step bar (None = the natural step)


def natural_step() -> int:
    """The step the work is at: where the page goes unless the user navigates back."""
    if not ss.get("_connected"):
        return 1
    if not S["session_id"]:
        return 2
    if S["running"] or S["pending"] or not S["turns"]:
        return 3
    return 4


def reachable(i: int) -> bool:
    connected, has_session = bool(ss.get("_connected")), bool(S["session_id"])
    return {1: True, 2: connected, 3: connected and has_session,
            4: connected and has_session and S["turns"] > 0}[i]


def shown_step() -> int:
    nat = natural_step()
    if nat == 1 or S["running"] or S["pending"]:
        return nat  # while the agent works, the page stays on step 3
    v = ss["_view"]
    return v if v and reachable(v) else nat


def step_bar(step: int) -> None:
    """Clickable steps: finished steps take you back, later steps stay disabled until reached."""
    busy = S["running"] or bool(S["pending"])
    cols = st.columns(len(STEPS))
    for i, (col, name) in enumerate(zip(cols, STEPS), 1):
        label = f"✓ {name}" if i < step else f"{i} · {name}"
        help_ = ("Please wait: the agent is working." if busy and i != step
                 else None if reachable(i) else "You will get here after the earlier steps.")
        if col.button(label, key=f"nav_{i}", width="stretch", type="primary" if i == step else "secondary",
                      disabled=(i != step and (busy or not reachable(i))), help=help_):
            if i != step:
                ss["_view"] = i
                st.rerun()


def begin_turn(text: str) -> None:
    """Remember where this turn's log starts (so the page can show only the current turn), then send."""
    S["extra"]["turn_start"] = len(S["log"])
    S["extra"]["turn_no"] = S["extra"].get("turn_no", 0) + 1
    start_turn(S, [user_message(text)], [ui_user(text)])


# ------------------------------------------------------------------ header
st.title("☁️ Run a coding task in the cloud")
st.markdown("Hand off **long-running coding work**, such as building a feature, fixing a bug or writing tests, to a "
            "**BytePlus Managed Agent**. It works on a copy of the project in its own private cloud computer "
            "(a *sandbox*), runs the tests, and gives you the changed code to review. Your computer stays free.")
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
step = shown_step()
step_bar(step)

# ------------------------------------------------------------------ step 1: connect
client = connection_panel(edit=(step == 1))
if client is None:
    st.stop()

# ------------------------------------------------------------------ step 2: describe the task
if step == 2:
    prev = S["extra"] if S["session_id"] else {}  # came back from a finished task: start from what was asked
    if prev:
        st.info("Your previous task and its result are kept: click **4 · Review and change** above to go back to "
                "them. Pressing **Run in cloud** here starts a **new** task in a fresh sandbox.")
    sources = ["The sample shop project (included in this demo)", "My own project (upload a .zip file)"]
    options = ["✍️ Write my own task"] + list(EXAMPLES)
    with st.container(border=True):
        st.markdown("### Step 2 · Choose a project and describe the task")
        source = st.radio("Which project should the agent work on?", sources,
                          index=sources.index(prev["source"]) if prev.get("source") in sources else 0)
        upload = None
        if source.startswith("My own"):
            upload = st.file_uploader("Your project as a .zip file", type=["zip"])
        else:
            with st.expander("What is the sample shop project?"):
                st.markdown((SAMPLE_DIR / "README.md").read_text())

        ex = st.selectbox("Pick an example task, or choose the first option and write your own", options,
                          index=options.index(prev["example"]) if prev.get("example") in options else 0)
        task = st.text_area("What should the agent do?", height=120,
                            value=EXAMPLES.get(ex) or (prev.get("task", "") if prev.get("example") == ex else ""),
                            placeholder="For example: Add a GET /health endpoint that returns status ok. Add a test.")
        with st.expander("Options"):
            ask_bash = st.toggle("Ask me before the agent runs each shell command", value=False,
                                 help="Shows the approval feature (permission policy always_ask). "
                                      "Slower, because the agent waits for you at every command.")

        ready = bool(task.strip()) and (upload is not None or not source.startswith("My own"))
        clicked = st.button("☁️ Run in cloud", type="primary", disabled=not ready, width="stretch")
        st.caption("Usually takes 1–5 minutes. You will see each step the agent takes.")
    if clicked:
        if S["session_id"]:  # a new task replaces the previous one on this page
            S = reset_state("cloud_coder")
        ss["_view"] = None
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
        S["extra"].update(example=ex, task=task, source=source, turn_start=0, turn_no=1)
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

if step == 3:  # came back to look at the steps of a finished run
    st.markdown("### Step 3 · What the cloud agent did")
    st.caption("Every request you sent and every action the agent took in its sandbox, in order. "
               "Click **4 · Review and change** above to go back to the result.")
    for e in S["log"]:
        render_entry(e, S)
    render_session_stats(S)
    st.stop()

# ------------------------------------------------------------------ step 4: review
result = (S.get("last_result") or {}).get("status")
if result == "done":
    st.success("✅ **Done.** The cloud agent finished your request. Its answer and the code changes are below. "
               "Review them, then ask for more changes if you want.")
elif result in ("error", "terminated", "failed", "timeout"):
    st.error("⚠️ **The run did not finish normally.** Click **✓ Agent works** above to see where it "
             "stopped. You can ask the agent to continue below, or start a new task.")
else:
    st.info("The agent stopped. You can send it a new instruction below.")

st.markdown("### Step 4 · Review the changes")
asked = [e for e in now if e.get("type") == "ui.user"]
replies = [e for e in now if e.get("type") == "agent.message"]
if asked:
    with st.chat_message("user"):
        st.markdown(asked[-1]["text"])
if replies:
    with st.chat_message("assistant"):
        st.markdown(text_of(replies[-1].get("content")))

render_outputs(client, S, "Change summary and code changes")
if S["files"]:
    st.caption("`summary.md` explains the change. `changes.patch` lists every line added (+, green) or removed "
               "(−, red) since the start of the session. To apply it to your own copy of the project, run "
               "`git apply changes.patch`.")

with st.container(border=True):
    st.markdown("#### Want something changed?")
    st.caption("Your request goes to the same cloud agent, in the same sandbox. It keeps the files and remembers "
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
st.caption(f"The agent took {n_actions} actions so far. To see each one, click **✓ Agent works** "
           "in the step bar at the top.")
render_session_stats(S)
if st.button("🆕 Start a new task"):
    ss["_view"] = 2
    st.rerun()

st.divider()
with st.expander("🛠️ For developers: inspect an agent or a session"):
    render_inspector(client)
