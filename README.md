# BytePlus Managed Agents for coding tools: proof of concept

This repo is a demo and proof of concept for one idea: a coding tool such as **Cursor, Kilo Code or
Cline** hands a coding task to a **BytePlus ModelArk Managed Agent** instead of doing the work on the
developer's laptop.

In plain words: the developer clicks something like **"Send to cloud"**. A copy of the project goes to
a private Linux computer in the cloud (the *sandbox*). An AI agent there reads the code, makes the change,
installs what it needs and runs the tests. The developer gets back a **diff** (a file listing exactly which
lines were added and removed) and a short summary, reviews it, and can ask for further changes in the same
conversation.

## What is in the repo

| Path | What it is |
|---|---|
| `app.py` | **The demo page**: one guided page with four clickable steps (connect, describe the task, agent works, review and change). |
| `coding_agent.py` | What the agent is told and allowed to do: its rules (system prompt), tools, the example tasks, and the code that zips the project. |
| `inspector.py` | A developer tool at the bottom of the page: look up any agent's saved settings or a session's full event history. |
| `sample-app/` | A small shop API (Python, Flask) with 9 passing tests and two hidden bugs, used as the project the agent works on. |
| `ma_client.py` | A small Python client for the Managed Agents REST API (agents, environments, sessions, events, files). |
| `ui_common.py` | Shared Streamlit pieces: the Connect step, the live activity log, approval buttons, the output file viewer. |
| `mock_server.py` | A fake Managed Agents API that runs on your machine, so you can try the UI without an API key. |
| `docs/coding-platforms-use-case.md` | Feasibility analysis: should coding platforms use Managed Agents, and for what. |
| `docs/what-you-can-build.md` | Five demo ideas, explained step by step, with notes for explainer videos. |
| `docs/coding-task-map.html` | Diagram of the coding tasks in a coding tool, marking which ones fit Managed Agents. |
| `docs/demo-bugs.md` | Presenter notes: the bugs planted in `sample-app` and the fixes to expect. |

## Setup

You need Python 3.10 or newer.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### Run against the real BytePlus API

```bash
export ARK_API_KEY=...        # your ModelArk API key
streamlit run app.py
```

The page opens at **Step 1 · Connect**: paste the key (or keep the one from `ARK_API_KEY`) and press
**Connect**. The default base URL is `https://ark.ap-southeast.bytepluses.com/api/v3`; change it under
**Advanced: API address** in the same box.

If you edit `ui_common.py`, `coding_agent.py` or `inspector.py` while the app is running, stop and restart
`streamlit run app.py`: Streamlit does not always reload changed helper files.

### Run without an API key (mock mode)

The mock server pretends to be the Managed Agents API. It does not call any model. It plays back a
scripted coding run (unzip, install, edit, run tests) and returns a sample `changes.patch` and
`summary.md`. This is useful for checking the UI or rehearsing a demo offline.

```bash
python mock_server.py                     # terminal 1: listens on http://127.0.0.1:8787
ARK_BASE_URL=http://127.0.0.1:8787/api/v3 ARK_API_KEY=mock streamlit run app.py   # terminal 2
```

## Walkthrough: the four steps on the page

A step bar at the top of the page shows where you are: **Connect › Describe the task › Agent works › Review and change**. Finished steps are buttons: click one to go back (for example to change the API key, reuse the task text for a new task, or reread every action the agent took). Steps you have not reached yet are greyed out, and while the agent is working the bar is locked so the live run is not interrupted.

1. **Connect.** Paste your ModelArk API key, pick the model, press **Connect**. The app checks the key once.
   Afterwards this box shrinks to one line ("✅ Connected…"); open it to change the model or to **clean up**
   (delete the agents, sessions and environment this browser tab created).
2. **Describe the task.** Choose the sample shop project or upload your own `.zip`. Pick an example task
   (a new feature, or a customer bug report) or write your own, then press **Run in cloud**.
   Under *Options* you can switch on *"Ask me before the agent runs each shell command"* to show the approval
   feature. Behind the scenes the app:
   - zips the project and uploads it with the Files API (`POST /files`);
   - creates an environment with `flask`, `pytest` and `requests` pre-installed (`POST /environments`);
   - creates the coding agent with its rules in the system prompt (`POST /agents`);
   - starts a session with the zip mounted at `/mnt/session/uploads/project/project.zip` (`POST /sessions`);
   - sends the task as a `user.message` and follows the live event stream.
3. **Agent works in the cloud.** A blue banner says the agent is working. Below it, each step appears in plain
   words as it happens: "Ran a command…", "Read the file…", "Edited the file…", with a one-line result under
   each. *Stop the agent* interrupts it. If approvals are on, a yellow banner asks you to Allow or Deny each
   command.
4. **Review and ask for changes.** A green banner says the agent has finished. You see your request, the
   agent's answer, then, under *Change summary and code changes*, `summary.md` and `changes.patch` (added lines in green, removed lines in red), each
   with a Download button. To apply the patch to your own copy: `git apply changes.patch`. Under
   *Want something changed?* click a suggested follow-up or write your own. It runs in the **same** session, so
   the agent keeps its files, installed packages and memory of the conversation, and the page goes back to
   step 3. **Start a new task** takes you back to step 2 with the previous task text filled in.

How the agent knows what "all changes" means: on its first turn it puts the original project under git and
tags it `baseline`. At the end of every turn it runs `git diff baseline` into `/mnt/session/outputs/changes.patch`.

## Roadmap (next demos)

These come from `docs/what-you-can-build.md`:

- **Idea 2: Parallel attempts (best-of-N).** Send the same task to 3 sessions at once (possibly with
  different models), run the tests in each, and show the diffs side by side so the developer picks the best.
- **Idea 3: Background bug-fixer.** A bug report comes in (for example a webhook from an issue tracker), a
  session starts on its own, and a fix plus a test is ready for review when the developer arrives.
- **Idea 4: Scheduled maintenance.** A *deployment* runs on a schedule, for example every night: update
  dependencies, run the tests and report what broke.
- **Idea 5: Multi-agent review.** A coordinator agent splits a large change between helper agents
  (coder, tester, reviewer).

## What was reused from the earlier repo

This repo started from [`ankssri/ByteDance-Managed-Agent`](https://github.com/ankssri/ByteDance-Managed-Agent),
which has five general demos (data analyst, research with approval, sales team, IT helpdesk, video studio).

- **Copied unchanged:** `ma_client.py`, `mock_server.py` (then extended with a scripted coding run),
  `requirements.txt`, `.gitignore`.
- **Copied and adapted:** `ui_common.py` (the sidebar became an in-page Connect step; the activity log uses
  plain-language labels; the environment pre-installs `flask`, `pytest`, `requests`; `.patch` files are shown
  as coloured diffs), and the inspector from the old `app.py` (now `inspector.py`).
- **Copied docs:** the three documents in `docs/`, written during the feasibility study.
- **New:** `app.py` (the guided page), `coding_agent.py`, `sample-app/`, `docs/demo-bugs.md`, this README.

## Why the project is uploaded as a zip instead of cloned from GitHub

The obvious design is to let the agent `git clone` the developer's repository. With BytePlus Managed Agents
today that is awkward for **private** repositories. Secrets are stored in a *vault*, and the vault only
swaps the real token into an HTTP header when that header is sent exactly as configured. `git` builds its
own headers, so the token is not reliably swapped in, and you would have to put the real token inside the
sandbox, where the agent can read it.

Uploading a zip avoids the problem: no secret ever enters the sandbox, and the developer's machine (or the
coding tool's backend) decides exactly which files are sent. The cost is that the agent returns a patch
rather than pushing a branch. For comparison, Anthropic's managed agents have a built-in
`github_repository` resource with a git proxy for this case.

## Useful facts about the sandbox

- Ubuntu 22.04, about 10 GiB of disk, **no Docker**. Sizes from `1x` (2 vCPU, 4 GiB RAM) to `8x`
  (16 vCPU, 32 GiB RAM).
- Mounted files are read-only under `/mnt/session/uploads/`. Files written to `/mnt/session/outputs/` can be
  downloaded by the app.
- A session that stays idle for 21 days is removed. Runtime costs $0.08 per hour and is charged only while
  the agent is running, plus model tokens.
