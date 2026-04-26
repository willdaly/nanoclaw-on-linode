# Port notes — Javi's OpenClaw skills → NanoClaw

These two skills (`mbta-agent`, `mbta`) are ported from Javi's OpenClaw bundles (`~/code/mbta-agent/` and `~/code/mbta/`) to NanoClaw's expected format. The Python scripts under `scripts/` are unchanged byte-for-byte; only the SKILL.md files differ.

## Diff summary

### `mbta-agent/SKILL.md`

1. **Removed OpenClaw-only metadata block:**
   ```yaml
   metadata:
     openclaw:
       requires:
         bins:
           - python3
   ```
   This block is OpenClaw's sandbox dependency pre-check (per Javi 4/25 in Slack: *"the python3 bin in the metadata is namespaced to openclaw. To my knowledge, this is not required, just if you expect the sandbox to pre-check dependencies."*). NanoClaw doesn't read this block; safe to drop.

2. **Substituted `{baseDir}` → `${CLAUDE_SKILL_DIR}`** in 6 invocation/example lines.
   - OpenClaw uses `{baseDir}` as a placeholder for the skill folder path.
   - NanoClaw / Claude Code use `${CLAUDE_SKILL_DIR}` per the Claude Code Skills standard (see `qwibitai/nanoclaw` `CONTRIBUTING.md`).
   - Mechanical substitution; no semantic change.

3. **Updated the explanation paragraph** that called out `{baseDir}` by name to instead describe `${CLAUDE_SKILL_DIR}`.

### `mbta/SKILL.md`

1. **Substituted `{baseDir}` → `${CLAUDE_SKILL_DIR}`** in the single workflow invocation.
2. No metadata block to strip; this skill never had one.

## Where to drop these in NanoClaw

Per `qwibitai/nanoclaw` `CONTRIBUTING.md`, container skills live at `container/skills/<name>/` and are synced into each agent group's `.claude/skills/` directory when a container starts.

```bash
# from the NanoClaw checkout on the Linode
scp -r ~/code/nanoclaw-on-linode/skills/mbta-agent/ root@<linode>:~/nanoclaw-v2/container/skills/
scp -r ~/code/nanoclaw-on-linode/skills/mbta/      root@<linode>:~/nanoclaw-v2/container/skills/
```

Then restart the container so the new skills are picked up.

## What to check after loading

- Does `claude` inside the container see both skills (run `/skills` or equivalent)?
- Does `${CLAUDE_SKILL_DIR}` actually resolve correctly at invoke time?
  - Sanity test: have the agent run the skill and look for "command not found" or `No such file or directory` — that's a `${CLAUDE_SKILL_DIR}` resolution miss.
- Does `mbta-agent` reach `ws://mbta.agent.mitdataworksai.com/ws` from inside the container?
  - Outbound network from the agent container needs to be allowed. Per NanoClaw's isolation model, container outbound is generally permitted but worth confirming.
- Does `mbta` find an MBTA API key?
  - Path B's script reads `MBTA_API_KEY` from env or `.env`. Wire via OneCLI Agent Vault per NanoClaw's credential security model, or set in the agent group's `.env`.

## If `${CLAUDE_SKILL_DIR}` doesn't work

NanoClaw might use a different name for the skill-dir env var. Quick fallbacks to try, in order:
1. `$SKILL_DIR`
2. `$NANOCLAW_SKILL_DIR`
3. Hardcode the absolute path (`/groups/<group>/.claude/skills/mbta-agent/scripts/mbta_query.py`) as a last resort

Report back which one works so we can update both SKILL.md files.
