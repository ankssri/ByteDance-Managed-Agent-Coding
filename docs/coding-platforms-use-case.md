# Can coding-agent platforms (Cursor, Kilo Code, Cline, …) run on BytePlus Managed Agents?

*Feasibility analysis, based on the BytePlus ModelArk documentation read on 2026-12-07
(`https://ai.byteplus.com/ark/llms.txt` and the Managed Agents pages it links to).*

## Short answer

**Yes, with a clear shape.** Managed Agents can take a developer's coding task, do the work in a
cloud Linux sandbox, hand the code back, and then keep changing it when the developer asks for
more. The building blocks for every step exist in the documented API.

The catch is that Managed Agents was designed for **"background" or "cloud" agent work**
(long, asynchronous tasks), not for the fast, keystroke-level editing that happens inside the IDE.
So the pitch to a coding platform is not "move your whole product onto BytePlus". It is:
**"add a *Run in the cloud* / *background agent* button, and let BytePlus host the agent loop,
the sandbox and the session state for you."**

## 1. What Managed Agents gives you (in plain words)

With a normal model API, the coding tool itself runs the "agent loop": it asks the model what to
do, runs the command or file edit the model asked for, sends the result back, and repeats until
the job is done. Cline, Kilo Code and Roo Code work like this today, on the developer's laptop.

With **Managed Agents**, BytePlus runs that loop on its own servers. Each task (a **session**)
gets its own private Linux machine (a **sandbox**) where the agent can run shell commands and read,
write and edit files. The coding tool only has to send messages in and listen to the stream of
events that comes back.

| Concept | Meaning | API |
|---|---|---|
| Agent | Saved, versioned recipe: model, system prompt, tools, skills, MCP servers | `POST /api/v3/agents` |
| Environment | Sandbox settings: CPU/RAM size, network rules, pre-installed packages, setup script | `POST /api/v3/environments` |
| Session | One running task of an agent in an environment. Keeps history **and** the sandbox's files | `POST /api/v3/sessions` |
| Events | Messages in (`user.*`) and out (`agent.*`, `session.*`), streamed live over SSE | `POST /sessions/{id}/events`, `GET /sessions/{id}/events/stream` |

Base URL (Singapore region): `https://ark.ap-southeast.bytepluses.com/api/v3`, auth with
`Authorization: Bearer $ARK_API_KEY`. *(Source: quick-start-code.md)*

## 2. Does the sandbox suit coding work?

Yes. From `cloud-sandbox-reference.md`:

- **OS:** Ubuntu 22.04, x86_64, about **10 GiB** disk, network on by default.
- **Sizes (`config.spec`):** `1x` = 2 vCPU / 4 GiB, `2x` = 4 vCPU / 8 GiB, `4x` = 8 vCPU / 16 GiB,
  `8x` = 16 vCPU / 32 GiB.
- **Languages pre-installed:** Python 3.12+, Node.js 20+, Go 1.25+, Rust 1.77+, Java 21+,
  Ruby 3.3+, PHP 8.3+, GCC 13+. Package managers: pip, uv, npm, yarn, pnpm, cargo, maven,
  gradle, bundler, composer.
- **Tools pre-installed:** `git`, `curl`, `ripgrep`, `diff`, `patch`, `make`, `cmake`, `tmux`,
  `jq`, `ssh`. A `browser` template adds Chromium + Playwright (useful for testing web front ends).
- **Not available:** Docker (no CLI and no daemon), no desktop. Database *servers* are not
  running, only clients (SQLite works locally).
- **Network:** `unrestricted`, or `limited` with up to 64 `allowed_hosts` plus an
  `allow_package_managers` switch for npm/pip/cargo/etc.

The agent's built-in toolset `agent_toolset_20260916` is exactly what a coding agent needs:
`bash`, `read`, `write`, `edit` (string replacement), `glob`, `grep`, `web_fetch`, `web_search`.
*(Source: tools.md)*

## 3. The developer flow, step by step

Below is how "offload a coding task, get code back, ask for changes" maps onto the API.

### Step 1 – Get the developer's code into the sandbox

There is **no built-in "attach a Git repository" resource** in the session API (session
`resources` can be `file`, `memory_store` or `tos`). That leaves three documented routes:

1. **The agent clones the repo itself (recommended).** `git` is installed. Store the developer's
   GitHub/GitLab token in a **Vault** credential (`environment_variable` or `env_oauth`, e.g.
   `GITHUB_TOKEN`) and pass `vault_ids` when creating the session. The docs say the real key is
   swapped in "at the egress point", so the agent and the sandbox only see a placeholder.
   The Vaults page even uses "a GitHub code assistant for Alice and Bob" as its example.
   *(use-vaults-authentication.md)*
2. **Upload a snapshot of the working copy.** Zip the local folder (including uncommitted
   changes), upload it with the Files API (`purpose=agent`) and mount it as a session resource.
   It appears read-only under `/mnt/session/uploads`; the agent unpacks it into `/workspace`.
   A file added to a running session can be up to **100 MiB** (add-resource-api.md).
3. **Shared storage (TOS)** mounted at `/mnt/session/storage`, for teams that already keep
   workspaces in object storage.

### Step 2 – Ask for the code

Send a `user.message` event ("Add pagination to the /orders endpoint and write tests"). The
coding tool opens the SSE stream first, then sends the message, and shows the developer the live
events: `agent.thinking`, `agent.tool_use` (e.g. `edit`, `bash: npm test`), `agent.message`, and
finally `session.status_idle` with `stop_reason: end_turn`. *(quick-start-code.md,
sessions-events-reference-v2.md)*

### Step 3 – Get the code back out

Three options, all documented:

- **Git branch / pull request:** the agent commits and pushes a branch from the sandbox using the
  Vault token. This is the cleanest fit for "background agent" products.
- **Patch file:** the system prompt tells the agent to write `git diff` output to
  `/mnt/session/outputs/changes.patch`. Files there are registered in the Files API and come with
  a time-limited `download_url`. The IDE downloads it and shows a normal diff review screen.
- **Custom tool callback:** declare a `custom` tool such as `apply_patch` or `propose_edit`.
  When the agent calls it, the session pauses with `agent.custom_tool_use`, the IDE applies the
  change locally (or shows it for review) and answers with `user.custom_tool_result`.

### Step 4 – "Now change X" (follow-up edits)

This is where Managed Agents is strongest:

- **The session keeps its state.** An idle session keeps its sandbox file system, installed
  packages and history, and it is restored when the next message arrives. A session only becomes
  `terminated` after **21 days** of continuous idling, and sending a new message resets that clock.
  *(manage-session.md)* So the developer can come back the next day and say "rename that
  function", and the agent still has the repo, the build cache and the conversation.
- **Steer or stop mid-task:** send another `user.message` while it runs, or `user.interrupt`.
- **Approve before acting:** set `permission_policy: always_ask` on tools; the agent pauses and
  the IDE answers with `user.tool_confirmation` (Allow / Deny with a reason). This matches the
  "approve each command" experience Cline users already know. *(tool-permission-policy.md)*
- **Plan first:** *Plan* mode makes the agent research only and propose a plan in a
  `<proposed_plan>` tag; it starts changing files after the user confirms. *(ma-plan-mode.md)*
- **Try alternatives:** *Fork session* copies the history up to a chosen turn into a new
  session, so a developer can try "approach B" without losing approach A. *(fork-session.md)*
- **Keep going until done:** *Goal* mode automatically starts the next turn until a verifiable
  objective is reached (e.g. "all tests pass"). *(goal.md)*
- **Parallel work:** one agent can run many sessions at once, and multi-agent mode
  (`multiagent_20261001` / `coordinator`, up to 20 sub-agents) can split a task across threads.

### Making it fast

Cold starts that reinstall dependencies every time are the main UX risk. Two documented fixes:
**environment builds** (pre-built snapshot of packages and `build_script`) and **independent
sandbox instances** that a platform creates per developer or per repo, can **pause / resume**,
**snapshot / restore**, and that several sessions can share. These also expose a terminal
(`get-sandbox-terminal-api`) and are **E2B-SDK compatible**, which matters because several coding
products already use E2B. *(sandbox-instance-overview.md, e2b-compatibility.md)*

## 4. A second option: keep execution on the developer's side

Managed Agents also has a **self-hosted environment** (`config.type: self_hosted`). BytePlus still
runs the model and the agent loop, but the `bash`, `read`, `write`, `edit`, `glob` and `grep`
calls are sent to a **worker** that you run, which polls a work queue (Go, Python and Java SDKs).
*(self-hosted-environment-overview.md)*

This is aimed at **enterprises** whose code must not leave their network: the coding platform's
enterprise customers could run workers in their own Kubernetes cluster. Note two things:

- Tool calls and tool results still pass through BytePlus, so file contents that the agent reads
  are sent to the control plane.
- The docs describe workers on enterprise infrastructure. Running a worker *inside an IDE
  extension on a laptop* is not described anywhere, so treat that idea as untested.

## 5. Gaps and risks to raise honestly in the pitch

| Topic | What the docs say | Why it matters |
|---|---|---|
| Models | Managed Agents lists `dola-seed-2-1-turbo`, `seed-2-0-lite`, `deepseek-v4-pro`, `deepseek-v4-flash`, `glm-5-2` (model-parameter-support.md) | No Claude / GPT / Gemini. Many Cursor and Cline users pick those models, so the cloud agent would be "the BytePlus-model option". |
| Git | No native repo resource | The platform must write the clone/push logic into the system prompt or a setup script. |
| Docker | Not in the sandbox | Projects that need `docker compose` for tests won't run fully. |
| Disk | About 10 GiB | Large monorepos may not fit. |
| IDE intelligence | No language server, no editor state | Fine for background tasks, not for inline autocomplete or "fix this line now". |
| Latency | Sandbox starts on demand and hibernates | Use builds/instances; still slower than local edits. |
| Region | Docs and endpoints shown for `ap-southeast-1` | Check EU/US availability and data residency for the platform's users. |
| Code leaves the laptop | Cloud mode copies the repo to BytePlus | Self-hosted mode reduces but does not remove this. |

## 6. Cost model (for the business case)

From `model-pricing.md` → *Managed Agents*:

- **Tokens:** the chosen model's normal Standard-tier price.
- **Agent runtime:** **$0.08 per hour**, billed per second, **only while the session is `running`**.
  Idle sessions waiting for the developer's next message cost nothing for runtime.
- **Tools:** `web_search` $0.006 per call; `web_fetch` free for a limited time.

Example: a 12-minute background coding task costs about $0.016 of runtime plus its tokens. The
pay-only-while-running model suits developer usage, which comes in bursts.

## 7. Who to pitch, and how

BytePlus already lists **Cline, Kilo Code, Roo Code and Cursor** as tools that can use its
**Coding Plan / Agent Plan** models through an OpenAI-compatible endpoint
(`agent-plan-personal-other-tools.md`). That is a *model* relationship. Managed Agents is the
next step up: a *platform* relationship.

- **Open-source IDE extensions without their own cloud (Cline, Kilo Code, Roo Code):** the
  strongest fit. They can offer a "Run in cloud / background" mode without building sandboxes,
  queueing, session storage or checkpoint-resume themselves (the overview estimates that work at
  4–8 weeks plus ongoing upkeep).
- **Platforms that already run their own cloud agents (for example Cursor):** weaker fit for
  the whole stack. Pitch the parts they may not want to own: extra sandbox capacity in Asia,
  E2B-compatible sandboxes, self-hosted workers for enterprise customers, or a lower-cost
  BytePlus-model tier. Check each company's current product before the meeting.

**Suggested proof of concept (1–2 weeks):** a small VS Code command, "Send task to BytePlus":
it creates a session with the developer's Git token in a Vault, the agent clones the repo,
does the task, runs the tests and pushes a branch, the extension streams progress and then shows
the diff, and the developer can send "change X" to the same session. The existing
`ma_client.py` in this repo already covers sessions, SSE streaming, approvals and custom tools.

## Sources (all at `https://ai.byteplus.com/ark/region:ap-southeast-1/docs/<page>.md`)

`overview`, `quick-start-code`, `cloud-sandbox-reference`, `configure-cloud-environment`, `tools`,
`tool-permission-policy`, `start-session`, `manage-session`, `session-event-stream`,
`sessions-events-reference-v2`, `upload-and-mount-files`, `add-resource-api`,
`use-vaults-authentication`, `self-hosted-environment-overview`, `sandbox-instance-overview`,
`e2b-compatibility`, `fork-session`, `ma-plan-mode`, `goal`, `multi-agent`,
`model-parameter-support`, `model-pricing`, `agent-plan-personal-other-tools`.
