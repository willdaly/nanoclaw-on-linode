# Deploying NanoClaw on Linode for ClawCon 2026

Status: **draft / fill in as you go**. This is the Will-track deployment checklist for the 4/29 ClawCon Society of Agents demo. Goal: Tier 1 (NanoClaw running on Linode + MBTA skill loaded). Tier 2 (Telegram channel + registry registration) only if time allows.

Source: <https://github.com/qwibitai/nanoclaw> (28k stars, MIT, TypeScript). Architecture: messaging app → host router → SQLite inbound.db → Docker container with Claude Agent SDK → outbound.db → host → messaging app.

---

## 0 — Prereqs

- [ ] Anthropic API key in hand (for the agent's Claude credential)
- [ ] MBTA V3 API key — set as `MBTA_API_KEY` in `.env` (free key from <https://api-v3.mbta.com>; rate-limit tracking only)
- [ ] Linode account with SSH key uploaded
- [ ] Local Claude Code working (you'll use it during NanoClaw setup)

## 1 — Provision Linode

- [ ] Spin up a Linode VM
  - Image: Ubuntu 24.04 LTS
  - Size: at least Linode 4GB (4 GB RAM, 2 vCPU) — Docker + container + Node + Claude Code
  - Region: pick something close to Boston for demo latency
- [ ] SSH in: `ssh root@<linode-ip>`
- [ ] Apt baseline: `apt update && apt upgrade -y && apt install -y curl git build-essential`
- [ ] (Optional) create a non-root user with sudo for the rest

Notes / surprises:
> _fill in_

## 2 — Install Claude Code on the Linode

NanoClaw's `nanoclaw.sh` hands off to Claude Code on errors and for `/add-<channel>` skills. So Claude Code needs to run on this host (or you SSH-tunnel and run it from your laptop pointed at the Linode — clarify which path you take).

- [ ] Install Claude Code per <https://claude.ai/download>
- [ ] Authenticate (`claude` first run prompts for token or subscription)

Notes:
> _fill in_

## 3 — Clone + run NanoClaw setup

```bash
git clone https://github.com/qwibitai/nanoclaw.git nanoclaw-v2
cd nanoclaw-v2
bash nanoclaw.sh
```

Per the README, `nanoclaw.sh`:
- Installs Node 20+, pnpm 10+, Docker if missing
- Registers your Anthropic credential with OneCLI
- Builds the agent container `nanoclaw-agent:latest` (Chromium + agent-browser + Claude Code pre-installed)
- Pairs your first channel (Telegram, Discord, WhatsApp, or local CLI)

For the demo, **start with the local CLI channel** — fastest path to a running agent. Add Telegram later as the Tier 2 stretch if time allows.

- [ ] Setup completes without errors
- [ ] Container `nanoclaw-agent:latest` exists (`docker images | grep nanoclaw`)
- [ ] You can talk to your agent via the chosen channel

Notes / surprises:
> _fill in_

## 4 — Drop in Javi's MBTA skill (Path A)

We have two skills from Javi:
- **Path A** (`mbta-agent`) — wraps the existing NEU MBTA Conversational Intelligence service over WebSocket
- **Path B** (`mbta`) — direct MBTA V3 REST API

Both are at `~/code/nanoclaw-on-linode/skills/` (already ported from `{baseDir}` → `${CLAUDE_SKILL_DIR}` for NanoClaw).

Per CONTRIBUTING.md, container skills live at `container/skills/<name>/` and are synced into each group's `.claude/skills/` directory when the container starts.

- [ ] `scp -r ~/code/nanoclaw-on-linode/skills/mbta-agent root@<linode>:~/nanoclaw-v2/container/skills/`
- [ ] `scp -r ~/code/nanoclaw-on-linode/skills/mbta root@<linode>:~/nanoclaw-v2/container/skills/`
- [ ] For Path B (`mbta`): set `MBTA_API_KEY` in the agent group's `.env` (or wire via OneCLI Agent Vault)
- [ ] Restart the container
- [ ] Ask your agent something Boston-ish: *"Are there any alerts on the Red Line?"* — should invoke the `mbta` or `mbta-agent` skill

Notes:
> _fill in — does the skill load? does it actually answer? which path was easier?_

## 5 — Register in Northeastern Registry (Tier 2)

NanoClaw doesn't natively talk to the registry. Quickest path: a one-shot curl after setup with the agent's metadata as JSON.

Schema reference (Blog 3): <https://dataworksai.com/deploying-the-internet-of-ai-agents-part-iii/>

Northeastern uses simple JSON: `agent_id`, `endpoint`, `capabilities`. We need:
- An external endpoint NanoClaw exposes — TBD whether NanoClaw exposes the agent over HTTP, or only via the configured channel
- A capability list (calendar, MBTA skill, comms)
- An agent ID (e.g., `will-nanoclaw`)

- [ ] Confirm whether NanoClaw exposes the agent over HTTP (likely no — channels-only)
- [ ] If HTTP exposure is needed, decide: write a tiny FastAPI/Express sidecar that bridges to NanoClaw, OR shim through the registry as a stub entry pointing at the comms channel
- [ ] POST registration to Northeastern Registry endpoint
- [ ] Verify with a discovery query: can the other 3 agents see this one?

Notes:
> _fill in_

## 6 — Telegram channel for inter-agent comms (Tier 2 stretch)

Replaces A2A (which is not native to NanoClaw and out of scope by 4/29 per feasibility verdict).

- [ ] In NanoClaw: `/add-telegram` (Claude Code walks through bot creation, token, env vars)
- [ ] Create a shared Telegram group, add all 4 agents (Hermes, OpenClaw, NemoClaw, NanoClaw) as members
- [ ] Verify Will's NanoClaw posts and reads in the shared group
- [ ] Coordinate with Javi/Keerthika/Suvid on a common trigger format ("@AllAgents when can we meet?")

Notes:
> _fill in_

## 7 — Calendar MCP (Tier 2)

Mock data is sufficient per Javi. Could be:
- A simple Python script returning a fixed availability blob (`scripts/calendar_mock.py` returning `{"free": ["Wed 4/29 22:00 ET"]}`)
- Wired as a container skill following the same SKILL.md + scripts/ pattern as the MBTA skills

- [ ] Write `calendar_mock` skill
- [ ] Drop into `container/skills/`
- [ ] Verify agent can answer "when am I free Wednesday?"

Notes:
> _fill in_

## 8 — Demo dry run

- [ ] Run through the 5-step plan flow with all 4 agents in the comms channel:
  1. Each agent registered + discovered
  2. Agree on **when** (10 pm)
  3. Agree on **where** (MIT)
  4. One agent invokes MBTA skill → picks Kendall (no alerts)
  5. Confirm meetup
- [ ] Record the run as a backup video (per Javi: pre-recorded is safer)
- [ ] Time it — does the full flow fit in 5 minutes?

Notes:
> _fill in_

---

## Lessons / gotchas (running log)

> Add as you hit them. Surface anything blocker-shaped to the team Slack ASAP.
