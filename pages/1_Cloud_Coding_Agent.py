"""Demo 1 – "Run in the cloud": hand a coding task to a Managed Agent, review the diff, ask for changes."""
import io
import zipfile
from pathlib import Path

import streamlit as st

from ma_client import ArkError, user_message
from ui_common import (demo_state, drive, ensure_agent, ensure_environment, new_session, page_header,
                       render_log, render_outputs, render_pending_approvals, render_session_stats,
                       require_client, reset_state, short_id, start_turn, toolset, ui_user)

page_header(
    "Cloud Coding Agent", "☁️",
    "This is what a **\"Send to cloud\"** button in a coding tool (Cursor, Kilo Code, Cline…) could do. "
    "You pick a project and describe a task. A BytePlus Managed Agent copies the project into its own "
    "**cloud sandbox**, writes the code, **runs the tests**, and sends back a **diff** for you to review. "
    "Then you can ask for changes: the **same session** continues, with the files and history it already has.",
    ["Files API upload + mount", "cloud sandbox (bash, edit, pytest)", "live event stream",
     "session outputs (changes.patch)", "follow-ups in the same session", "optional approval for shell commands"],
)
client = require_client()
S = demo_state("cloud_coder")

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample-app"
MOUNT_PATH = "project/project.zip"          # -> /mnt/session/uploads/project/project.zip

SYSTEM = """You are a senior software engineer. A developer has handed you a task on their project.
You work in a cloud sandbox; the developer reviews your work as a diff.

Setup (only if /workspace/project does not exist yet):
1. Unzip /mnt/session/uploads/project/project.zip into /workspace/project.
2. In /workspace/project run:
   git init -q && git add -A && git -c user.name=agent -c user.email=agent@example.com commit -qm baseline && git tag baseline
3. Install the project's dependencies (pip install -r requirements.txt if it exists; npm install if package.json exists).
4. Run the existing tests once, so you know the starting state.

How to work:
- Read the relevant code before changing it. Make the smallest change that fully solves the request,
  in the project's existing style.
- Add or update tests for what you changed. Run the whole test suite; fix failures before you finish.
- Never edit files under /mnt/session/uploads (read-only). Work only in /workspace/project.
- Do not commit; the developer reviews the diff first.

At the end of EVERY turn (including follow-up requests):
1. In /workspace/project run: git add -A && git diff --cached baseline > /mnt/session/outputs/changes.patch
   (this is the full change since the start, so it includes earlier turns too).
2. Write /mnt/session/outputs/summary.md with: ## What I changed (bullets), ## Files touched,
   ## Tests (the exact command and the pass/fail counts), ## Notes for the reviewer.
3. Reply in chat with 3-6 short bullets and the test result. Do not paste the whole diff in chat."""

EXAMPLES = {
    "Add a feature: health check endpoint":
        "Add a GET /health endpoint that returns {\"status\": \"ok\", \"products\": <number of products>}. "
        "Add a test for it.",
    "Fix a bug report: discount applied twice":
        "Bug report from a customer: \"I bought 3 loaves of bread (4.50 each). The cart says the total is "
        "10.93, but with your 10% bulk discount it should be 12.15.\" Find the cause, fix it, and add a test "
        "that would have caught it.",
    "Fix a bug report: remove deletes everything":
        "Bug report: \"I had 3 apples in my cart and removed 1, but all 3 disappeared.\" "
        "DELETE /carts/<id>/items/<sku>?quantity=1 should only remove that many units. Fix it and add tests, "
        "including what happens when you remove more units than are in the cart.",
    "Add a feature: coupon codes":
        "Add coupon codes. POST /carts/<id>/coupon with {\"code\": \"WELCOME5\"} gives 5.00 off the total "
        "(never below zero). Unknown codes return 400. Show the coupon in the cart JSON. Add tests.",
    "Add input validation":
        "Validate input on POST /carts/<id>/items: quantity must be a whole number from 1 to 99, otherwise "
        "return 400 with a clear error message. Add tests.",
}
FOLLOW_UPS = ["Also return the app version in the /health response",
              "Rename the test file you added to match the existing naming style",
              "Explain the root cause of the bug in two sentences for the changelog"]


def zip_folder(folder: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            rel = f.relative_to(folder)
            if f.is_file() and not any(p in ("__pycache__", ".pytest_cache", ".git", "node_modules", ".venv")
                                       for p in rel.parts):
                z.write(f, rel.as_posix())
    return buf.getvalue()


def agent_builder(ask_bash: bool):
    def build(model: str) -> dict:
        configs = [{"name": "bash", "enabled": True, "permission_policy": {"type": "always_ask"}}] if ask_bash else []
        # web tools are not needed for working on a local project: turn them off
        configs += [{"name": n, "enabled": False} for n in ("web_search", "web_fetch")]
        return {"name": f"demo-coder-{short_id()}", "description": "Cloud coding agent (Send to cloud demo)",
                "model": {"id": model}, "system": SYSTEM, "tools": [toolset("always_allow", configs=configs)]}
    return build


if not S["session_id"]:
    st.subheader("1. Choose the project")
    source = st.radio("Project", ["Sample shop API (bundled in this repo)", "Upload my own project (.zip)"],
                      horizontal=True, label_visibility="collapsed")
    upload = None
    if source.startswith("Upload"):
        upload = st.file_uploader("Project as a .zip file (up to 100 MiB)", type=["zip"])
    else:
        with st.expander("What is in the sample project?"):
            st.markdown((SAMPLE_DIR / "README.md").read_text())

    st.subheader("2. Describe the task")
    ex = st.selectbox("Example tasks", ["(type your own)"] + list(EXAMPLES))
    task = st.text_area("Task", value=EXAMPLES.get(ex, ""), height=110)
    ask_bash = st.toggle("Ask me before the agent runs each shell command", value=False,
                         help="Uses permission_policy always_ask on the bash tool. Good for showing the approval "
                              "flow; slower for real work.")

    ready = bool(task.strip()) and (upload is not None or not source.startswith("Upload"))
    if st.button("☁️ Send to cloud", type="primary", disabled=not ready):
        try:
            with st.spinner("Uploading the project and starting a session…"):
                data = upload.getvalue() if upload else zip_folder(SAMPLE_DIR)
                f = client.upload_file("project.zip", data, "application/zip")
                env_id = ensure_environment(client)
                agent = ensure_agent(client, f"coder:{ask_bash}", agent_builder(ask_bash))
                new_session(client, S, agent, env_id, f"Cloud coding – {task[:60]}",
                            [{"type": "file", "file_id": f["id"], "mount_path": MOUNT_PATH}])
        except ArkError as e:
            st.error(f"HTTP {e.status} from `{e.method} {e.path}`: {e.message}")
            st.stop()
        S["extra"]["project"] = upload.name if upload else "sample shop API"
        S["extra"]["size_kb"] = round(len(data) / 1024)
        msg = f"The project is mounted at /mnt/session/uploads/{MOUNT_PATH}\n\nTask: {task}"
        start_turn(S, [user_message(msg)], [ui_user(task, f"📦 {S['extra']['project']} "
                                                          f"({S['extra']['size_kb']} KB) sent to the cloud sandbox")])
else:
    c1, c2 = st.columns([4, 1])
    c1.caption(f"Project: **{S['extra'].get('project')}** · each follow-up continues in the same session, "
               "so the agent keeps its files, installed packages and history.")
    if c2.button("🆕 New task", disabled=S["running"]):
        reset_state("cloud_coder")
        st.rerun()
    render_session_stats(S)

# Created before drive() so it stays usable while the agent works (steer it mid-task).
if S["session_id"] and not S["pending"]:
    if not S["running"]:
        st.caption("Try a follow-up: " + " · ".join(f"*{f}*" for f in FOLLOW_UPS))
    q = st.chat_input("Steer the agent while it works" if S["running"] else "Ask for a change, e.g. 'Also add a test for…'")
    if q:
        start_turn(S, [user_message(q)], [ui_user(q, "sent while the agent was running" if S["running"] else "")])

render_log(S)
render_pending_approvals(S)
drive(client, S)
render_outputs(client, S, "📦 Result for review: summary and diff")
if S["session_id"] and not S["running"] and S["files"]:
    st.caption("To apply the diff to your own copy of the project: `git apply changes.patch`")
