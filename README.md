# nanoclaw-on-linode

Will's track for the [DataWorks AI ClawCon 2026 demo](https://github.com/orgs/DataWorksAI-com/projects/8) — deploying [NanoClaw](https://github.com/qwibitai/nanoclaw) on Linode and loading the team's MBTA skill.

This repo holds two things:

1. **[`DEPLOY.md`](./DEPLOY.md)** — step-by-step deployment checklist Will fills in as he goes through `bash nanoclaw.sh`. Each section has space for "Notes / surprises" so the lessons-learned end up in the same artifact as the recipe.

2. **[`skills/`](./skills/)** — Javi's two MBTA OpenClaw skills (`mbta-agent`, `mbta`), ported to NanoClaw's format. The Python scripts under `scripts/` are byte-for-byte identical to the originals; only the SKILL.md frontmatter differs. See [`skills/PORT_NOTES.md`](./skills/PORT_NOTES.md) for the full diff and fallback paths if `${CLAUDE_SKILL_DIR}` doesn't resolve as expected.

## Context

ClawCon Boston is **Wed 2026-04-29**. The demo: four ClawCon attendees' personal Clawbot agents — Javi/Hermes, Keerthika/OpenClaw, Suvid/NemoClaw, Will/NanoClaw — register in the Northeastern Registry under a ClawCon-scoped role, share a comms channel, and negotiate a Boston meetup (when, where, which T-stop). All four agents run on different frameworks; the interop story is the demo. The MBTA skill is loaded dynamically.

This repo is Will's slice — NanoClaw — built against the team's [Apr 23 Demo Scenario](https://docs.google.com/document/d/1baPKb2C53EglaMucdUrvP1G9wtiFimBGy4Me3OoZcoA/edit?tab=t.qg5rq3lujo1v).

## Cut line (per 4/25 feasibility verdict)

- **Tier 1 (committed):** NanoClaw running on Linode + MBTA skill loaded — validates the multi-framework interop story
- **Tier 2 (stretch):** Telegram channel for inter-agent comms (NanoClaw's native channel adapter pattern; replaces native A2A which isn't on the NanoClaw mainline). Calendar mock skill. Northeastern Registry registration via one-shot HTTP POST.
- **Out of scope:** A2A protocol implementation (architecture mismatch, won't ship by Tuesday)

## What's not here

- The NanoClaw repo itself — clone separately on the Linode (`git clone https://github.com/qwibitai/nanoclaw.git`)
- Javi's original skills — at `~/code/mbta-agent/` and `~/code/mbta/` locally; `skills/` here is the NanoClaw-format port
- Live deployment artifacts (`.env`, container state, OneCLI vault) — those stay on the Linode

## License

MIT — same as upstream NanoClaw and the ported skills.
