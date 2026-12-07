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
| `app.py` | The Streamlit home page: list of demos, plus an inspector to look at any agent or session. |
| `pages/1_Cloud_Coding_Agent.py` | **Demo 1**: the "Send to cloud" flow described above. |
| `sample-app/` | A small shop API (Python, Flask) with 9 passing tests and two hidden bugs, used as the project the agent works on. |
| `ma_client.py` | A small Python client for the Managed Agents REST API (agents, environments, sessions, events, files). |
| `ui_common.py` | Shared Streamlit pieces: sidebar, live event log, approval buttons, output file viewer. |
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

You can also paste the key into the sidebar instead. The default base URL is
`https://ark.ap-southeast.bytepluses.com/api/v3`; change it under **Advanced** in the sidebar.

### Run without an API key (mock mode)

The mock server pretends to be the Managed Agents API. It does not call any model. It plays back a
scripted coding run (unzip, install, edit, run tests) and returns a sample `changes.patch` and
`summary.md`. This is useful for checking the UI or rehearsing a demo offline.

```bash
python mock_server.py                     # terminal 1: listens on http://127.0.0.1:8787
ARK_BASE_URL=http://127.0.0.1:8787/api/v3 ARK_API_KEY=mock streamlit run app.py   # terminal 2
```

## Demo 1 walkthrough: Cloud Coding Agent

1. **Choose the project.** Use the bundled sample shop API, or upload your own project as a `.zip`.
2. **Describe the task.** Pick an example (a new feature, or a customer bug report) or type your own.
   Optionally switch on *"Ask me before the agent runs each shell command"* to show the approval flow.
3. Click **Send to cloud**. Behind the scenes the app:
   - zips the project and uploads it with the Files API (`POST /files`);
   - creates an environment with `flask`, `pytest` and `requests` pre-installed (`POST /environments`);
   - creates the coding agent with its rules in the system prompt (`POST /agents`);
   - starts a session with the zip mounted at `/mnt/session/uploads/project/project.zip` (`POST /sessions`);
   - sends the task as a `user.message` and shows the live event stream.
4. **Watch it work.** The log shows each tool call: unzipping, `git init`, `pip install`, reading files,
   editing, running `pytest`.
5. **Review the result.** When the agent finishes, `changes.patch` (shown with green and red lines) and
   `summary.md` appear under *Result for review*. To apply the patch to your own copy: `git apply changes.patch`.
6. **Ask for a change.** Type a follow-up in the chat box. It runs in the **same** session, so the agent
   keeps its files, installed packages and memory of the conversation. The new patch includes all changes
   since the start.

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
- **Copied and adapted:** `ui_common.py` (environment now pre-installs `flask`, `pytest`, `requests`; `.patch` and
  `.diff` files are shown as coloured diffs and opened by default), `app.py` (coding demo list; the inspector
  is kept, the export section is dropped).
- **Copied docs:** the three documents in `docs/`, written during the feasibility study.
- **New:** `pages/1_Cloud_Coding_Agent.py`, `sample-app/`, `docs/demo-bugs.md`, this README.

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
