# What you can build with BytePlus Managed Agents

*A planning guide for demos and explainer videos. Written 2026-12-07 from the BytePlus ModelArk
documentation (`https://ai.byteplus.com/ark/llms.txt`).*

---

## How to use this document

This document describes **five products you could build on BytePlus Managed Agents**. Each one
is written so you can turn it into:

- **a demo**: what the viewer sees on screen, step by step, and what you need to build;
- **an explainer video**: a one-line hook, an everyday comparison, and the main points to show.

Every idea also lists the **BytePlus features it shows off**, with the name of the documentation
page, so you can look up the exact API when you build it.

The ideas are ordered from "closest to the coding-platform pitch" to "general business use".
There is a summary table and a suggested build order at the end.

---

## First, a two-minute refresher

If you remember only one thing, remember this:

> **With a normal AI model API, *your* program has to run the agent.** It asks the model what to
> do, carries out the action (for example, runs a command), sends the result back, and repeats.
> It also has to provide a safe computer for the commands to run on.
>
> **With Managed Agents, BytePlus runs the agent for you.** BytePlus runs that loop on its servers
> and gives each task its own private Linux computer (a *sandbox*). Your program only sends
> messages and watches the progress.

Everything in Managed Agents is built from four pieces. Think of them like a restaurant:

| Piece | Restaurant comparison | What it really is |
|---|---|---|
| **Agent** | The recipe | A saved setup: which AI model, the instructions (system prompt), and which tools it may use. You create it once and reuse it. |
| **Environment** | The kitchen | The settings for the sandbox computer: size, internet access rules, and pre-installed software. |
| **Session** | One customer's order | One job running in its own sandbox. It remembers the conversation and keeps its files between messages. |
| **Events** | The waiter's messages | Small messages that go back and forth: your instructions in, and the agent's thoughts, actions and answers out, streamed live. |

Some words you will meet below:

- **Sandbox:** the private Linux computer a session gets. It has Python, Node.js, Go, Java and
  other languages already installed, plus `git`. It is deleted or put to sleep when not needed.
- **Tool:** an action the agent can take, such as "run this shell command" (`bash`), "read a
  file" (`read`), or "change this text in a file" (`edit`).
- **Custom tool:** an action that *your own app* carries out when the agent asks. The agent
  pauses, your app does the work (for example, looks up an order), and sends back the result.
- **MCP server:** a standard way to plug a ready-made set of tools (for example, a GitHub or
  Jira connector) into an agent.
- **Vault:** a safe place to store passwords and tokens. The agent never sees the real secret; it
  sees a stand-in, and BytePlus swaps in the real secret as the request leaves the sandbox.
- **Streaming (SSE):** the live feed of events from a session, so a web page can show progress as
  it happens.

---

## Idea 1 – "Run in the cloud" button for coding tools

### In one sentence

A developer working in a code editor clicks **"Send to cloud"**, describes a task, and an agent
on BytePlus writes the code in a sandbox, tests it, and hands it back for review. The developer
can then say "now change X", and the same agent continues.

### The everyday problem it solves

Coding assistants such as Cline, Kilo Code and Roo Code run on the developer's own laptop. While
the agent works, the laptop is busy, the developer has to wait, and closing the laptop stops the
work. Building cloud machines to run these agents takes a company weeks to months of work.
Managed Agents provides those cloud machines, the agent loop and the saved sessions ready-made.

### Who would want it

Makers of coding tools that do not have their own cloud (Cline, Kilo Code, Roo Code), and
companies that want a "background coding agent" for their own developers.

### What the viewer sees (demo storyboard)

1. A code editor (or a simple web page that looks like one) with a small project open.
2. The developer types: *"Add a `/health` endpoint and write a test for it"* and clicks
   **Send to cloud**.
3. A side panel shows live progress: *cloning repo… reading `app.py`… editing `app.py`…
   running `pytest`… 5 tests passed*.
4. The panel shows a **diff** (the lines added and removed) and a short summary.
5. The developer types a follow-up: *"Also return the app version in the response."*
   The agent picks up where it left off (no re-cloning, no re-explaining) and updates the diff.
6. Optional: the developer closes the page, opens it again later, and the session is still there.

### How it works behind the scenes

1. **Setup (once):** create an Agent with a coding system prompt and the base toolset, and an
   Environment with the right packages pre-built so sessions start quickly.
2. **The code goes in:** either the agent runs `git clone` itself, or the editor zips the project
   folder and uploads it, and it appears inside the sandbox.
3. **The task runs:** the app sends a `user.message` event and listens to the live event stream.
4. **The code comes out:** the agent writes a patch file to `/mnt/session/outputs/`, which the app
   downloads; or the agent pushes a branch to GitHub.
5. **Follow-ups:** the app sends another `user.message` to the *same* session. The sandbox still
   has the files, installed packages and conversation.

### BytePlus features it shows

| Feature | What it does, in plain words | Docs page |
|---|---|---|
| Base toolset `agent_toolset_20260916` | Gives the agent `bash`, `read`, `write`, `edit`, `glob`, `grep` | `tools` |
| Cloud sandbox | Ubuntu machine with Python, Node, Go, Rust, Java and more already installed | `cloud-sandbox-reference` |
| Environment builds | Pre-installs the project's packages once, so later sessions start in seconds | `configure-cloud-environment` |
| Upload and mount files | Puts the developer's project into the sandbox | `upload-and-mount-files` |
| Session outputs | Lets the app download files the agent produced (the patch) | `upload-and-mount-files` |
| Live event stream | Shows every step as it happens | `session-event-stream` |
| Saved session state | Follow-ups continue with the same files; an idle session is kept for up to 21 days | `manage-session` |
| Plan mode (optional) | The agent first proposes a plan, and changes files only after you approve | `ma-plan-mode` |
| Fork session (optional) | Try a second approach without losing the first | `fork-session` |

### What to build for the demo

- A small sample project (for example a Flask app with a few tests).
- A thin client: a VS Code command, a command-line script, or a Streamlit page. The existing
  `ma_client.py` in this repo already handles sessions, streaming and follow-ups.
- A diff viewer (Streamlit can show a patch with syntax colouring).

### Watch out for

- **Start-up time.** Use an environment build or a standalone sandbox instance, otherwise each
  session may spend minutes installing packages.
- **No Docker** inside the sandbox, and about **10 GiB** of disk.
- **Models:** only BytePlus-hosted models (Seed, DeepSeek V4, GLM-5.2), not Claude or GPT.

### Explainer video angle

- **Hook:** *"What if your coding assistant kept working after you closed your laptop?"*
- **Comparison:** handing a task to a colleague who has their own desk, instead of having them
  sit at your computer.
- **Main points:** (1) send the task, (2) watch it work live, (3) review the diff, (4) ask for a
  change and see it continue from where it was.

---

## Idea 2 – Bug ticket to pull request, automatically

### In one sentence

When someone labels a GitHub issue **"agent-fix"**, an agent automatically reproduces the bug,
writes a fix, runs the tests until they pass, and opens a pull request for a human to review.

### The everyday problem it solves

Teams have long lists of small bugs that nobody has time for. Each fix is simple but still takes
an engineer 30–60 minutes of setup, reading and testing. An agent can do the first draft while the
team sleeps, and an engineer only reviews it.

### Who would want it

Engineering teams, open-source maintainers, and coding platforms that want to offer
"auto-fix" as a feature.

### What the viewer sees (demo storyboard)

1. A GitHub issue: *"Discount is applied twice when the cart has 3+ items."*
2. Someone adds the label **agent-fix**.
3. A dashboard shows a new session starting, with live steps: *cloning… writing a test that
   reproduces the bug… test fails as expected… fixing `cart.py`… all tests pass… pushing branch*.
4. A pull request appears on GitHub, linked to the issue, with an explanation of the fix.
5. The agent posts a comment on the issue: *"I opened PR #42."*

### How it works behind the scenes

1. **Trigger:** GitHub sends a message (a GitHub webhook) to **a small server you run** when the
   label is added. BytePlus does not listen to GitHub directly; your server is the bridge.
2. **Start:** your server calls *Create session* with the issue text as the first message
   (`initial_events`).
3. **Credentials:** the GitHub token is stored in a **Vault**, so the agent can use it without
   ever seeing the real value.
4. **Work until done:** **Goal** mode tells the agent "keep going until all tests pass", so it
   does not stop after one attempt.
5. **Finish:** the agent pushes a branch and opens the pull request through GitHub's API.
6. **Notify:** BytePlus **webhooks** tell your server when the session finishes, so it can post
   the result or alert the team.

**A variation for a second video: nightly maintenance.** A **deployment** starts a session on a
timer (for example every night at 2 a.m.) with the task *"Update outdated dependencies, fix
anything that breaks, and open one pull request."*

### BytePlus features it shows

| Feature | What it does, in plain words | Docs page |
|---|---|---|
| Create session with `initial_events` | Starts the work in the same call that creates the session | `start-session` |
| Vaults (`environment_variable` / `env_oauth`) | Stores the GitHub token safely; the real token is added only on the way out | `use-vaults-authentication` |
| Goal mode | The agent keeps taking turns until the goal is reached or it is stuck | `goal` |
| Limited network | Lets the sandbox reach only GitHub and package registries | `configure-cloud-environment` |
| Webhooks | BytePlus calls your server when a session changes state (for example, finishes) | `receive-webhook-events` |
| Deployments (variation) | Starts sessions on a schedule or with one API call | `schedule-agent-runs` |

### What to build for the demo

- A test GitHub repository with a real, simple bug and a test suite.
- A small web server (for example FastAPI) that receives GitHub's webhook and BytePlus's webhook.
- A dashboard page showing the session's live steps (reuse the streaming code from this repo).

### Watch out for

- **Test the GitHub token first.** The vault swaps in the real token only when a program sends it
  *unchanged in a request header*. Calls to GitHub's API with `curl -H "Authorization: Bearer
  $GITHUB_TOKEN"` fit that rule. Plain `git clone https://…` does not, because git encodes the
  token differently. Try `git -c http.extraHeader="Authorization: Bearer $GITHUB_TOKEN" clone …`
  and confirm it works. If it does not, upload the code instead, or have your server do the clone
  and push. Also add both `github.com` and `api.github.com` to the credential's allowed hosts.
- The sandbox does not list the `gh` command-line tool. Use `curl` with GitHub's REST API, or
  install `gh` through the environment's package or setup-script settings.
- Keep a human review step: the agent opens a pull request but never merges it.

### Explainer video angle

- **Hook:** *"Label a bug before lunch. Review the fix after lunch."*
- **Comparison:** a junior teammate who picks up small tickets on their own and always asks for
  review before merging.
- **Main points:** (1) the label is the trigger, (2) the agent proves the bug with a failing test,
  (3) it keeps going until tests pass, (4) a human approves the pull request.

---

## Idea 3 – An agent that uses your company's own systems

### In one sentence

A coding or support agent that can also **use internal company systems**, such as checking a
deployment's status, creating a ticket, or applying the team's coding rules, by asking your app
to do those actions for it.

### The everyday problem it solves

A general AI assistant knows how to code, but it does not know *your* company: your deployment
tool, your ticket system, your rules for code review. Connecting it to those systems normally
means writing and hosting a lot of glue code. Managed Agents offers two simple ways to connect
them: **custom tools** and **MCP servers**. **Skills** can also teach the agent your team's rules.

### Who would want it

Companies with internal tools (deployment dashboards, ticketing, feature flags), and coding
platforms that want their agent to work with a customer's own systems.

### What the viewer sees (demo storyboard)

1. A developer asks: *"Review my change and tell me if it is safe to deploy."*
2. The agent reads the code changes, then the screen shows **"Agent wants to use:
   `get_deploy_status`"**. The demo app looks up a (fake) deployment system and returns
   *"Last deploy failed: database migration timeout."*
3. The agent checks the code against the **team's review checklist** (a skill) and points out two
   rule breaks.
4. The agent asks to use **`create_ticket`**. The screen shows **Approve / Deny**. The user clicks
   Approve, and a ticket appears in the fake ticket system.
5. Final answer: a short review with the deployment risk and the ticket link.

### How it works behind the scenes

1. The agent is set up with **custom tools**, each described by a name, a sentence about what it
   does, and the inputs it needs (a JSON schema).
2. When the agent wants one, the session pauses and sends an `agent.custom_tool_use` event.
3. Your app runs the real action and replies with `user.custom_tool_result`.
4. Actions with side effects (such as creating a ticket) use the `always_ask` **permission
   policy**, so a person must approve first (`user.tool_confirmation`).
5. The team's coding rules are packaged as a **skill**, a folder of instructions the agent can
   read when it needs them.

### BytePlus features it shows

| Feature | What it does, in plain words | Docs page |
|---|---|---|
| Custom tools | The agent asks; your app does the action and sends back the result | `tools` |
| MCP servers | Plug in a ready-made set of tools (for example a GitHub or Jira connector) | `mcp` |
| Tool permission policy | Choose which actions run automatically and which need a person to approve | `tool-permission-policy` |
| Skills | Reusable packs of instructions and know-how (for example your review checklist) | `skills` |
| Vaults | Stores the passwords for MCP servers and other services | `use-vaults-authentication` |

### What to build for the demo

- A fake "company system" with two endpoints (deployment status, create ticket). The original
  `ByteDance-Managed-Agent` repo's `helpdesk_backend.py` does something similar for the IT Helpdesk
  demo, so copy that pattern.
- A skill containing a short review checklist (for example 6–8 team rules).
- A page with Approve / Deny buttons (`ui_common.py` in this repo already has them, from the Research with Approval demo).

### Watch out for

- Custom tools wait for your app. If your app is offline, the session waits too.
- MCP tools run on BytePlus's side, so the MCP server must be reachable from the internet.

### Explainer video angle

- **Hook:** *"A smart assistant is useful. A smart assistant that knows your company's systems is
  a teammate."*
- **Comparison:** a new hire who knows how to code but has to ask you for access to each internal
  system; custom tools are those access requests.
- **Main points:** (1) the agent decides it needs company data, (2) your app answers, (3) risky
  actions wait for a person, (4) team rules come from a skill.

---

## Idea 4 – One backend, many users: a hosted coding assistant service

### In one sentence

A web app where **every user gets their own private agent session**, with their own files and
their own GitHub access, all running on one shared BytePlus setup.

### The everyday problem it solves

A tool like Claude Code is built for one developer at a time on their own machine. A company that
wants to offer an AI coding assistant to *thousands* of users needs to keep each user's code,
history and passwords separate, and needs to run many jobs in parallel. Managed Agents is built
for this: sessions are isolated from each other, and each one can use a different user's vault.

### Who would want it

Coding-education platforms, internal developer platforms at large companies, and startups that
want to offer "AI developer as a service" without running their own servers.

### What the viewer sees (demo storyboard)

1. A split screen with two users, **Alice** and **Bob**, logged into the same web app.
2. Alice asks for a change to *her* repository; Bob asks for a change to *his*.
3. Both sessions run **at the same time**, each with its own live progress panel.
4. Alice's agent can see only Alice's repository. When the demo tries to reach Bob's repository
   from Alice's session, access is refused.
5. An admin view shows both sessions, how long each ran, and the token usage
   (which is what you are billed on).

### How it works behind the scenes

1. **One agent, many sessions.** The app creates one Agent and one Environment, then one Session
   per user task. Many sessions can run in parallel from the same agent.
2. **One vault per user.** Each user's GitHub token goes into their own vault. When a session is
   created for Alice, the app attaches only Alice's vault (`vault_ids`). The BytePlus Vaults page
   uses this exact Alice-and-Bob example.
3. **Isolation.** Each session has its own sandbox, files and history.
4. **Usage and cost.** `session.usage` events report token use, and the session record shows how
   many seconds it actually ran. Running time is charged at $0.08 per hour, and an idle session
   (waiting for the user) is not charged for running time.

### BytePlus features it shows

| Feature | What it does, in plain words | Docs page |
|---|---|---|
| Parallel sessions | Many tasks run at the same time from one agent | `overview` |
| Per-user vaults | Each user's passwords stay separate | `use-vaults-authentication` |
| Session isolation | Each session has its own sandbox, files and history | `overview`, `cloud-sandbox-reference` |
| Session usage | Token counts and running time per session, for billing your own users | `manage-session` |
| Session list, title and tags | Find and organise sessions per user | `manage-session` |

### What to build for the demo

- Two test GitHub accounts or two test repositories, each with its own token.
- A simple login switch (Alice / Bob) in Streamlit and two progress panels side by side.
- An admin table built from the *List sessions* and *Get session* APIs.

### Watch out for

- An account can create up to **1,000 agents**. Reuse one agent for all users rather than
  creating one per user.
- Check BytePlus's concurrency limits for your account before promising "thousands at once".

### Explainer video angle

- **Hook:** *"One AI developer is a tool. One for every user is a product."*
- **Comparison:** an apartment building: shared walls and plumbing (one BytePlus setup), but every
  tenant has their own locked flat (session) and their own keys (vault).
- **Main points:** (1) same app, two users, (2) separate work running at once, (3) separate keys,
  (4) per-user cost tracking.

---

## Idea 5 – Non-coding agents on the same platform

### In one sentence

The same building blocks power **business agents** as well as coding agents: data analysis,
research, sales lead screening, IT helpdesk and video creation.

### Why it belongs in the story

It shows a coding platform (or any customer) that the investment is reusable: the same sessions,
sandboxes, tools and approvals work for many kinds of jobs. BytePlus's own overview lists
*IT ticket handling, automatic report generation, supplier email handling, code review and
documentation, and sales lead screening* as proven uses.

### You already have these demos

The original [ByteDance-Managed-Agent](https://github.com/ankssri/ByteDance-Managed-Agent) repository contains
five working demos with recorded results (see its `README.md`):

| Demo | What it shows |
|---|---|
| Data Analyst | Upload a CSV; get charts and a written report back |
| Research with Approval | Web research where risky steps need a person's approval |
| Sales Lead Team | Several agents working in parallel as a team |
| IT Helpdesk with Memory | Custom tools plus memory that persists across sessions |
| AI Video Studio | Image and video generation tools producing a short video |

### Explainer video angle

- **Hook:** *"One engine, many jobs."*
- **Main point:** show a fast montage of all five demos, then the same four building blocks
  (Agent, Environment, Session, Events) underneath each one.

---

## Summary: all five ideas at a glance

| # | Idea | Main audience | Main features shown | Build effort* |
|---|---|---|---|---|
| 1 | "Run in the cloud" button for coding tools | Coding-tool makers | Sandbox, streaming, saved sessions, follow-ups, outputs | Medium |
| 2 | Bug ticket to pull request | Engineering teams | `initial_events`, Vaults, Goal mode, webhooks, deployments | Medium–High |
| 3 | Agent using company systems | Enterprises | Custom tools, MCP, approvals, skills | Low–Medium (reuse existing demo code) |
| 4 | One backend, many users | Platforms and startups | Parallel sessions, per-user vaults, usage tracking | Medium |
| 5 | Non-coding agents | Any business | Already built | Done |

\* Effort is a rough guess for a demo, not a production product.

## Suggested build order

1. **Idea 1 first.** It is the core of the coding-platform pitch, and its parts (sandbox,
   streaming, follow-ups) are reused by every other coding idea.
2. **Idea 3 next.** It is quick, because the repo already has custom-tool and approval code.
3. **Idea 2.** It adds automation (triggers, Goal mode, webhooks). Do the GitHub token test from
   its "Watch out for" section on day one.
4. **Idea 4 last.** It mostly reuses Idea 1, adding a second user and an admin view.

## Facts to keep handy for scripts and slides

- Sandbox: Ubuntu 22.04, about 10 GiB disk, sizes from 2 vCPU / 4 GiB up to 16 vCPU / 32 GiB.
- Pre-installed languages: Python, Node.js, Go, Rust, Java, Ruby, PHP, C/C++, plus `git`.
- Not included: Docker, a desktop, running database servers.
- Models: `dola-seed-2-1-turbo`, `seed-2-0-lite`, `deepseek-v4-pro`, `deepseek-v4-flash`,
  `glm-5-2`.
- Price: model tokens + **$0.08 per hour** of running time (charged only while the agent is
  working) + **$0.006 per web search** (`web_fetch` free for a limited time).
- Idle sessions are kept, with their files, for up to **21 days** of inactivity.
- API base URL (Singapore): `https://ark.ap-southeast.bytepluses.com/api/v3`.

## Sources

All pages are at `https://ai.byteplus.com/ark/region:ap-southeast-1/docs/<page>.md`:
`overview`, `quick-start-code`, `tools`, `tool-permission-policy`, `mcp`, `skills`,
`cloud-sandbox-reference`, `configure-cloud-environment`, `start-session`, `manage-session`,
`session-event-stream`, `upload-and-mount-files`, `use-vaults-authentication`, `goal`,
`ma-plan-mode`, `fork-session`, `receive-webhook-events`, `schedule-agent-runs`,
`model-parameter-support`, `model-pricing`.

See also `docs/coding-platforms-use-case.md` for the feasibility analysis behind Ideas 1 and 2.
