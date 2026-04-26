---
name: mbta-agent
description: Answers natural-language questions about MBTA (Boston) public transit — service alerts, delays, route planning, stop and station lookups, schedules, and real-time arrivals — by calling the MBTA Transit Conversational Intelligence agent at mbta.agent.mitdataworksai.com over WebSocket. Use for any query about Boston's T, subway, bus, commuter rail, ferry, specific MBTA lines (Red, Orange, Blue, Green, Silver), or Boston-area stations (Park Street, Downtown Crossing, Kendall/MIT, Harvard, South Station, etc.). Triggers include "MBTA", "the T", "Red/Orange/Blue/Green Line", "Boston transit", "commuter rail", "shuttle bus", "next train at <Boston station>", and route-planning between Boston-area places.
---

# MBTA Transit Agent

Send a natural-language transit query to the MBTA agent and return its answer.

## How to invoke

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/mbta_query.py "<the user's question>"
```

`${CLAUDE_SKILL_DIR}` is provided by Claude Code / NanoClaw at skill load time and resolves to this skill's folder. The script prints the agent's natural-language answer to stdout. Return it to the user verbatim unless they asked for a different shape.

## Flags

- `--raw` — print the full JSON response (includes `metadata.unified_decision`
  and `metadata.mcp_execution` so you can see which MBTA tool the agent chose).
- `--raw --events` — also include every intermediate progress event.
- `--conversation-id <id>` — continue a multi-turn conversation; the server
  returns a `conversation_id` in the first response, pass it back on follow-ups.
- `--timeout <seconds>` — default 45. Route-planning queries can take 10–15s.
- `--url <ws://...>` — override the WebSocket URL. Also respects the
  `MBTA_AGENT_WS_URL` environment variable.
- `--force-protocol <name>` — advanced; leave as `auto` unless directed otherwise.

## Examples

```bash
# Service alerts
python3 ${CLAUDE_SKILL_DIR}/scripts/mbta_query.py "What alerts are on the Red Line?"

# Real-time arrivals
python3 ${CLAUDE_SKILL_DIR}/scripts/mbta_query.py "When is the next inbound Green Line train at Park Street?"

# Route planning
python3 ${CLAUDE_SKILL_DIR}/scripts/mbta_query.py "How do I get from Harvard to Downtown Crossing right now?"

# Multi-turn follow-up
python3 ${CLAUDE_SKILL_DIR}/scripts/mbta_query.py --conversation-id abc-123 "How long will that take?"

# Inspect the tool the agent dispatched to
python3 ${CLAUDE_SKILL_DIR}/scripts/mbta_query.py --raw "Delays on the Orange Line" | jq '.metadata.mcp_execution'
```

## Response shape (for reference when using `--raw`)

```json
{
  "type": "response",
  "response": "<natural-language answer>",
  "conversation_id": null,
  "metadata": {
    "unified_decision": { "intent": "alerts", "confidence": 0.95, "path": "mcp" },
    "mcp_execution":    { "tool": "mbta_get_alerts", "parameters": {"route_id": "Red"}, "success": true },
    "path": "mcp",
    "latency_ms": 7910
  }
}
```

## Implementation notes

The bundled script uses only the Python standard library (socket + RFC 6455
framing). No `pip install` is required. It handles the WebSocket handshake,
client-side masking, ping/pong, and graceful close, and waits for the frame
whose `type` is `"response"` — ignoring intermediate `progress` / `tool_call`
frames unless `--events` is passed.

Timeouts surface as a `TimeoutError` on stderr with the count of intermediate
events received, which helps distinguish "the agent never replied" from "the
agent is still thinking and needs a longer `--timeout`".
